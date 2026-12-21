"""Test perbaikan: negara berganda, katalog luas, dan saran pengembangan per bidang."""

from __future__ import annotations

import asyncio

import pytest

from agents.campus_agent import tools as campus_tools
from agents.profile_agent import tools as profile_tools
from agents.scholarship_agent import tools as scholarship_tools
from agents.scholarship_agent.scoring import country_component
from backend.db import repositories as repo
from shared.schemas import Experience, Scholarship, Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _profil_hukum(**overrides) -> StudentProfile:
    data = {
        "name": "Andi Pratama",
        "university": "Universitas Gadjah Mada",
        "major": "Ilmu Hukum",
        "degree": "S1",
        "semester": 6,
        "gpa": 3.72,
        "destination_countries": ["Amerika Serikat", "Inggris"],
        "field_interest": ["Hukum Internasional", "HAM"],
        "english_score": 610,
        "experiences": [
            Experience(kind="organisasi", title="BEM", role="Staff Kajian", level="lokal")
        ],
        "skills": [
            Skill(name="analytical thinking", level=5),
            Skill(name="legal research", level=4),
        ],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


# ── negara berganda ─────────────────────────────────────────────────
def test_beberapa_negara_disimpan() -> None:
    profil = _profil_hukum()
    assert profil.destination_countries == ["Amerika Serikat", "Inggris"]
    assert profil.destination_country == "Amerika Serikat"


def test_kompatibilitas_field_lama() -> None:
    """Profil lama yang hanya mengisi satu negara tetap bekerja."""
    profil = StudentProfile(name="X", major="Hukum", destination_country="Belanda")
    assert profil.destination_countries == ["Belanda"]
    assert profil.negara_tujuan == ["Belanda"]


def test_negara_kedua_tetap_dapat_skor_penuh() -> None:
    """Beasiswa di negara pilihan kedua tidak boleh dihukum."""
    profil = StudentProfile(
        name="X", major="Hukum", destination_countries=["Amerika Serikat", "Inggris"]
    )
    beasiswa_inggris = Scholarship(
        id="a", name="A", provider="P", country="Inggris", degree_levels=["S1"],
        fields=["semua"], min_gpa=3.0,
    )
    beasiswa_amerika = Scholarship(
        id="b", name="B", provider="P", country="Amerika Serikat", degree_levels=["S1"],
        fields=["semua"], min_gpa=3.0,
    )
    beasiswa_jepang = Scholarship(
        id="c", name="C", provider="P", country="Jepang", degree_levels=["S1"],
        fields=["semua"], min_gpa=3.0,
    )

    assert country_component(profil, beasiswa_inggris) == 100.0
    assert country_component(profil, beasiswa_amerika) == 100.0
    assert country_component(profil, beasiswa_jepang) == 40.0


def test_katalog_punya_beasiswa_amerika_untuk_s1() -> None:
    """Keluhan utama: tidak ada beasiswa AS untuk S1."""
    katalog = repo.list_scholarships()
    as_s1 = [
        item
        for item in katalog
        if item.country == "Amerika Serikat" and "S1" in item.degree_levels
    ]
    assert len(as_s1) >= 2


def test_rekomendasi_mahasiswa_hukum_mendapat_beasiswa_amerika() -> None:
    profil = _profil_hukum()
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=8, student_id=profil.id))

    negara = {item["country"] for item in hasil["matches"]}
    assert "Amerika Serikat" in negara, f"tidak ada beasiswa AS di hasil: {negara}"


def test_katalog_menjangkau_banyak_negara() -> None:
    negara = {item.country for item in repo.list_scholarships()}
    for wajib in ("Amerika Serikat", "Inggris", "Australia", "Belanda", "Jepang", "Indonesia"):
        assert wajib in negara, f"negara {wajib} tidak ada di katalog"


# ── saran pengembangan per bidang ──────────────────────────────────
def test_saran_pengembangan_spesifik_hukum() -> None:
    profil = _profil_hukum()
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    teks = " ".join(item["activity"].lower() for item in hasil["development"])

    assert "firma hukum" in teks or "advokat" in teks
    assert "legal drafting" in teks


def test_saran_tidak_dobel_moot_court() -> None:
    profil = _profil_hukum()
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    jumlah = sum(
        1 for item in hasil["development"] if "moot court" in item["activity"].lower()
    )
    assert jumlah == 1, f"moot court muncul {jumlah} kali"


def test_tidak_menyuruh_tes_bahasa_bila_skor_cukup() -> None:
    """ITP 610 setara IELTS 7.5 -- tidak perlu disuruh tes lagi."""
    profil = _profil_hukum()
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    saran_bahasa = [
        item for item in hasil["development"] if "ielts" in item["activity"].lower()
    ]
    assert saran_bahasa == []


def test_menyarankan_toefl_ibt_bila_belum_ada_skor_dan_target_amerika() -> None:
    profil = _profil_hukum(english_score=None)
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    activity = " ".join(item["activity"].lower() for item in hasil["development"])
    assert "toefl" in activity
    alasan = " ".join(item["reason"].lower() for item in hasil["development"])
    assert "amerika" in alasan


def test_celah_keterampilan_memakai_playbook_hukum() -> None:
    profil = _profil_hukum(skills=[Skill(name="public speaking", level=4)])
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    celah = " ".join(hasil["skill_gaps"]).lower()

    assert "legal" in celah or "putusan" in celah or "hukum" in celah


# ── kampus: hukum & prospek karier ─────────────────────────────────
def test_ada_program_studi_hukum() -> None:
    prodi = [item for item in repo.list_programs() if "hukum" in item.name.lower()]
    assert len(prodi) >= 3


def test_detail_kurikulum_hukum() -> None:
    hasil = _jalankan(campus_tools.program_detail("Ilmu Hukum di UGM"))
    assert hasil["action"] == "program"
    assert hasil["name"] == "Ilmu Hukum"
    # Kampus yang disebut di kalimat harus dihormati, bukan kampus pertama.
    assert "Gadjah" in hasil["university"], hasil["university"]
    assert hasil["total_mata_kuliah"] >= 5


def test_prospek_karier_hukum() -> None:
    hasil = _jalankan(campus_tools.career_prospects("Ilmu Hukum"))
    assert hasil["action"] == "careers"
    posisi = " ".join(item["position"].lower() for item in hasil["careers"])
    assert "legal" in posisi or "advokat" in posisi


def test_jumlah_katalog_meningkat(siapkan_database) -> None:
    assert repo.count_scholarships() >= 30
    assert repo.count_universities() >= 9
    assert repo.count_programs() >= 20
