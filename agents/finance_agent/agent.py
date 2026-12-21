"""Agent 6 — Perencanaan Keuangan Mahasiswa."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.finance_agent import tools as finance_tools
from shared.constants import AgentName
from shared.schemas import AgentRequest
from shared.tools import ToolCall
from shared.utils import normalize

_KATA_KEUANGAN = (
    "keuangan",
    "rencana keuangan",
    "anggaran",
    "budget",
    "pengeluaran",
    "transaksi",
    "nabung",
    "tabungan",
    "simulasi dana",
    "simulasi tabungan",
    "target dana",
    "biaya hidup",
    "estimasi biaya",
    "biaya studi",
    "dana awal",
    "biaya ielts",
    "biaya toefl",
    "arus kas",
    "cashflow",
    "defisit",
    "surplus",
    "saldo",
    "sisa uang",
    "sisa anggaran",
    "uang saku",
    "hemat",
    "atur anggaran",
    "ubah anggaran",
    "ganti anggaran",
    "set anggaran",
    "catat pengeluaran",
    "ubah pengeluaran",
    "edit pengeluaran",
    "hapus pengeluaran",
    "daftar pengeluaran",
    "riwayat pengeluaran",
    "reset pengeluaran",
    "hapus transaksi",
    "batalkan pengeluaran",
)


class FinanceAgent(BaseAgent):
    name = AgentName.FINANCE
    description = (
        "Mengatur anggaran bulanan mahasiswa (50/20/20/10), mencatat, mengubah, "
        "menampilkan, menghapus, atau mereset pengeluaran, mengevaluasi arus kas, "
        "serta menghitung simulasi tabungan persiapan beasiswa dan estimasi biaya "
        "hidup negara tujuan."
    )
    keywords = (
        "keuangan",
        "rencana keuangan",
        "evaluasi keuangan",
        "status keuangan",
        "anggaran",
        "anggaran bulanan",
        "atur anggaran",
        "set anggaran",
        "ubah anggaran",
        "ganti anggaran",
        "sisa anggaran",
        "budget",
        "pengeluaran",
        "daftar pengeluaran",
        "riwayat pengeluaran",
        "list pengeluaran",
        "evaluasi pengeluaran",
        "catat pengeluaran",
        "tambah pengeluaran",
        "ubah pengeluaran",
        "edit pengeluaran",
        "ganti pengeluaran",
        "hapus pengeluaran",
        "batalkan pengeluaran",
        "reset pengeluaran",
        "hapus semua pengeluaran",
        "hapus transaksi",
        "nabung",
        "tabungan",
        "arus kas",
        "cashflow",
        "biaya",
        "uang",
        "uang saku",
        "sisa uang",
        "hemat",
        "defisit",
        "surplus",
        "saldo",
        "biaya hidup",
        "estimasi biaya",
        "biaya studi",
        "dana awal",
        "biaya ielts",
        "biaya toefl",
        "simulasi dana",
        "simulasi tabungan",
        "target dana",
    )
    tools = finance_tools.TOOLS
    pakai_narasi_llm = False
    tool_instruction = (
        "BATASAN CAKUPAN: Kamu hanya menangani perencanaan anggaran bulanan (50/20/20/10), "
        "pencatatan/perubahan/penghapusan/reset/daftar pengeluaran, evaluasi arus kas, "
        "simulasi tabungan persiapan beasiswa (seperti TOEFL/IELTS), dan estimasi biaya "
        "hidup negara tujuan. Tidak ada fitur pencatatan pemasukan tambahan di modul ini. "
        "Jika pengguna meminta hal di luar cakupan (ubah/analisis profil atau skor bahasa, "
        "rekomendasi/deadline/kandidat beasiswa, profil/kurikulum/kandidat kampus atau "
        "prospek karier, latihan soal/ujian, atau jadwal/tugas), tolak dengan sopan dan "
        "arahkan ke tab fitur yang sesuai.\n\n"
        "Gunakan atur_anggaran_bulanan untuk menetapkan anggaran bulanan, "
        "catat_pengeluaran untuk menambah transaksi, ubah_pengeluaran_by_query untuk "
        "mengubah deskripsi/nominal/kategori/tanggal transaksi, hapus_pengeluaran atau "
        "hapus_pengeluaran_by_query untuk menghapus satu transaksi, reset_pengeluaran_bulan "
        "untuk menghapus seluruh transaksi satu bulan, daftar_pengeluaran untuk daftar "
        "transaksi (filter bulan/kategori/limit), ringkasan_keuangan untuk evaluasi arus "
        "kas, simulasi_dana_beasiswa untuk simulasi tabungan, estimasi_biaya_negara untuk "
        "biaya hidup negara tujuan, serta minta_klarifikasi bila nominal/detail belum lengkap."
    )

    def match_score(self, query: str) -> float:
        teks = normalize(query)
        ada_aksi_transaksi = any(
            k in teks for k in ("catat", "pengeluaran", "transaksi", "beli ", "bayar ")
        )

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
                "kuis",
                "quiz",
                "exam",
            )
        ):
            return 0.0

        if not ada_aksi_transaksi and any(
            k in teks for k in ("tryout", "try out", "ujian")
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
                "evaluasi profil",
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
                "ubah skor inggris",
                "ubah skor toefl",
                "ubah skor ielts",
                "ganti toefl",
                "ganti ielts",
                "rencana pengembangan",
                "cari kursus",
                "rekomendasi kursus",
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
                "tambah kegiatan",
                "tambah tugas",
                "tambah jadwal",
                "tambah agenda",
                "catat kegiatan",
                "catat tugas",
                "ubah kegiatan",
                "ubah tugas",
                "geser jadwal",
                "ubah tenggat",
                "ganti tenggat",
                "selesaikan kegiatan",
                "selesaikan tugas",
                "tandai selesai",
                "hapus kegiatan",
                "hapus tugas",
                "hapus jadwal",
                "daftar kegiatan",
                "daftar tugas",
                "jadwal kuliah",
                "jadwal mingguan",
                "bentrok jadwal",
                "bentrokan",
                "tabrakan jadwal",
                "pengingat tenggat",
            )
        ):
            return 0.0

        # Blokir tabrakan umum jika tidak membawa konteks keuangan/anggaran/transaksi.
        punya_konteks_keuangan = any(k in teks for k in _KATA_KEUANGAN)
        if not punya_konteks_keuangan:
            if any(
                k in teks
                for k in ("beasiswa", "lpdp", "kip", "chevening", "erasmus", "daad")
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
            if any(
                k in teks for k in ("kampus", "universitas", "prodi", "program studi")
            ):
                return 0.0
            if any(
                k in teks
                for k in ("profil", "skill", "keterampilan", "sertifikasi", "soal")
            ):
                return 0.0

        return super().match_score(query)

    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        return finance_tools.detect_intent(request.query)

    def render_result(self, request: AgentRequest, facts: dict) -> str:
        return finance_tools.render(facts)