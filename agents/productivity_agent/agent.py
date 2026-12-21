"""Agent 5 — Produktivitas & Manajemen Waktu."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.productivity_agent import tools as productivity_tools
from shared.constants import AgentName
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize

_KATA_PRODUKTIVITAS = (
    "jadwal",
    "agenda",
    "schedule",
    "tugas",
    "tenggat",
    "deadline tugas",
    "prioritas",
    "produktivitas",
    "pengingat",
    "reminder",
    "ingatkan",
    "bentrok",
    "bentrokan",
    "tumpang tindih",
    "tabrakan jadwal",
    "kegiatan",
    "aktivitas",
    "manajemen waktu",
    "tambah tugas",
    "tambah kegiatan",
    "tambah jadwal",
    "tambah agenda",
    "catat kegiatan",
    "catat tugas",
    "ubah kegiatan",
    "ubah tugas",
    "ubah tenggat",
    "ganti tenggat",
    "geser jadwal",
    "selesaikan kegiatan",
    "selesaikan tugas",
    "tandai selesai",
    "hapus kegiatan",
    "hapus tugas",
    "hapus jadwal",
)


class ProductivityAgent(BaseAgent):
    name = AgentName.PRODUCTIVITY
    description = (
        "Mengelola jadwal kuliah, tugas, organisasi, dan kegiatan pribadi: tambah, "
        "ubah, geser jadwal, tandai selesai, hapus kegiatan; menyusun prioritas; "
        "mendeteksi bentrokan jadwal; dan mengingatkan tenggat yang mendekat."
    )
    keywords = (
        "jadwal",
        "lihat jadwal",
        "jadwal kuliah",
        "jadwal mingguan",
        "agenda",
        "schedule",
        "tugas",
        "daftar tugas",
        "tugas saya",
        "tenggat",
        "tenggat dekat",
        "deadline tugas",
        "prioritas",
        "urutan prioritas",
        "mana dulu",
        "produktivitas",
        "pengingat",
        "reminder",
        "ingatkan",
        "bentrok",
        "bentrokan",
        "tabrakan jadwal",
        "tumpang tindih",
        "kegiatan",
        "daftar kegiatan",
        "semua kegiatan",
        "kegiatan saya",
        "riwayat kegiatan",
        "kegiatan selesai",
        "aktivitas",
        "daftar aktivitas",
        "manajemen waktu",
        "selesaikan kegiatan",
        "selesaikan tugas",
        "tandai selesai",
        "hapus kegiatan",
        "hapus tugas",
        "hapus jadwal",
        "ubah kegiatan",
        "ubah tugas",
        "ubah tenggat",
        "ganti tenggat",
        "geser jadwal",
        "tambah tugas",
        "tambah kegiatan",
        "tambah jadwal",
        "tambah agenda",
        "catat kegiatan",
        "catat tugas",
    )
    tools = productivity_tools.TOOLS
    pakai_narasi_llm = False
    tool_instruction = (
        "BATASAN CAKUPAN: Kamu hanya menangani jadwal kuliah, tugas, agenda, "
        "kegiatan organisasi/pribadi, prioritas, deteksi bentrokan jadwal, dan "
        "pengingat tenggat (tambah, ubah, geser, tandai selesai, hapus). "
        "Jika pengguna meminta hal di luar cakupan (ubah/analisis profil atau skill, "
        "rekomendasi/deadline/kandidat beasiswa, profil/kurikulum/kandidat kampus atau "
        "prospek karier, latihan soal/ujian, atau anggaran/pengeluaran), tolak dengan "
        "sopan dan arahkan ke tab fitur yang sesuai.\n\n"
        "Gunakan tambah_aktivitas untuk menambah kegiatan/tugas/jadwal, "
        "ubah_aktivitas_by_nama untuk mengubah nama/tenggat/jadwal/kepentingan/jenis/"
        "catatan, selesaikan_by_nama atau selesaikan_aktivitas untuk menandai selesai, "
        "hapus_by_nama atau hapus_aktivitas untuk menghapus, daftar_aktivitas untuk "
        "daftar kegiatan (pakai hanya_belum=False untuk menyertakan yang selesai), "
        "prioritas_aktivitas untuk urutan prioritas, deteksi_bentrok_jadwal untuk cek "
        "bentrokan dan saran geser, jadwal_mingguan untuk jadwal per hari, serta "
        "pengingat_tenggat untuk tenggat yang mendekat/terlewat."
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
                "tambah keterampilan",
                "hapus keterampilan",
                "tambah pengalaman",
                "hapus pengalaman",
                "tambah prestasi",
                "hapus prestasi",
                "tambah organisasi",
                "hapus organisasi",
                "kunci profil",
                "ubah jurusan",
                "ganti jurusan",
                "ubah ipk",
                "ganti ipk",
                "rencana pengembangan",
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

        # Blokir tabrakan umum jika tidak membawa konteks produktivitas/jadwal/tugas.
        punya_konteks_produktivitas = any(k in teks for k in _KATA_PRODUKTIVITAS)
        if not punya_konteks_produktivitas:
            if any(
                k in teks
                for k in ("beasiswa", "lpdp", "kip", "chevening", "erasmus", "daad")
            ):
                return 0.0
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
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "kampus",
                    "universitas",
                    "prodi",
                    "program studi",
                    "mata kuliah",
                    "matkul",
                )
            ):
                return 0.0
            if any(
                k in teks
                for k in ("soal", "ujian", "kuis", "quiz", "tryout", "try out", "exam")
            ):
                return 0.0
            if any(
                k in teks
                for k in (
                    "profil",
                    "skill",
                    "keterampilan",
                    "kursus",
                    "pelatihan",
                    "sertifikasi",
                )
            ):
                return 0.0

        return super().match_score(query)

    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        return productivity_tools.detect_intent(request.query)

    def render_result(self, request: AgentRequest, facts: dict) -> str:
        return productivity_tools.render(facts)