"""Test: profil fleksibel (siswa SMA/mahasiswa) + jenjang tujuan + kandidat kampus."""

from __future__ import annotations

import asyncio

import pytest

from agents.campus_agent import tools as campus_tools
from agents.campus_agent import web as campus_web
from agents.profile_agent import tools as profile_tools
from agents.scholarship_agent import tools as scholarship_tools
from backend.db import repositories as repo
from shared.schemas import Experience, StudentProfile


@pytest.fixture(autouse=True)
def bersihkan_kandidat_kampus(siapkan_database):
    """Tabel kandidat kampus bersih di setiap test agar tidak saling ganggu."""
    from backend.db.database import connection

    with connection() as conn:
        conn.execute("DELETE FROM campus_candidates")
    yield


def _jalankan(coro):
    return asyncio.run(coro)


# ── 1. model profil ────────────────────────────────────────────────
def test_siswa_sma_otomatis_jenjang_s1() -> None:
    profil = StudentProfile(
        name="Siswa",
        student_status="sma",
        major="IPA",
        grade_average=85,
    )

    assert profil.student_status == "siswa_sma"
    assert profil.jenjang_target == "S1"
    assert profil.gpa_efektif == pytest.approx(3.4, abs=0.01)


def test_target_degree_dipakai_bila_diisi() -> None:
    profil = StudentProfile(name="Mhs", degree="S1", target_degree="s2")

    assert profil.target_degree == "S2"
    assert profil.jenjang_target == "S2"


def test_target_degree_tidak_sah_diabaikan() -> None:
    profil = StudentProfile(name="Mhs", degree="S1", target_degree="S9")

    assert profil.target_degree == ""
    assert profil.jenjang_target == "S1"


def test_status_tidak_dikenal_jadi_mahasiswa() -> None:
    assert StudentProfile(name="X", student_status="entah").student_status == "mahasiswa"


# ── 2. beasiswa mengikuti jenjang tujuan ───────────────────────────
def test_beasiswa_s1_tidak_cocok_untuk_pencari_s2(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Pencari S2",
            major="Ilmu Hukum",
            degree="S1",
            target_degree="S2",
            gpa=3.7,
            destination_countries=["Inggris"],
        )
    )
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=10, student_id=profil.id))

    for item in hasil["matches"]:
        jenjang = item["degree_levels"]
        if jenjang:  # beasiswa berjenjang tertentu
            assert "S2" in jenjang or "S3" in jenjang, item["name"]


def test_beasiswa_siswa_sma_mendapat_beasiswa_s1(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Siswa SMA",
            student_status="siswa_sma",
            major="IPA",
            grade_average=88,
            destination_countries=["Indonesia"],
        )
    )
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=8, student_id=profil.id))

    assert hasil["matches"]
    assert any("S1" in (item["degree_levels"] or []) for item in hasil["matches"])


# ── 3. agen kampus menghormati jenjang ─────────────────────────────
def test_kampus_jenjang_s2_melaporkan_keterbatasan(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Pencari S2",
            major="Ilmu Hukum",
            degree="S1",
            target_degree="S2",
            gpa=3.7,
        )
    )
    hasil = _jalankan(campus_tools.programs_for_profile(student_id=profil.id))

    assert hasil["action"] == "jenjang_tidak_tersedia"
    assert hasil["jenjang_diminta"] == "S2"
    assert "S1" in hasil["jenjang_tersedia"]
    assert hasil["items"] == []


def test_kampus_siswa_sma_mendapat_prodi_s1(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Siswa",
            student_status="siswa_sma",
            major="Ilmu Hukum",
            grade_average=85,
        )
    )
    hasil = _jalankan(campus_tools.programs_for_profile(student_id=profil.id))

    assert hasil["action"] == "programs_for_me"
    assert hasil["jenjang"] == "S1"
    assert hasil["items"]


# ── 4. rencana pengembangan khusus SMA ─────────────────────────────
def test_rencana_siswa_sma_bukan_gaya_mahasiswa(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Siswa",
            student_status="siswa_sma",
            major="IPA",
            grade_average=78,
        )
    )
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))
    teks = " ".join(item["activity"].lower() for item in hasil["development"])

    assert hasil["development"]
    assert "tryout" in teks or "olimpiade" in teks
    assert "penelitian dosen" not in teks
    assert "magang" not in teks


def test_readiness_sma_memakai_rapor(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(
            name="Siswa",
            student_status="siswa_sma",
            major="IPA",
            grade_average=92,
            experiences=[Experience(kind="prestasi", title="Juara OSN", level="nasional")],
        )
    )
    hasil = _jalankan(profile_tools.analyze_profile(student_id=profil.id))

    assert 0 <= hasil["readiness_score"] <= 100
    assert any("rapor" in item.lower() for item in hasil["strengths"])


