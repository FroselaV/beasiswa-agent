"""Test: SEMUA jurusan mendapat saran pengembangan (tidak ada yang kosong)."""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import tools as profile_tools
from agents.profile_agent.playbooks import (
    GENERIC_PLAYBOOK,
    RUMPUN_PLAYBOOK,
    klasifikasi_rumpun,
    selesaikan_playbook,
)
from backend.db import repositories as repo
from shared.schemas import Experience, Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _buat(major: str, **overrides) -> StudentProfile:
    data = {
        "name": "Mahasiswa Uji",
        "university": "Universitas Uji",
        "major": major,
        "degree": "S1",
        "semester": 4,
        "gpa": 3.5,
        "destination_countries": ["Indonesia"],
        "field_interest": [],
        "english_score": 580,
        "experiences": [
            Experience(kind="organisasi", title="BEM", role="Anggota", level="lokal"),
            Experience(kind="prestasi", title="Juara 2 Lomba", level="nasional"),
        ],
        "skills": [Skill(name="Analisis data", level=4), Skill(name="Komunikasi", level=4)],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


# ── playbook fleksibel ──────────────────────────────────────────────
@pytest.mark.parametrize(
    ("jurusan", "rumpun"),
    [
        ("Kedokteran", "kesehatan"),
        ("Teknik Mesin", "teknik"),
        ("Sastra Inggris", "humaniora"),
        ("PGSD", "pendidikan"),
        ("Astronomi", "sains"),
        ("Teknologi Pangan", "pertanian"),
        ("Ilmu Komunikasi", "sosial"),
        ("Akuntansi", "ekonomi"),
        ("Bisnis Digital", "ekonomi"),
        ("Pendidikan Dokter Gigi", "kesehatan"),
    ],
)
def test_rumpun_dikenali(jurusan: str, rumpun: str) -> None:
    assert klasifikasi_rumpun(jurusan) == rumpun


def test_jurusan_ngawur_dapat_playbook_umum() -> None:
    hasil = selesaikan_playbook("Astronautika Terapan", {})
    assert hasil == GENERIC_PLAYBOOK
    assert hasil["development"]


def test_playbook_selalu_punya_development() -> None:
    for nama in ("Kedokteran", "Sastra Jawa", "Teknik Nuklir", "Entah Apa"):
        isi = selesaikan_playbook(nama, {})
        assert isi["development"], nama
        assert len(isi["skills"]) >= 3


@pytest.mark.parametrize("rumpun", list(RUMPUN_PLAYBOOK))
def test_semua_rumpun_lengkap(rumpun: str) -> None:
    isi = RUMPUN_PLAYBOOK[rumpun]
    assert isi["development"], rumpun
    assert isi["prestasi"], rumpun
    assert len(isi["skills"]) >= 3, rumpun


# ── inti keluhan: rencana tidak boleh kosong ────────────────────────
@pytest.mark.parametrize(
    "jurusan",
    [
        "Kedokteran",
        "Sastra Inggris",
        "PGSD",
        "Astronomi",
        "Teknik Mesin",
        "Ilmu Komunikasi",
        "Teknologi Pangan",
        "Astronautika",
    ],
)
def test_rencana_minimal_tiga_untuk_semua_jurusan(jurusan: str) -> None:
    profil = _buat(jurusan)
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    assert len(hasil["development"]) >= 3, f"{jurusan}: {hasil['development']}"
    assert hasil["skill_gaps"], f"{jurusan}: celah keterampilan kosong"


def test_profil_lengkap_tetap_dapat_saran() -> None:
    """Kasus ekstrem: semua sudah bagus + jurusan tak terdaftar."""
    profil = _buat(
        "Astronautika",
        gpa=3.95,
        english_score=640,
        experiences=[
            Experience(kind="organisasi", title="BEM", role="Ketua", level="lokal"),
            Experience(kind="prestasi", title="Juara 1 Internasional", level="internasional"),
        ],
        skills=[
            Skill(name="Analisis data", level=5),
            Skill(name="Komunikasi", level=5),
            Skill(name="Penulisan laporan", level=4),
        ],
    )
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    assert len(hasil["development"]) >= 3
    assert all(item["activity"] for item in hasil["development"])


def test_tidak_ada_saran_dobel() -> None:
    profil = _buat("Kedokteran")
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    aktivitas = [item["activity"].lower() for item in hasil["development"]]
    assert len(aktivitas) == len(set(aktivitas))


def test_semua_prioritas_valid() -> None:
    profil = _buat("Sastra Inggris")
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    for item in hasil["development"]:
        assert item["priority"] in {"tinggi", "sedang", "rendah"}
        assert item["kind"] in {"kursus", "pelatihan", "sertifikasi", "aktivitas", "lainnya"}


def test_jurusan_spesifik_tetap_dapat_saran_spesifik() -> None:
    """Jurusan yang ada di playbook tidak boleh jatuh ke saran umum."""
    profil = _buat("Ilmu Hukum")
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    teks = " ".join(item["activity"].lower() for item in hasil["development"])

    assert "firma hukum" in teks or "advokat" in teks or "legal drafting" in teks
