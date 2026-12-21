"""Konfigurasi pytest: database sementara dan fixture bersama."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# Harus diset SEBELUM modul aplikasi diimpor, karena settings dibaca saat itu.
_TMP_DB = Path(tempfile.mkdtemp(prefix="beasiswa-test-")) / "test.db"
os.environ["DATABASE_PATH"] = str(_TMP_DB)
os.environ["LLM_PROVIDER"] = "mock"
os.environ["LLM_API_KEY"] = ""
# Test tidak boleh memanggil Tavily sungguhan (biaya & lambat) walau .env berisi kunci.
os.environ["TAVILY_API_KEY"] = ""
os.environ["APP_ENV"] = "test"


@pytest.fixture(scope="session", autouse=True)
def siapkan_database():
    from backend.db import init_db

    init_db()
    yield


@pytest.fixture(scope="session")
def client(siapkan_database):
    from fastapi.testclient import TestClient

    from backend.main import create_app

    return TestClient(create_app())


@pytest.fixture()
def profil(siapkan_database):
    """Profil contoh yang dipakai banyak test."""
    from backend.db import repositories as repo
    from shared.schemas import Experience, Skill, StudentProfile

    return repo.upsert_student(
        StudentProfile(
            name="Mahasiswa Uji",
            university="Universitas Internasional Batam",
            major="Sistem Informasi",
            degree="S1",
            semester=5,
            gpa=3.6,
            destination_country="Inggris",
            field_interest=["Sistem Informasi", "Data"],
            english_score=550,
            experiences=[
                Experience(kind="organisasi", title="Himpunan Mahasiswa", role="Sekretaris", year=2025),
                Experience(kind="prestasi", title="Juara 2 Hackathon", level="nasional", year=2025),
            ],
            skills=[
                Skill(name="Python", level=4),
                Skill(name="SQL", level=4),
                Skill(name="Public speaking", level=3),
            ],
        )
    )