# ── 5. kandidat kampus (staging + persetujuan) ─────────────────────
KANDIDAT = {
    "name": "Universitas Uji Raya",
    "country": "Indonesia",
    "city": "Batam",
    "website": "https://ujiraya.ac.id",
    "source_url": "https://ujiraya.ac.id/prodi",
    "admission_requirements": ["Ijazah SMA", "Nilai rapor >= 80"],
    "programs": [
        {
            "name": "Ilmu Hukum",
            "degree": "S1",
            "faculty": "Hukum",
            "accreditation": "A",
            "description": "Prodi hukum",
            "competencies": ["Legal drafting"],
            "courses": [{"semester": 1, "name": "Pengantar Hukum", "credits": 3}],
            "careers": [
                {"position": "Legal Officer", "industry": "Korporasi", "salary_range": "6-10 juta"}
            ],
        }
    ],
    "confidence": 0.7,
}


def test_kandidat_kampus_disimpan_dan_ditolak_duplikat(siapkan_database) -> None:
    assert repo.insert_campus_candidate(KANDIDAT) is True
    assert repo.insert_campus_candidate(KANDIDAT) is False
    assert len(repo.list_campus_candidates()) == 1


def test_setujui_kandidat_masuk_katalog(siapkan_database) -> None:
    repo.insert_campus_candidate(KANDIDAT)
    kandidat = repo.list_campus_candidates()[0]

    universitas = repo.approve_campus_candidate(kandidat["id"])

    assert universitas is not None
    assert universitas.name == "Universitas Uji Raya"
    nama_kampus = [item.name for item in repo.list_universities()]
    assert "Universitas Uji Raya" in nama_kampus

    prodi = [p for p in repo.list_programs() if "uji-raya" in p.university_id]
    assert prodi
    assert prodi[0].courses and prodi[0].careers

    status = repo.list_campus_candidates(status=None)[0]["status"]
    assert status == "approved"
    # tidak bisa disetujui dua kali
    assert repo.approve_campus_candidate(kandidat["id"]) is None


def test_tolak_kandidat(siapkan_database) -> None:
    repo.insert_campus_candidate(KANDIDAT)
    kandidat = repo.list_campus_candidates()[0]

    assert repo.reject_campus_candidate(kandidat["id"]) is True
    assert repo.reject_campus_candidate(kandidat["id"]) is False
    assert repo.list_campus_candidates() == []


# ── 6. validasi hasil ekstraksi web ────────────────────────────────
def test_validasi_menolak_tanpa_prodi() -> None:
    data = {"university": {"name": "Kampus X"}, "programs": []}
    bersih, catatan = campus_web.validasi_kandidat(data)

    assert bersih is None
    assert catatan


def test_validasi_menolak_nama_kampus_terlalu_pendek() -> None:
    data = {"university": {"name": "X"}, "programs": [{"name": "Hukum"}]}
    bersih, _ = campus_web.validasi_kandidat(data)

    assert bersih is None


def test_validasi_merapikan_jenjang_dan_batas_jumlah() -> None:
    data = {
        "university": {"name": "Kampus Uji", "website": "bukan-url"},
        "programs": [
            {
                "name": "Hukum",
                "degree": "S9",  # tidak sah -> pakai jenjang yang diminta
                "courses": [
                    {"semester": 99, "name": f"Mata {i}", "credits": 99} for i in range(30)
                ],
                "careers": [{"position": ""}],
            }
        ],
    }
    bersih, catatan = campus_web.validasi_kandidat(data, jenjang="S2")

    assert bersih is not None
    prodi = bersih["programs"][0]
    assert prodi["degree"] == "S2"
    assert len(prodi["courses"]) <= 20
    assert prodi["courses"][0]["semester"] <= 14
    assert prodi["courses"][0]["credits"] <= 8
    assert prodi["careers"] == []
    assert bersih["university"]["website"] == ""
    assert catatan


def test_ambil_json_dari_pagar_markdown() -> None:
    teks = '```json\n{"university": {"name": "A"}}\n```'
    assert campus_web._ambil_json(teks) == {"university": {"name": "A"}}
    assert campus_web._ambil_json("bukan json") is None


def test_salah_ketik_jurusan_ditebak(siapkan_database) -> None:
    profil = repo.upsert_student(
        StudentProfile(name="Typo", major="akutansi", degree="S1", gpa=3.5)
    )
    hasil = _jalankan(campus_tools.programs_for_profile(student_id=profil.id))

    assert hasil["action"] == "programs_for_me"
    assert hasil["items"]
    assert hasil["catatan"], "harus ada catatan bahwa namanya ditebak"
    assert "akuntansi" in hasil["catatan"].lower()
