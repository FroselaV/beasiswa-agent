"""Agent 1 — Student Profile & Development Agent."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.profile_agent import tools as profile_tools
from shared.constants import AgentName
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize

_KATA_PROFIL = (
    "profil",
    "analisis profil",
    "evaluasi profil",
    "skor kesiapan",
    "kesiapan",
    "kekuatan",
    "kelemahan",
    "skill",
    "keterampilan",
    "celah keterampilan",
    "pengembangan diri",
    "rencana pengembangan",
    "prestasi",
    "organisasi",
    "pengalaman",
    "minat",
    "ubah jurusan",
    "ganti jurusan",
    "ubah prodi",
    "ganti prodi",
    "ubah jenjang",
    "ganti jenjang",
    "ubah semester",
    "ganti semester",
    "ubah ipk",
    "ganti ipk",
    "ubah rapor",
    "ganti rapor",
    "ubah negara",
    "ganti negara",
    "tambah negara",
    "hapus negara",
    "ubah kampus",
    "ganti kampus",
    "ubah universitas",
    "ganti universitas",
    "ubah skor inggris",
    "ubah toefl",
    "ubah ielts",
    "ubah nama",
    "ganti nama",
    "tambah minat",
    "ganti minat",
    "hapus minat",
    "tambah skill",
    "hapus skill",
    "tambah keterampilan",
    "hapus keterampilan",
    "tambah pengalaman",
    "hapus pengalaman",
    "tambah prestasi",
    "hapus prestasi",
    "tambah organisasi",
    "hapus organisasi",
)


class ProfileAgent(BaseAgent):
    name = AgentName.PROFILE
    description = (
        "Menganalisis profil mahasiswa (latar belakang, organisasi, prestasi, "
        "keterampilan), menemukan kekuatan & kelemahan, memperbarui data profil "
        "lewat prompt (selama belum dikunci), serta menyusun rencana pengembangan "
        "diri dan sumber belajar."
    )
    keywords = (
        "profil",
        "lihat profil",
        "profil saya",
        "data saya",
        "analisis profil",
        "evaluasi profil",
        "edit profil",
        "ubah profil",
        "ganti profil",
        "update profil",
        "simpan profil",
        "kekuatan",
        "kelemahan",
        "kesiapan",
        "skor kesiapan",
        "keterampilan",
        "skill",
        "celah keterampilan",
        "skill gap",
        "pengembangan",
        "rencana pengembangan",
        "kursus",
        "kursus online",
        "cari kursus",
        "rekomendasi kursus",
        "pelatihan",
        "pelatihan online",
        "rekomendasi pelatihan",
        "sertifikasi",
        "sumber belajar",
        "lomba",
        "kompetisi",
        "prestasi",
        "organisasi",
        "pengalaman",
        "ipk",
        "ubah ipk",
        "ganti ipk",
        "rata-rata rapor",
        "ubah jurusan",
        "ganti jurusan",
        "ganti prodi",
        "ubah semester",
        "ganti semester",
        "ubah jenjang",
        "ganti jenjang",
        "ubah kampus",
        "ubah universitas",
        "ganti universitas",
        "ubah nama",
        "ganti nama",
        "ubah skor inggris",
        "ubah toefl",
        "ubah ielts",
        "tambah minat",
        "ganti minat",
        "hapus minat",
        "ganti negara",
        "tambah negara",
        "hapus negara",
        "tambah skill",
        "hapus skill",
        "tambah keterampilan",
        "hapus keterampilan",
        "tambah pengalaman",
        "hapus pengalaman",
        "tambah prestasi",
        "hapus prestasi",
        "tambah organisasi",
        "hapus organisasi",
        "tambah kerja",
        "riwayat perubahan",
    )
    tools = profile_tools.TOOLS
    pakai_narasi_llm = False
    tool_instruction = (
        "BATASAN CAKUPAN: Kamu hanya menangani profil mahasiswa/siswa, pembaruan "
        "data profil lewat prompt (selama belum dikunci), pengelolaan keterampilan/"
        "pengalaman/minat/negara tujuan, analisis kesiapan, rencana pengembangan diri, "
        "dan pencarian sumber belajar online. Jika profil sudah dikunci atau pengguna "
        "menanyakan riwayat/pengajuan perubahan profil, arahkan ke tombol 'Ajukan perubahan' "
        "di dasbor profil. Jika pengguna meminta hal di luar cakupan (rekomendasi/"
        "deadline/kandidat beasiswa, profil/kurikulum/kandidat kampus atau prospek karier, "
        "latihan soal/ujian, jadwal/tugas, atau anggaran/pengeluaran), tolak dengan sopan "
        "dan arahkan ke tab fitur yang sesuai.\n\n"
        "Gunakan analyze_profile untuk evaluasi/analisis/rencana pengembangan, "
        "get_profile untuk melihat data profil, update_profile untuk mengubah field profil "
        "(mendukung mode 'set'/'add'/'remove' untuk field_interest & destination_countries), "
        "add_skill / remove_skill untuk keterampilan, add_experience / remove_experience "
        "untuk pengalaman/prestasi/organisasi, serta cari_pengembangan_online untuk mencari "
        "kursus/pelatihan/sertifikasi/lomba di internet."
    )

    def match_score(self, query: str) -> float:
        teks = normalize(query)

        # Blokir intent eksplisit milik agent lain.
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
                "profil kampus",
                "profil universitas",
                "detail kampus",
                "detail universitas",
                "info kampus",
                "info universitas",
                "daftar kampus",
                "katalog kampus",
                "cari kampus",
                "cari universitas",
                "carikan kampus",
                "kandidat kampus",
                "setujui kampus",
                "setujui kandidat kampus",
                "tolak kampus",
                "tolak kandidat kampus",
                "kurikulum",
                "mata kuliah",
                "matkul",
                "akreditasi",
                "prospek karier",
                "prospek karir",
                "syarat masuk",
                "persyaratan masuk",
                "admission",
            )
        ):
            return 0.0

        if any(
            k in teks
            for k in (
                "rekomendasi beasiswa",
                "daftar beasiswa",
                "cari beasiswa",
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
                "reset kegiatan",
                "kegiatan selesai",
                "tandai selesai",
                "jadwal kuliah",
            )
        ):
            return 0.0

        # Blokir tabrakan umum jika tidak membawa konteks profil/pengembangan diri.
        punya_konteks_profil = any(k in teks for k in _KATA_PROFIL)
        if not punya_konteks_profil:
            if any(
                k in teks
                for k in (
                    "keuangan",
                    "anggaran",
                    "budget",
                    "pengeluaran",
                    "tabungan",
                    "nabung",
                    "saldo",
                    "cashflow",
                    "uang saku",
                    "biaya hidup",
                    "simulasi biaya",
                    "estimasi biaya",
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in ("beasiswa", "lpdp", "kip", "chevening", "erasmus", "daad")
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "tambah kegiatan",
                    "hapus kegiatan",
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
            if any(k in teks for k in ("prodi", "program studi")):
                return 0.0

        if "ipk" in teks and "beasiswa" in teks and "profil" not in teks:
            return 0.0

        return super().match_score(query)

    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        return profile_tools.detect_intent(request.query)

    def render_result(self, request: AgentRequest, facts: dict) -> str:
        return profile_tools.render(facts)