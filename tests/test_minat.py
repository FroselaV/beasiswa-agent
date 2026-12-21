"""Test: rencana & penilaian profil mengikuti MINAT, bukan hanya jurusan.

Kasus dari dosen: profil yang sama, minat diganti dari "data intelligence" ke
"video making", tetapi rekomendasi yang keluar tetap sama.
"""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import tools as pt
from backend.db import repositories as repo
from shared.schemas import Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _profil(minat: list[str], skills: list[str] | None = None, major: str = "Ilmu Hukum"):
    return repo.upsert_student(
        StudentProfile(
            name="Uji",
            major=major,
            degree="S1",
            semester=6,
            gpa=3.7,
            destination_countries=["Indonesia"],
            english_score=580,
            field_interest=minat,
            skills=[Skill(name=nama, level=4) for nama in (skills or ["legal research"])],
        )
    )


def _rencana(minat: list[str], skills: list[str] | None = None) -> list[str]:
    profil = _profil(minat, skills)
    hasil = _jalankan(pt.analyze_profile(student_id=profil.id))
    return [item["activity"] for item in hasil["development"]]


# ── 1. ganti minat harus mengubah rencana ─────────────────────────
def test_minat_berbeda_menghasilkan_rencana_berbeda(siapkan_database) -> None:
    data = _rencana(["data intelligence"])
    video = _rencana(["video making"])

    assert data != video, "minat berbeda harus menghasilkan rencana berbeda"
    assert data[:2] != video[:2], "dua saran pertama harus berasal dari minat"


def test_minat_video_memberi_saran_video(siapkan_database) -> None:
    rencana = " ".join(_rencana(["video making"])).lower()

    assert "video" in rencana
    assert "editing" in rencana or "premiere" in rencana or "davinci" in rencana


def test_minat_data_memberi_saran_data(siapkan_database) -> None:
    rencana = " ".join(_rencana(["data intelligence"])).lower()

    assert "data" in rencana
    assert "sql" in rencana or "python" in rencana


def test_minat_tidak_dikenal_tetap_dapat_saran(siapkan_database) -> None:
    rencana = _rencana(["astronomi amatir"])

    assert rencana
    assert any("astronomi amatir" in item.lower() for item in rencana)


def test_dua_minat_sekaligus(siapkan_database) -> None:
    rencana = " ".join(_rencana(["video making", "data intelligence"])).lower()

    assert "video" in rencana
    assert "data" in rencana


# ── 2. penilaian (kekuatan & celah) juga memakai minat ────────────
def test_minat_tanpa_skill_pendukung_jadi_celah(siapkan_database) -> None:
    profil = _profil(["video making"], skills=["legal research"])
    hasil = _jalankan(pt.analyze_profile(student_id=profil.id))

    assert any("minat video making" in item.lower() for item in hasil["skill_gaps"])


def test_skill_pendukung_minat_jadi_kekuatan(siapkan_database) -> None:
    profil = _profil(["video making"], skills=["video editing"])
    hasil = _jalankan(pt.analyze_profile(student_id=profil.id))

    assert any(
        "mendukung minat video making" in item.lower() for item in hasil["strengths"]
    )


# ── 3. minat tampil di jawaban ────────────────────────────────────
def test_render_menampilkan_minat(siapkan_database) -> None:
    profil = _profil(["video making"])
    fakta = _jalankan(pt.analyze_profile(student_id=profil.id))
    teks = pt.render(fakta)

    assert "**Minat:**" in teks
    assert "video making" in teks
