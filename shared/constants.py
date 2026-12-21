"""Konstanta bersama: nama agent, jenjang, dan bobot penilaian."""

from __future__ import annotations

from enum import StrEnum


class AgentName(StrEnum):
    """Empat agent sesuai konsep proyek."""

    PROFILE = "profile_agent"
    SCHOLARSHIP = "scholarship_agent"
    CAMPUS = "campus_agent"
    EXAM = "exam_agent"
    PRODUCTIVITY = "productivity_agent"
    FINANCE = "finance_agent"


AGENT_LABELS: dict[str, str] = {
    AgentName.PROFILE.value: "Profil & Pengembangan Mahasiswa",
    AgentName.SCHOLARSHIP.value: "Rekomendasi Beasiswa",
    AgentName.CAMPUS.value: "Kampus & Program Studi",
    AgentName.EXAM.value: "Persiapan Ujian Beasiswa",
    AgentName.PRODUCTIVITY.value: "Produktivitas & Manajemen Waktu",
    AgentName.FINANCE.value: "Perencanaan Keuangan Mahasiswa",
}

AGENT_DESCRIPTIONS: dict[str, str] = {
    AgentName.PROFILE.value: (
        "Mengumpulkan profil (latar belakang, organisasi, prestasi, keterampilan), "
        "menganalisis kekuatan & kelemahan, lalu menyusun rencana pengembangan diri."
    ),
    AgentName.SCHOLARSHIP.value: (
        "Mengklasifikasikan beasiswa dan menghitung tingkat kecocokan dengan profil "
        "mahasiswa memakai content-based filtering + weighted scoring."
    ),
    AgentName.CAMPUS.value: (
        "Memberi informasi universitas & program studi: kurikulum, mata kuliah, "
        "kompetensi lulusan, dan prospek karier."
    ),
    AgentName.EXAM.value: (
        "Menyiapkan ujian tertulis seleksi beasiswa: latihan soal bahasa Inggris, "
        "numerik, logika, dan kemampuan akademik; kuis berbatas waktu; penilaian "
        "otomatis; pembahasan; serta rekomendasi materi yang perlu diperbaiki."
    ),
    AgentName.PRODUCTIVITY.value: (
        "Mengelola jadwal kuliah, tugas, organisasi, dan kegiatan pribadi: menyusun "
        "prioritas berbasis urgensi-kepentingan-tenggat, mendeteksi bentrokan jadwal, "
        "memberi saran penjadwalan ulang, dan mengingatkan tenggat yang mendekat."
    ),
    AgentName.FINANCE.value: (
        "Mengatur anggaran bulanan mahasiswa (50/20/20/10), mencatat pengeluaran, "
        "mengevaluasi arus kas, serta menghitung simulasi tabungan persiapan beasiswa "
        "dan estimasi biaya hidup negara tujuan."
    ),
}

#: Kategori pos anggaran & pengeluaran mahasiswa.
FINANCE_CATEGORIES: dict[str, str] = {
    "pokok": "Kebutuhan Pokok (Makan, Kos, Transport)",
    "akademik": "Akademik & Persiapan Beasiswa",
    "tabungan": "Tabungan & Dana Darurat",
    "pribadi": "Kebutuhan Pribadi & Fleksibel",
}

#: Proporsi bawaan alokasi anggaran bulanan (%).
DEFAULT_BUDGET_RATIOS: dict[str, float] = {
    "pokok": 50.0,
    "akademik": 20.0,
    "tabungan": 20.0,
    "pribadi": 10.0,
}

#: Jenis kegiatan yang dikelola agen produktivitas.
ACTIVITY_TYPES: dict[str, str] = {
    "akademik": "Akademik (kuliah, tugas, praktikum)",
    "organisasi": "Organisasi / kepanitiaan",
    "pribadi": "Pribadi",
    "lainnya": "Lainnya",
}

#: Label tingkat kepentingan 1-5.
IMPORTANCE_LABELS: dict[int, str] = {
    1: "sangat rendah",
    2: "rendah",
    3: "sedang",
    4: "tinggi",
    5: "sangat tinggi",
}



#: Ambang hari agar sebuah tenggat dianggap "mendesak".
URGENT_DAYS: int = 3
#: Jendela bawaan untuk pengingat (hari).
REMINDER_DAYS: int = 7

#: Kategori materi ujian tertulis beasiswa.
EXAM_CATEGORIES: dict[str, str] = {
    "bahasa_inggris": "Bahasa Inggris",
    "numerik": "Numerik",
    "logika": "Logika",
    "akademik": "Kemampuan Akademik",
}

#: Tingkat kesulitan soal.
EXAM_LEVELS: dict[str, str] = {
    "mudah": "Mudah",
    "sedang": "Sedang",
    "sulit": "Sulit",
}

#: Jumlah soal bawaan per sesi latihan.
EXAM_DEFAULT_QUESTIONS: int = 5

#: Waktu pengerjaan (detik) per soal, dibedakan menurut tingkat kesulitan.
#: Batas waktu sesi = jumlah soal x waktu per soal tingkat yang dipilih.
EXAM_SECONDS_BY_LEVEL: dict[str, int] = {
    "mudah": 60,
    "sedang": 90,
    "sulit": 120,
}

#: Waktu per soal cadangan bila tingkat tidak dikenali (sama dengan "sedang").
EXAM_SECONDS_PER_QUESTION: int = EXAM_SECONDS_BY_LEVEL["sedang"]

#: Jenjang pendidikan yang dikenal.
DEGREE_LEVELS: tuple[str, ...] = ("D3", "D4", "S1", "S2", "S3")

#: Bobot weighted scoring untuk rekomendasi beasiswa (jumlah = 1.0).
#: Dipakai di agents/scholarship_agent/scoring.py dan dijelaskan di README.
MATCH_WEIGHTS: dict[str, float] = {
    "gpa": 0.30,        # IPK terhadap syarat minimal
    "field": 0.25,      # kesesuaian bidang studi / minat
    "degree": 0.15,     # jenjang studi
    "country": 0.15,    # negara tujuan
    "achievement": 0.10,  # prestasi & keterampilan pendukung
    "deadline": 0.05,   # masih ada waktu untuk mendaftar
}

#: Skor minimal agar sebuah beasiswa masuk daftar rekomendasi.
MIN_MATCH_SCORE: float = 35.0

#: Tingkat prestasi -> poin (dipakai pada komponen "achievement").
ACHIEVEMENT_POINTS: dict[str, int] = {
    "internasional": 100,
    "nasional": 80,
    "wilayah": 60,
    "lokal": 40,
    "lainnya": 30,
}
