"""Test Agent 3: kampus & program studi."""

from __future__ import annotations

import asyncio

from agents.campus_agent import tools as campus_tools


def _jalankan(coro):
    return asyncio.run(coro)


def test_daftar_kampus(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.list_universities())
    assert hasil["action"] == "universities"
    assert hasil["count"] >= 8
    assert any(item["name"].startswith("Universitas Internasional") for item in hasil["items"])


def test_daftar_kampus_menyertakan_prodi(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.list_universities())
    uib = next(item for item in hasil["items"] if item["id"] == "uib")
    assert any("Sistem Informasi" in prodi for prodi in uib["programs"])


def test_filter_negara(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.list_universities(country="Singapura"))
    assert hasil["count"] >= 1
    assert all("Singapura" in item["country"] for item in hasil["items"])


def test_detail_universitas(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.university_detail("UIB"))
    assert hasil["action"] == "university"
    assert hasil["name"] == "Universitas Internasional Batam"
    assert hasil["admission_requirements"]
    assert hasil["programs"]


def test_detail_kampus_tidak_ditemukan(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.university_detail("Universitas Tidak Ada"))
    assert hasil["action"] == "not_found"


def test_kurikulum_prodi(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.program_detail("Sistem Informasi di UIB"))
    assert hasil["action"] == "program"
    assert hasil["name"] == "Sistem Informasi"
    assert hasil["university"] == "Universitas Internasional Batam"
    assert hasil["total_mata_kuliah"] >= 6
    assert "1" in hasil["kurikulum"]
    assert hasil["kompetensi_lulusan"]


def test_kurikulum_berisi_semester_berurutan(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.program_detail("Sistem Informasi"))
    semester = sorted(int(kunci) for kunci in hasil["kurikulum"])
    assert semester == sorted(semester)


def test_prospek_karier(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.career_prospects("Sistem Informasi"))
    assert hasil["action"] == "careers"
    assert hasil["careers"]
    assert all("position" in item for item in hasil["careers"])


def test_prodi_tidak_ditemukan(siapkan_database) -> None:
    hasil = _jalankan(campus_tools.program_detail("Prodi Tidak Ada"))
    assert hasil["action"] == "not_found"


def test_render_kurikulum(siapkan_database) -> None:
    fakta = _jalankan(campus_tools.program_detail("Sistem Informasi"))
    teks = campus_tools.render(fakta)
    assert "Kurikulum" in teks
    assert "Prospek karier" in teks


def test_detect_intent_kampus() -> None:
    assert campus_tools.detect_intent("kurikulum prodi sistem informasi").name == "program_detail"
    assert campus_tools.detect_intent("prospek karier lulusan informatika").name == "career_prospects"
    assert campus_tools.detect_intent("daftar kampus").name == "list_universities"
    assert campus_tools.detect_intent("syarat masuk ITB").name == "university_detail"
