"""Skema data (Pydantic v2) yang dipakai bersama agent, API, dan database."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from shared.constants import AgentName
from shared.utils import normalize

# ── Profil mahasiswa ────────────────────────────────────────────────
ExperienceKind = Literal["organisasi", "prestasi", "kegiatan", "kerja", "lainnya"]

#: Sinonim jenis pengalaman -> nilai yang sah. Dipakai supaya user bebas menulis
#: "kompetisi", "lomba", "magang", "kepanitiaan" tanpa ditolak validasi.
KIND_ALIASES: dict[str, str] = {
    "organisasi": "organisasi",
    "himpunan": "organisasi",
    "bem": "organisasi",
    "ukm": "organisasi",
    "komunitas": "organisasi",
    "prestasi": "prestasi",
    "kompetisi": "prestasi",
    "lomba": "prestasi",
    "juara": "prestasi",
    "penghargaan": "prestasi",
    "kegiatan": "kegiatan",
    "kepanitiaan": "kegiatan",
    "volunteer": "kegiatan",
    "relawan": "kegiatan",
    "seminar": "kegiatan",
    "kerja": "kerja",
    "pekerjaan": "kerja",
    "magang": "kerja",
    "internship": "kerja",
    "lainnya": "lainnya",
}

#: Sinonim tingkat prestasi -> lokal / wilayah / nasional / internasional.
LEVEL_ALIASES: dict[str, str] = {
    "internasional": "internasional",
    "international": "internasional",
    "global": "internasional",
    "nasional": "nasional",
    "national": "nasional",
    "wilayah": "wilayah",
    "regional": "wilayah",
    "provinsi": "wilayah",
    "lokal": "lokal",
    "universitas": "lokal",
    "kampus": "lokal",
    "fakultas": "lokal",
    "sekolah": "lokal",
    "kota": "lokal",
}


class Experience(BaseModel):
    kind: ExperienceKind = "kegiatan"
    title: str
    role: str | None = None
    year: int | None = None
    #: Untuk prestasi: lokal / wilayah / nasional / internasional
    level: str | None = None
    description: str | None = None

    @field_validator("kind", mode="before")
    @classmethod
    def _rapikan_kind(cls, nilai: Any) -> Any:
        """Terima sinonim ("kompetisi", "magang") tanpa menggagalkan permintaan."""
        if isinstance(nilai, str):
            return KIND_ALIASES.get(normalize(nilai), "lainnya")
        return nilai

    @field_validator("level", mode="before")
    @classmethod
    def _rapikan_level(cls, nilai: Any) -> Any:
        if isinstance(nilai, str):
            bersih = normalize(nilai)
            if not bersih:
                return None
            return LEVEL_ALIASES.get(bersih, bersih)
        return nilai


class Skill(BaseModel):
    name: str
    level: int = Field(default=3, ge=1, le=5)


#: Status pengguna. Menentukan field yang wajib dan jenjang yang dicari.
StudentStatus = Literal["siswa_sma", "mahasiswa", "lulusan", "profesional"]

#: Jenjang yang bisa dicari agen kampus/beasiswa.
JENJANG = ("S1", "S2", "S3")

#: Jenjang lanjutan setelah jenjang saat ini.
JENJANG_BERIKUTNYA: dict[str, str] = {"S1": "S2", "S2": "S3", "S3": "S3"}

#: Sinonim status -> nilai sah, supaya user bebas menulis.
STATUS_ALIASES: dict[str, str] = {
    "siswa_sma": "siswa_sma",
    "siswa": "siswa_sma",
    "sma": "siswa_sma",
    "smk": "siswa_sma",
    "pelajar": "siswa_sma",
    "calon mahasiswa": "siswa_sma",
    "mahasiswa": "mahasiswa",
    "mahasiswi": "mahasiswa",
    "kuliah": "mahasiswa",
    "lulusan": "lulusan",
    "alumni": "lulusan",
    "fresh graduate": "lulusan",
    "profesional": "profesional",
    "kerja": "profesional",
    "karyawan": "profesional",
}


def clamp_angka(nilai: float, bawah: float, atas: float) -> float:
    return max(bawah, min(atas, nilai))


class StudentProfile(BaseModel):
    id: str | None = None
    name: str = "Mahasiswa"
    email: str | None = None
    university: str | None = None
    major: str = ""
    degree: str = "S1"
    #: siswa_sma | mahasiswa | lulusan | profesional
    student_status: str = "mahasiswa"
    #: Jenjang yang DICARI. Kosong = otomatis (siswa SMA -> S1, lainnya -> degree).
    target_degree: str = ""
    semester: int | None = None
    gpa: float = Field(default=3.0, ge=0, le=4)
    #: Rata-rata rapor 0-100 (dipakai siswa SMA sebagai pengganti IPK).
    grade_average: float | None = Field(default=None, ge=0, le=100)
    #: Dipertahankan untuk kompatibilitas; diisi otomatis dari negara pertama.
    destination_country: str | None = None
    #: Mahasiswa boleh memilih lebih dari satu negara tujuan.
    destination_countries: list[str] = Field(default_factory=list)
    field_interest: list[str] = Field(default_factory=list)
    english_score: int | None = None
    experiences: list[Experience] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    #: Diisi server saat profil disimpan & dikunci; kiriman dari klien diabaikan.
    locked_at: str | None = None

    @field_validator("student_status", mode="before")
    @classmethod
    def _rapikan_status(cls, nilai: Any) -> Any:
        if isinstance(nilai, str):
            return STATUS_ALIASES.get(normalize(nilai), "mahasiswa")
        return nilai

    @field_validator("target_degree", mode="before")
    @classmethod
    def _rapikan_jenjang(cls, nilai: Any) -> Any:
        if isinstance(nilai, str):
            bersih = nilai.strip().upper()
            return bersih if bersih in JENJANG else ""
        return nilai or ""

    @model_validator(mode="after")
    def _rapikan_negara(self) -> StudentProfile:
        """Selaraskan `destination_country` (lama) dengan daftar negara baru."""
        dibersihkan = [
            item.strip() for item in self.destination_countries if item and item.strip()
        ]
        if (
            not dibersihkan
            and self.destination_country
            and self.destination_country.strip()
        ):
            dibersihkan = [self.destination_country.strip()]
        self.destination_countries = dibersihkan
        self.destination_country = dibersihkan[0] if dibersihkan else None
        return self

    @property
    def jenjang_target(self) -> str:
        """Jenjang yang dicari agen kampus & beasiswa.

        Prioritas: target_degree yang diisi user -> S1 untuk siswa SMA ->
        jenjang saat ini (mahasiswa yang belum menentukan tujuan).
        """
        if self.target_degree:
            return self.target_degree
        if self.student_status == "siswa_sma":
            return "S1"
        return self.degree or "S1"

    @property
    def gpa_efektif(self) -> float:
        """IPK setara: siswa SMA memakai rata-rata rapor (dibagi 25)."""
        if self.student_status == "siswa_sma" and self.grade_average:
            return clamp_angka(self.grade_average / 25.0, 0.0, 4.0)
        return self.gpa

    @property
    def negara_tujuan(self) -> list[str]:
        """Daftar negara tujuan yang dipakai perhitungan skor."""
        if self.destination_countries:
            return list(self.destination_countries)
        return [self.destination_country] if self.destination_country else []


class DevelopmentItem(BaseModel):
    activity: str
    kind: Literal["kursus", "pelatihan", "sertifikasi", "aktivitas", "lainnya"] = (
        "pelatihan"
    )
    reason: str = ""
    priority: Literal["tinggi", "sedang", "rendah"] = "sedang"
    target: str | None = None


class ProfileAnalysis(BaseModel):
    student_id: str | None = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    skill_gaps: list[str] = Field(default_factory=list)
    development: list[DevelopmentItem] = Field(default_factory=list)
    readiness_score: float = 0.0
    summary: str = ""


# ── Beasiswa & rekomendasi ──────────────────────────────────────────
class Scholarship(BaseModel):
    id: str
    name: str
    provider: str
    country: str
    degree_levels: list[str] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)  # ["semua"] = tanpa batasan
    min_gpa: float = 0.0
    funding: str = ""
    funding_amount: int | None = None
    deadline: str | None = None
    requirements: list[str] = Field(default_factory=list)
    benefits: list[str] = Field(default_factory=list)
    language_requirement: str | None = None
    source_url: str | None = None
    #: Halaman pendaftaran (null bila belum ada yang terverifikasi).
    apply_url: str | None = None


class MatchResult(BaseModel):
    scholarship: Scholarship
    score: float = 0.0
    breakdown: dict[str, float] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


# ── Kampus & program studi ──────────────────────────────────────────
class Course(BaseModel):
    semester: int
    name: str
    credits: int = 3
    competencies: list[str] = Field(default_factory=list)


class CareerProspect(BaseModel):
    position: str
    industry: str | None = None
    salary_range: str | None = None


class StudyProgram(BaseModel):
    id: str
    #: Diisi otomatis dari universitas induk (data JSON bersarang).
    university_id: str = ""
    name: str
    degree: str = "S1"
    faculty: str | None = None
    accreditation: str | None = None
    description: str = ""
    courses: list[Course] = Field(default_factory=list)
    careers: list[CareerProspect] = Field(default_factory=list)
    competencies: list[str] = Field(default_factory=list)


class University(BaseModel):
    id: str
    name: str
    country: str
    city: str | None = None
    ranking: int | None = None
    profile: str = ""
    admission_requirements: list[str] = Field(default_factory=list)
    website: str | None = None
    programs: list[StudyProgram] = Field(default_factory=list)


# ── Percakapan ──────────────────────────────────────────────────────
JENIS_AKTIVITAS_ALIAS: dict[str, str] = {
    "akademik": "akademik",
    "kuliah": "akademik",
    "tugas": "akademik",
    "praktikum": "akademik",
    "ujian": "akademik",
    "belajar": "akademik",
    "organisasi": "organisasi",
    "kepanitiaan": "organisasi",
    "rapat": "organisasi",
    "bem": "organisasi",
    "himpunan": "organisasi",
    "pribadi": "pribadi",
    "keluarga": "pribadi",
    "olahraga": "pribadi",
    "lainnya": "lainnya",
}


class Activity(BaseModel):
    """Satu kegiatan mahasiswa (kuliah, tugas, organisasi, pribadi)."""

    id: str = ""
    student_id: str | None = None
    nama: str
    jenis: str = "akademik"
    #: Waktu mulai & selesai dalam ISO ("2026-12-01T08:00"); boleh kosong.
    mulai: str | None = None
    selesai: str | None = None
    #: Tenggat penyelesaian (ISO tanggal atau tanggal+waktu).
    tenggat: str | None = None
    #: Tingkat kepentingan 1-5.
    kepentingan: int = Field(default=3, ge=1, le=5)
    catatan: str | None = None
    selesai_dikerjakan: bool = False
    dibuat_at: str = ""

    @field_validator("jenis", mode="before")
    @classmethod
    def _rapikan_jenis(cls, nilai: Any) -> Any:
        if isinstance(nilai, str):
            return JENIS_AKTIVITAS_ALIAS.get(normalize(nilai), "lainnya")
        return nilai


class ExamQuestion(BaseModel):
    """Satu soal pilihan ganda. Jawaban benar tidak dikirim ke klien sebelum dinilai."""

    id: str
    kategori: str
    tingkat: str
    pertanyaan: str
    pilihan: dict[str, str] = Field(default_factory=dict)  # {"A": "...", ...}
    jawaban: str = ""  # kunci, hanya dipakai server
    pembahasan: str = ""


class ExamSession(BaseModel):
    """Satu sesi latihan beserta hasil penilaiannya."""

    id: str
    student_id: str | None = None
    kategori: str = "campuran"
    tingkat: str = "sedang"
    batas_detik: int = 450
    soal: list[ExamQuestion] = Field(default_factory=list)
    mulai_at: str = ""
    selesai_at: str | None = None
    skor: float | None = None
    benar: int = 0
    total: int = 0
    rincian: list[dict[str, Any]] = Field(default_factory=list)


def _bersihkan_agent_opsional(nilai: Any) -> Any:
    if isinstance(nilai, str) and not nilai.strip():
        return None
    return nilai


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None
    student_id: str | None = None
    active_agent: AgentName | None = None

    @field_validator("active_agent", mode="before")
    @classmethod
    def _rapikan_active_agent(cls, nilai: Any) -> Any:
        return _bersihkan_agent_opsional(nilai)


class ProfileChangeRequest(BaseModel):
    """Pesan ke chatbot perubahan profil."""

    message: str = Field(default="", max_length=500)


class SkillCheckRequest(BaseModel):
    """Cek satu keterampilan tambahan sendiri (di luar daftar)."""

    nama: str = Field(default="", max_length=80)


class AgentChatRequest(ChatRequest):
    """Pesan ke chatbot satu agent + pertanyaan user sebelumnya (konteks lanjutan)."""

    history: list[str] = Field(default_factory=list, max_length=10)


class AgentRequest(BaseModel):
    query: str
    student_id: str | None = None
    history: list[str] = Field(default_factory=list, max_length=10)
    active_agent: AgentName | None = None

    @field_validator("active_agent", mode="before")
    @classmethod
    def _rapikan_active_agent(cls, nilai: Any) -> Any:
        return _bersihkan_agent_opsional(nilai)


class AgentResult(BaseModel):
    agent: AgentName
    answer: str
    confidence: float = 0.5
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    out_of_scope: bool = False
    redirect_agent: AgentName | None = None
    redirect_label: str | None = None
    data_changed: bool = False


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    agents_used: list[AgentName] = Field(default_factory=list)
    results: list[AgentResult] = Field(default_factory=list)
    active_agent: AgentName | None = None
    out_of_scope: bool = False
    redirect_agent: AgentName | None = None
    redirect_label: str | None = None
    data_changed: bool = False