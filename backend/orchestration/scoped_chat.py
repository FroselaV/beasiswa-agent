"""AI Assistant per agent: setiap tab punya asisten yang HANYA menjawab bidangnya.

Berbeda dengan /api/chat (router multi-agent), asisten di sini terikat pada satu
agent. Alurnya:

    pertanyaan ──> skor kata kunci SEMUA agent
                     │
        ├─ agent tab ini paling cocok   -> dijawab agent ini (tool + render)
        ├─ agent LAIN lebih cocok       -> DITOLAK + tombol pindah ke agent itu
        ├─ sapaan / "bisa apa?"         -> perkenalan + contoh pertanyaan
        └─ tidak cocok agent mana pun   -> DITOLAK (di luar topik)

Agent tidak pernah menjawab pertanyaan milik agent lain, jadi jawabannya tidak
tercampur.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from agents.base import BaseAgent
from agents.registry import create_agents
from shared.constants import AGENT_LABELS
from shared.exceptions import AppError, NotFoundError
from shared.llm import LLMClient, get_llm
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Ambang skor kata kunci (sama dengan router graph).
AMBANG = 0.45

#: Tab frontend milik tiap agent (dipakai tombol "pindah ke fitur").
TAB_AGENT: dict[str, str] = {
    "profile_agent": "analisis",
    "scholarship_agent": "rekomendasi",
    "campus_agent": "kampus",
    "exam_agent": "ujian",
    "productivity_agent": "jadwal",
    "finance_agent": "keuangan",
}

#: Contoh pertanyaan / perintah yang bisa dijalankan tiap AI Assistant.
CONTOH: dict[str, list[str]] = {
    "profile_agent": [
        "analisis profil saya",
        "tambah skill Python level 4",
        "apa kelemahan dan rencana pengembangan diri saya?",
    ],
    "scholarship_agent": [
        "rekomendasi beasiswa yang cocok untuk saya",
        "syarat beasiswa LPDP apa saja?",
        "deadline beasiswa terdekat",
    ],
    "campus_agent": [
        "daftar kampus yang tersedia",
        "kurikulum Sistem Informasi di UIB",
        "prospek karier lulusan Sistem Informasi",
    ],
    "exam_agent": [
        "mulai latihan soal numerik",
        "latihan soal logika tingkat sulit",
        "riwayat latihan saya",
        "ganti soal no 4, terlalu sulit",
    ],
    "productivity_agent": [
        "jadwal saya minggu ini",
        "tambah tugas Statistika tenggat 2026-12-25",
        "tugas mana yang harus dikerjakan dulu?",
        "apakah ada jadwal yang bentrok?",
    ],
    "finance_agent": [
        "atur anggaran 2.500.000 IDR",
        "catat pengeluaran makan siang 25000 pokok",
        "evaluasi pengeluaran saya",
        "simulasi nabung 500 ribu per bulan untuk IELTS 3.2 juta",
    ],
}

#: Tool cadangan (hanya-baca) bila pertanyaan jelas milik agent ini tetapi
#: aturan kata kunci tidak menemukan tool yang pas.
TOOL_CADANGAN: dict[str, tuple[str, dict[str, Any]]] = {
    "profile_agent": ("get_profile", {}),
    "scholarship_agent": ("recommend_scholarships", {}),
    "campus_agent": ("programs_for_profile", {}),
    "exam_agent": ("riwayat_latihan", {}),
    "productivity_agent": ("prioritas_aktivitas", {"limit": 10}),
    "finance_agent": ("ringkasan_keuangan", {}),
}

_SAPAAN = re.compile(
    r"^(halo+|hai+|hi+|hello|hey|pagi|siang|sore|malam|selamat \w+|assalamualaikum|"
    r"permisi|tes|test|p)\b|bisa (bantu )?apa|kamu siapa|apa (saja )?(yang )?bisa|"
    r"fitur(nya)? apa|cara pakai|bantuan|help",
)


class ScopedChat:
    """Satu pintu untuk AI Assistant per agent."""

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm or get_llm()
        self.agents: dict[str, BaseAgent] = create_agents(llm=self.llm)

    # ── klasifikasi ───────────────────────────────────────────────
    def skor(self, pertanyaan: str) -> dict[str, float]:
        return {
            nama: round(agent.match_score(pertanyaan), 3)
            for nama, agent in self.agents.items()
        }

    def tentukan(
        self,
        agent: str,
        pertanyaan: str,
        student_id: str | None = None,
    ) -> tuple[str, str | None, dict[str, float]]:
        """Kembalikan (status, agent_tujuan, skor).

        status: "jawab" | "pindah" | "sapaan" | "di_luar_topik"
        """
        skor = self.skor(pertanyaan)
        milik_sendiri = skor.get(agent, 0.0)
        lain = {nama: nilai for nama, nilai in skor.items() if nama != agent}
        terbaik = max(lain, key=lambda nama: lain[nama]) if lain else None
        nilai_terbaik = lain.get(terbaik, 0.0) if terbaik else 0.0

        # Seri = tetap dijawab agent tab ini (dia yang sedang ditanya).
        if milik_sendiri >= AMBANG and milik_sendiri >= nilai_terbaik:
            return "jawab", agent, skor
        # Kata kunci tidak muncul, tetapi aturan agent ini mengenali maksudnya
        # (mis. "catat makan 25000" atau "no 2 jelasin dong") dan agent lain tidak lebih cocok.
        if nilai_terbaik < AMBANG and self._dikenali(agent, pertanyaan, student_id):
            return "jawab", agent, skor
        if terbaik and nilai_terbaik >= AMBANG:
            return "pindah", terbaik, skor
        if _SAPAAN.search(normalize(pertanyaan)):
            return "sapaan", None, skor
        return "di_luar_topik", None, skor

    def _dikenali(
        self,
        agent: str,
        pertanyaan: str,
        student_id: str | None = None,
    ) -> bool:
        try:
            objek = self.agents[agent]
            req = AgentRequest(
                query=pertanyaan,
                student_id=student_id,
                active_agent=objek.name,
            )
            return objek.fallback_tool_call(req) is not None
        except Exception:  # noqa: BLE001
            return False

    # ── jawaban ───────────────────────────────────────────────────
    def _perkenalan(self, agent: str) -> str:
        contoh = "\n".join(f"- {item}" for item in CONTOH.get(agent, []))
        return (
            f"Halo! Saya AI Assistant **{AGENT_LABELS.get(agent, agent)}**. "
            f"{self.agents[agent].description}\n\n"
            f"Contoh perintah/pertanyaan yang bisa saya jalankan:\n{contoh}"
        )

    def _tolak_luar_topik(self, agent: str) -> str:
        contoh = "\n".join(f"- {item}" for item in CONTOH.get(agent, []))
        return (
            f"Maaf, permintaan itu di luar cakupan saya. Saya hanya menangani "
            f"**{AGENT_LABELS.get(agent, agent)}**.\n\n"
            f"Coba tanyakan misalnya:\n{contoh}"
        )

    async def _jalankan(
        self,
        agent: str,
        pertanyaan: str,
        student_id: str | None,
        riwayat: list[str] | None = None,
    ) -> dict[str, Any]:
        objek = self.agents[agent]
        request = AgentRequest(
            query=pertanyaan,
            student_id=student_id,
            history=list(riwayat or []),
            active_agent=objek.name,
        )

        call: ToolCall | None = None
        try:
            call = await objek.plan_tool_call(request)
        except Exception:  # noqa: BLE001 - LLM tidak boleh menggagalkan chat
            logger.exception("Gagal memilih tool di %s", agent)
        if call is None:
            call = objek.fallback_tool_call(request)
        if call is None and agent in TOOL_CADANGAN:
            nama_tool, argumen = TOOL_CADANGAN[agent]
            call = ToolCall(name=nama_tool, arguments=dict(argumen))
        if call is None:
            return {
                "status": "sapaan",
                "answer": self._perkenalan(agent),
                "out_of_scope": False,
                "data_changed": False,
            }

        call = objek.bind_student_id(call, student_id) or call

        try:
            facts = await objek.execute_tool(call)
            jawaban = await objek.narrate(request, facts)
            data_changed = objek.is_mutation(facts)
            hasil: dict[str, Any] = {
                "status": "dijawab",
                "answer": jawaban,
                "tool": call.name,
                "out_of_scope": False,
                "data_changed": data_changed,
            }
            if agent == "exam_agent" and isinstance(facts, dict):
                action = facts.get("action")
                # Soal diganti lewat AI Assistant: kirim soal baru agar tab Ujian ikut berubah.
                if action == "soal_diganti":
                    hasil["aksi"] = {
                        "tipe": "soal_diganti",
                        "session_id": facts.get("session_id"),
                        "soal": facts.get("soal"),
                        "sisa_ganti": facts.get("sisa_ganti"),
                        "batas_ganti": facts.get("batas_ganti"),
                    }
                # Latihan baru dimulai lewat AI Assistant: kirim sesi lengkap agar langsung terbuka di panel Ujian.
                elif action == "started":
                    hasil["aksi"] = {
                        "tipe": "sesi_dimulai",
                        "session_id": facts.get("session_id"),
                        "kategori": facts.get("kategori"),
                        "tingkat": facts.get("tingkat"),
                        "jumlah": facts.get("jumlah"),
                        "batas_detik": facts.get("batas_detik"),
                        "sumber_soal": facts.get("sumber_soal"),
                        "catatan_llm": facts.get("catatan_llm"),
                        "adaptif": facts.get("adaptif"),
                        "soal": facts.get("soal"),
                    }
                    hasil["data_changed"] = True
                elif action in {"deleted", "reset"}:
                    hasil["data_changed"] = True
            return hasil
        except AppError as exc:
            return {
                "status": "dijawab",
                "answer": exc.message,
                "tool": call.name,
                "out_of_scope": False,
                "data_changed": False,
            }
        except Exception:  # noqa: BLE001 - jangan bocorkan traceback mentah ke klien
            logger.exception("Eksekusi tool %s gagal di %s", call.name, agent)
            return {
                "status": "dijawab",
                "answer": f"Maaf, terjadi kendala teknis saat menjalankan **{call.name}**.",
                "tool": call.name,
                "out_of_scope": False,
                "data_changed": False,
            }

    async def tanya(
        self,
        agent: str,
        pertanyaan: str,
        student_id: str | None = None,
        riwayat: list[str] | None = None,
    ) -> dict[str, Any]:
        if agent not in self.agents:
            raise NotFoundError(f"Agent '{agent}' tidak terdaftar.")

        teks = (pertanyaan or "").strip()
        dasar = {"agent": agent, "agent_label": AGENT_LABELS.get(agent, agent)}
        if not teks:
            return {
                **dasar,
                "status": "sapaan",
                "answer": self._perkenalan(agent),
                "out_of_scope": False,
                "data_changed": False,
            }

        status, tujuan, skor = self.tentukan(agent, teks, student_id=student_id)
        dasar_tanya = teks

        # Pertanyaan lanjutan ("aku gapaham", "yang no 2 aja") tidak punya kata
        # kunci sendiri: gabungkan dengan pertanyaan sebelumnya di asisten ini.
        if status == "di_luar_topik" and riwayat:
            gabungan = f"{riwayat[-1]} {teks}"
            status_lanjut, _, _ = self.tentukan(agent, gabungan, student_id=student_id)
            if status_lanjut == "jawab":
                status, dasar_tanya = "jawab", gabungan

        if status == "jawab":
            hasil = await self._jalankan(
                agent,
                dasar_tanya,
                student_id,
                riwayat=riwayat,
            )
            return {**dasar, **hasil, "scores": skor}

        if status == "pindah" and tujuan:
            label = AGENT_LABELS.get(tujuan, tujuan)
            return {
                **dasar,
                "status": "dialihkan",
                "out_of_scope": True,
                "data_changed": False,
                "answer": (
                    f"Maaf, saya AI Assistant **{dasar['agent_label']}**, jadi tidak bisa "
                    f"menangani permintaan itu. Pertanyaanmu masuk ke fitur **{label}**. "
                    "Klik tombol di bawah untuk pindah ke sana, pertanyaanmu akan "
                    "langsung dikirim ke AI Assistant fitur itu."
                ),
                "redirect": {
                    "agent": tujuan,
                    "label": label,
                    "tab": TAB_AGENT.get(tujuan),
                },
                "scores": skor,
            }

        if status == "sapaan":
            return {
                **dasar,
                "status": "sapaan",
                "out_of_scope": False,
                "data_changed": False,
                "answer": self._perkenalan(agent),
                "scores": skor,
            }

        return {
            **dasar,
            "status": "di_luar_topik",
            "out_of_scope": True,
            "data_changed": False,
            "answer": self._tolak_luar_topik(agent),
            "scores": skor,
        }


_INSTANCE: ScopedChat | None = None


def get_scoped_chat() -> ScopedChat:
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = ScopedChat()
    return _INSTANCE