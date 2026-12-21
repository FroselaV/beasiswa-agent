"""Test: pertanyaan karier memakai profil + tautan pendaftaran di jawaban."""

from __future__ import annotations

import asyncio

import pytest

from agents.campus_agent import tools as campus_tools
from agents.scholarship_agent import tools as scholarship_tools
from backend.db import repositories as repo
from shared.schemas import Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _profil(major: str = "Ilmu Hukum", **overrides) -> StudentProfile:
    data = {
        "name": "Mahasiswa Uji",
        "major": major,
        "degree": "S1",
        "gpa": 3.6,
        "destination_countries": ["Inggris"],
        "field_interest": ["Hukum Internasional"],
        "english_score": 600,
        "skills": [Skill(name="legal research", level=4)],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


# ── 1. pertanyaan karier tidak boleh gagal ─────────────────────────
@pytest.mark.parametrize(
    "kalimat",
    [
        "prospek karier apa yang cocok dengan jurusan ku",
        "prospek karir jurusan saya apa",
        "kerja apa yang cocok untuk saya",
        "bidang kerja lulusan jurusan saya",
    ],
)
def test_pertanyaan_karier_memakai_profil(kalimat: str) -> None:
    _profil()

    call = campus_tools.detect_intent(kalimat)
    assert call is not None
    assert call.name == "career_prospects"
    # Tidak boleh mengirim seluruh kalimat sebagai nama prodi.
    assert call.arguments.get("name") in (None, ""), call.arguments


def test_karier_dari_profil_menghasilkan_data() -> None:
    _profil("Ilmu Hukum")
    hasil = _jalankan(campus_tools.career_prospects())

    assert hasil["action"] == "careers"
    assert hasil["name"] == "Ilmu Hukum"
    assert hasil["careers"]


def test_karier_yang_menyebut_prodi_tetap_spesifik() -> None:
    _profil()
    call = campus_tools.detect_intent("prospek karier Sistem Informasi")

    assert call is not None
    assert call.name == "career_prospects"
    assert call.arguments.get("name") == "prospek karier Sistem Informasi"

    hasil = _jalankan(campus_tools.career_prospects("Sistem Informasi"))
    assert hasil["action"] == "careers"
    assert hasil["name"] == "Sistem Informasi"


def test_kurikulum_tanpa_nama_prodi_memakai_profil() -> None:
    _profil("Ilmu Hukum")
    call = campus_tools.detect_intent("kurikulumnya seperti apa?")

    assert call is not None
    assert call.name == "program_detail"
    assert call.arguments == {}

    hasil = _jalankan(campus_tools.program_detail())
    assert hasil["action"] == "program"
    assert hasil["name"] == "Ilmu Hukum"


# ── 2. tautan pendaftaran ──────────────────────────────────────────
def test_katalog_punya_apply_url_terverifikasi(siapkan_database) -> None:
    katalog = repo.list_scholarships()
    dengan_url = [item for item in katalog if item.apply_url]

    assert len(dengan_url) >= 4, f"hanya {len(dengan_url)} yang punya apply_url"
    assert all(item.apply_url.startswith("http") for item in dengan_url)


def test_rekomendasi_menyertakan_tautan(siapkan_database) -> None:
    profil = _profil(destination_countries=["Inggris"])
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=8, student_id=profil.id))

    item = hasil["matches"][0]
    assert "apply_url" in item
    assert "cari_pendaftaran_url" in item


@pytest.mark.parametrize("batas", [None, 10])
def test_tautan_cari_pendaftaran_memakai_domain_resmi(siapkan_database, batas) -> None:
    profil = _profil(destination_countries=["Inggris"])
    hasil = _jalankan(
        scholarship_tools.recommend_scholarships(limit=batas, student_id=profil.id)
    )

    tanpa_apply = [item for item in hasil["matches"] if not item["apply_url"]]
    assert tanpa_apply, "perlu contoh beasiswa tanpa apply_url"

    contoh = tanpa_apply[0]
    assert contoh["cari_pendaftaran_url"]
    assert "google.com/search" in contoh["cari_pendaftaran_url"]
    assert "site%3A" in contoh["cari_pendaftaran_url"]


def test_render_rekomendasi_memuat_tautan(siapkan_database) -> None:
    profil = _profil(destination_countries=["Inggris"])
    fakta = _jalankan(scholarship_tools.recommend_scholarships(limit=3, student_id=profil.id))
    teks = scholarship_tools.render(fakta)

    assert "Pendaftaran:" in teks or "Cari pendaftaran:" in teks


def test_render_detail_memuat_pendaftaran(siapkan_database) -> None:
    _profil()
    fakta = _jalankan(scholarship_tools.scholarship_detail("Erasmus"))
    teks = scholarship_tools.render(fakta)

    assert "Pendaftaran:" in teks
    assert "http" in teks
