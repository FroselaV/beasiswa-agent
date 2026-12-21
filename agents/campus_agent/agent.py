"""Agent 3 — University & Study Program Insight Agent."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.campus_agent import tools as campus_tools
from shared.constants import AgentName
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize

_KATA_KAMPUS = (
    "kampus",
    "universitas",
    "prodi",
    "program studi",
    "kurikulum",
    "mata kuliah",
    "matkul",
    "akreditasi",
    "fakultas",
    "prospek",
    "karier",
    "karir",
    "syarat masuk",
    "persyaratan masuk",
    "admission",
)


class CampusAgent(BaseAgent):
    name = AgentName.CAMPUS
    description = (
        "Menyediakan dan mengelola informasi universitas serta program studi: "
        "profil kampus, kandidat kampus online, persyaratan masuk, kurikulum, "
        "mata kuliah, kompetensi lulusan, dan prospek karier."
    )
    keywords = (
        "universitas",
        "kampus",
        "daftar kampus",
        "katalog kampus",
        "program studi",
        "prodi",
        "jurusan",
        "kurikulum",
        "mata kuliah",
        "matkul",
        "kompetensi",
        "prospek",
        "karier",
        "karir",
        "gaji",
        "akreditasi",
        "fakultas",
        "syarat masuk",
        "persyaratan masuk",
        "admission",
        "kandidat kampus",
        "daftar kandidat kampus",
        "tinjau kandidat kampus",
        "cari kampus",
        "cari universitas",
        "carikan kampus",
        "setujui kampus",
        "setujui kandidat kampus",
        "tolak kampus",
        "tolak kandidat kampus",
    )
    tools = campus_tools.TOOLS
    pakai_narasi_llm = False
    tool_instruction = (
        "BATASAN CAKUPAN: Kamu hanya menangani informasi universitas, program studi, "
        "persyaratan masuk, kurikulum/mata kuliah, kompetensi lulusan, prospek karier, "
        "pencarian kampus online, serta peninjauan kandidat kampus (setujui/tolak). "
        "Jika pengguna meminta hal di luar cakupan (ubah/analisis profil, rekomendasi/"
        "deadline/kandidat beasiswa, latihan soal/ujian, jadwal/tugas, atau anggaran/"
        "pengeluaran), tolak dengan sopan dan arahkan ke tab fitur yang sesuai.\n\n"
        "Gunakan programs_for_profile untuk prodi sesuai jurusan profil, "
        "list_universities untuk daftar kampus, university_detail untuk satu kampus, "
        "program_detail untuk kurikulum, career_prospects untuk prospek karier, serta "
        "cari_kampus_online / list_campus_candidates / approve_campus_candidate / "
        "reject_campus_candidate untuk pengelolaan katalog kampus."
    )

    def match_score(self, query: str) -> float:
        teks = normalize(query)

        # Selalu blokir intent khusus Ujian, Profil, Beasiswa, Produktivitas, dan Keuangan.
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
                "ubah jurusan",
                "edit jurusan",
                "ganti jurusan",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "rekomendasi beasiswa",
                "deadline beasiswa",
                "batas waktu beasiswa",
                "syarat beasiswa",
                "persyaratan beasiswa",
                "kandidat beasiswa",
                "setujui beasiswa",
                "tolak beasiswa",
                "sinkronisasi beasiswa",
                "sync beasiswa",
                "perbarui katalog beasiswa",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "catat pengeluaran",
                "hapus pengeluaran",
                "reset pengeluaran",
                "atur anggaran",
                "rekomendasi anggaran",
                "rekomendasi budget",
                "rekomendasi keuangan",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "tambah kegiatan",
                "hapus kegiatan",
                "reset kegiatan",
                "kegiatan selesai",
                "jadwal kuliah",
            )
        ):
            return 0.0

        # Blokir tabrakan umum jika tidak menyebut domain kampus/prodi/karier.
        punya_konteks_kampus = any(k in teks for k in _KATA_KAMPUS)
        if not punya_konteks_kampus:
            if any(k in teks for k in ("beasiswa", "lpdp", "kip", "chevening", "erasmus", "daad")):
                return 0.0
            if any(
                k in teks
                for k in (
                    "biaya hidup",
                    "anggaran",
                    "budget",
                    "pengeluaran",
                    "tabungan",
                    "saldo",
                    "cashflow",
                    "uang saku",
                    "keuangan",
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "tugas",
                    "jadwal",
                    "agenda",
                    "bentrok",
                    "kegiatan",
                    "aktivitas",
                    "pengingat",
                    "reminder",
                    "tenggat",
                )
            ):
                return 0.0
            if any(k in teks for k in ("soal", "ujian")):
                return 0.0
        elif any(
            k in teks for k in ("biaya hidup", "anggaran", "budget", "pengeluaran", "tabungan")
        ) and not any(
            k in teks
            for k in ("kurikulum", "mata kuliah", "matkul", "akreditasi", "prospek", "karier", "karir")
        ):
            return 0.0

        return super().match_score(query)

    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        return campus_tools.detect_intent(request.query)

    def render_result(self, request: AgentRequest, facts: dict) -> str:
        return campus_tools.render(facts)