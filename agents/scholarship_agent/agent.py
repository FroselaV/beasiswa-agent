"""Agent 2 — Scholarship Recommendation Agent."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.scholarship_agent import tools as scholarship_tools
from shared.constants import AgentName
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize


class ScholarshipAgent(BaseAgent):
    name = AgentName.SCHOLARSHIP
    description = (
        "Mencari, menyinkronkan, meninjau kandidat, dan memberi rekomendasi beasiswa: "
        "membandingkan syarat dengan profil (IPK, jurusan, jenjang, prestasi, "
        "negara tujuan) dan menghitung skor kecocokan 0-100."
    )
    keywords = (
        "beasiswa",
        "rekomendasi beasiswa",
        "carikan beasiswa",
        "daftar beasiswa",
        "deadline beasiswa",
        "batas waktu beasiswa",
        "syarat beasiswa",
        "persyaratan beasiswa",
        "cek beasiswa",
        "kandidat beasiswa",
        "daftar kandidat",
        "tinjau kandidat",
        "setujui beasiswa",
        "setujui kandidat",
        "tolak beasiswa",
        "tolak kandidat",
        "sinkronisasi beasiswa",
        "sync beasiswa",
        "perbarui katalog",
        "update katalog",
        "lpdp",
        "kip",
        "chevening",
        "aas",
        "erasmus",
        "daad",
        "beasiswa unggulan",
    )
    tools = scholarship_tools.TOOLS
    pakai_narasi_llm = False
    tool_instruction = (
        "BATASAN CAKUPAN: Kamu hanya menangani rekomendasi beasiswa, detail/syarat/deadline "
        "beasiswa, ringkasan katalog, sinkronisasi katalog, dan peninjauan kandidat beasiswa "
        "(setujui/tolak). Jika pengguna meminta hal di luar cakupan (ubah/analisis profil, "
        "info kampus/kurikulum, latihan soal/ujian, jadwal/tugas, atau anggaran/pengeluaran), "
        "tolak dengan sopan dan arahkan ke tab fitur yang sesuai.\n\n"
        "Gunakan recommend_scholarships untuk rekomendasi beasiswa, scholarship_detail "
        "untuk beasiswa tertentu, scholarship_deadlines untuk batas waktu, catalog_summary "
        "untuk ringkasan katalog, dan sync_scholarships / list_scholarship_candidates / "
        "approve_scholarship_candidate / reject_scholarship_candidate untuk pengelolaan katalog."
    )

    def match_score(self, query: str) -> float:
        teks = normalize(query)

        # Selalu blokir intent khusus Ujian, Keuangan, Profil, dan Produktivitas.
        if any(
            k in teks
            for k in (
                "latihan soal",
                "soal latihan",
                "soal numerik",
                "soal logika",
                "soal bahasa inggris",
                "ganti soal",
                "pembahasan",
                "kumpulkan jawaban",
                "riwayat latihan",
                "riwayat ujian",
                "reset riwayat",
                "hapus riwayat",
                "kuis",
                "quiz",
                "tryout",
                "try out",
                "exam",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "ubah profil",
                "edit profil",
                "ganti profil",
                "update profil",
                "simpan profil",
                "analisis profil",
                "skor kesiapan",
                "tambah skill",
                "hapus skill",
                "tambah pengalaman",
                "hapus pengalaman",
                "kunci profil",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "rekomendasi anggaran",
                "rekomendasi budget",
                "rekomendasi keuangan",
                "catat pengeluaran",
                "hapus pengeluaran",
                "reset pengeluaran",
                "atur anggaran",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "jadwal kuliah",
                "tambah kegiatan",
                "hapus kegiatan",
                "reset kegiatan",
                "kegiatan selesai",
            )
        ):
            return 0.0

        # Blokir tabrakan umum jika tidak menyebut beasiswa.
        if "beasiswa" not in teks:
            if any(
                k in teks
                for k in (
                    "prodi",
                    "kurikulum",
                    "mata kuliah",
                    "program studi",
                    "akreditasi",
                    "fakultas",
                    "prospek karier",
                    "prospek kerja",
                    "kandidat kampus",
                    "kampus",
                    "universitas",
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "soal",
                    "ujian",
                    "tugas",
                    "jadwal",
                    "agenda",
                    "kuliah",
                    "bentrok",
                    "kegiatan",
                    "aktivitas",
                    "pengingat",
                    "reminder",
                    "tenggat",
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "biaya hidup",
                    "anggaran",
                    "pengeluaran",
                    "budget",
                    "tabungan",
                    "saldo",
                    "cashflow",
                    "uang saku",
                    "keuangan",
                )
            ):
                return 0.0
            if any(k in teks for k in ("profil", "ipk", "skill", "pengalaman")):
                return 0.0

        return super().match_score(query)

    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        return scholarship_tools.detect_intent(request.query)

    def render_result(self, request: AgentRequest, facts: dict) -> str:
        return scholarship_tools.render(facts)