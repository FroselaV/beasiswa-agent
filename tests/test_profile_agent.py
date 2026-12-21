"""Test Agent 1: profil & pengembangan mahasiswa."""

from __future__ import annotations

import pytest

from agents.profile_agent import tools as profile_tools
from shared.exceptions import NotFoundError, ValidationProblem
from shared.schemas import StudentProfile


def _jalankan(coro):
    import asyncio

    return asyncio.run(coro)


def test_analisis_profil_lengkap(profil) -> None:
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    assert hasil["action"] == "analyzed"
    assert 0 <= hasil["readiness_score"] <= 100
    assert hasil["strengths"], "harus ada kekuatan yang teridentifikasi"
    assert isinstance(hasil["skill_gaps"], list)
    assert hasil["development"], "harus ada rencana pengembangan"
    assert hasil["analysis_id"]


def test_analisis_tersimpan_di_database(profil) -> None:
    from backend.db import repositories as repo

    _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    riwayat = repo.list_analyses(profil.id)

    assert riwayat
    assert riwayat[0]["student_id"] == profil.id
    assert riwayat[0]["readiness_score"] >= 0


def test_skor_kesiapan_naik_saat_profil_lebih_kuat() -> None:
    dari_rules = profile_tools.hitung_readiness

    lemah = StudentProfile(name="A", major="Sistem Informasi", gpa=2.5)
    kuat = StudentProfile(
        name="B",
        major="Sistem Informasi",
        gpa=3.9,
        english_score=600,
        skills=[
            profile_tools.Skill(name="Python", level=5),
            profile_tools.Skill(name="SQL", level=4),
        ],
        experiences=[
            profile_tools.Experience(kind="prestasi", title="Juara 1", level="internasional"),
            profile_tools.Experience(kind="organisasi", title="BEM", role="Ketua"),
        ],
    )

    skor_lemah, _ = dari_rules(lemah)
    skor_kuat, _ = dari_rules(kuat)
    assert skor_kuat > skor_lemah


def test_gpa_rendah_muncul_sebagai_kelemahan(profil) -> None:
    from backend.db import repositories as repo

    profil.gpa = 2.4
    repo.upsert_student(profil)
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    assert any("IPK" in item for item in hasil["weaknesses"])
    assert any("IPK" in item["activity"] for item in hasil["development"])


def test_update_profile_ipk(profil) -> None:
    hasil = _jalankan(profile_tools.update_profile("ipk", "3.85", student_id=profil.id))
    assert hasil["action"] == "updated"
    assert hasil["gpa"] == 3.85


def test_update_profile_field_tidak_dikenal(profil) -> None:
    with pytest.raises(ValidationProblem):
        _jalankan(profile_tools.update_profile("warna_favorit", "biru", student_id=profil.id))


def test_update_profile_ipk_tidak_sah(profil) -> None:
    with pytest.raises(ValidationProblem):
        _jalankan(profile_tools.update_profile("ipk", "9.9", student_id=profil.id))


def test_update_profile_jenjang(profil) -> None:
    hasil = _jalankan(profile_tools.update_profile("jenjang", "s2", student_id=profil.id))
    assert hasil["profile"]["degree"] == "S2"


def test_tambah_skill(profil) -> None:
    hasil = _jalankan(profile_tools.add_skill("Tableau", level=4, student_id=profil.id))
    assert hasil["action"] == "skill_added"
    nama = [item["name"] for item in hasil["profile"]["skills"]]
    assert "Tableau" in nama


def test_tambah_skill_level_tidak_sah(profil) -> None:
    with pytest.raises(ValidationProblem):
        _jalankan(profile_tools.add_skill("X", level=9, student_id=profil.id))


def test_tambah_pengalaman(profil) -> None:
    hasil = _jalankan(
        profile_tools.add_experience(
            "prestasi", "Juara 1 Lomba Data", level="nasional", year=2026, student_id=profil.id
        )
    )
    assert hasil["action"] == "experience_added"
    assert hasil["jumlah_pengalaman"] >= 3


def test_profil_tidak_ada_menghasilkan_pesan_jelas() -> None:
    with pytest.raises(NotFoundError) as info:
        _jalankan(profile_tools.analyze_profile(student_id="tidak-ada"))
    assert "profil" in info.value.message.lower()


@pytest.mark.parametrize(
    ("query", "tool"),
    [
        ("tolong analisis profil saya", "analyze_profile"),
        ("apa kekuatan dan kelemahan saya", "analyze_profile"),
        ("lihat profil saya", "get_profile"),
        ("saya mau ikut kursus apa", "analyze_profile"),
    ],
)
def test_detect_intent_profil(query: str, tool: str) -> None:
    call = profile_tools.detect_intent(query)
    assert call is not None
    assert call.name == tool
