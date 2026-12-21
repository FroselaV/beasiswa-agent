"""Test: rekomendasi mengikuti profil & prodi disaring sesuai jurusan."""

from __future__ import annotations

import asyncio

from agents.campus_agent import tools as campus_tools
from agents.scholarship_agent import tools as scholarship_tools
from backend.db import repositories as repo
from shared.schemas import Experience, Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


def _buat(**overrides) -> StudentProfile:
    data = {
        "name": "Andi Pratama",
        "university": "Universitas Gadjah Mada",
        "major": "Ilmu Hukum",
        "degree": "S1",
        "semester": 6,
        "gpa": 3.72,
        "destination_countries": ["Amerika Serikat"],
        "field_interest": ["Hukum Internasional"],
        "english_score": 610,
        "experiences": [Experience(kind="organisasi", title="BEM", level="lokal")],
        "skills": [Skill(name="legal research", level=4)],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


# ── Agent kampus: prodi mengikuti jurusan profil ────────────────────
def test_prodi_sesuai_jurusan_profil() -> None:
    _buat()
    hasil = _jalankan(campus_tools.programs_for_profile(limit=10))

    assert hasil["action"] == "programs_for_me"
    assert hasil["jurusan"] == "Ilmu Hukum"
    assert hasil["total_cocok"] >= 4, hasil
    kampus = {item["university"] for item in hasil["items"]}
    assert len(kampus) >= 3, kampus
    assert all(item["name"] == "Ilmu Hukum" for item in hasil["items"])


def test_prodi_menyertakan_kurikulum_dan_karier() -> None:
    _buat()
    hasil = _jalankan(campus_tools.programs_for_profile(limit=1))
    item = hasil["items"][0]

    assert item["jumlah_mata_kuliah"] >= 5
    assert item["contoh_mata_kuliah"]
    assert item["careers"]


def test_program_detail_tanpa_nama_memakai_profil() -> None:
    _buat()
    hasil = _jalankan(campus_tools.program_detail())

    assert hasil["action"] == "program"
    assert hasil["name"] == "Ilmu Hukum"
    assert hasil["kurikulum"]


def test_prospek_karier_tanpa_nama_memakai_profil() -> None:
    _buat()
    hasil = _jalankan(campus_tools.career_prospects())

    assert hasil["action"] == "careers"
    assert hasil["careers"]


def test_jurusan_belum_diisi_memberi_pesan() -> None:
    _buat(major="", field_interest=[])
    hasil = _jalankan(campus_tools.programs_for_profile())

    assert hasil["action"] == "no_profile"
    assert "tab Profil" in hasil["error"]


def test_jurusan_tidak_ada_di_katalog() -> None:
    _buat(major="Astronautika")
    hasil = _jalankan(campus_tools.programs_for_profile())

    assert hasil["action"] == "not_found"
    assert hasil["tersedia"]


def test_detect_intent_prodi_saya() -> None:
    for kalimat in ("prodi saya apa saja?", "kampus mana yang cocok untuk jurusan saya"):
        call = campus_tools.detect_intent(kalimat)
        assert call is not None
        assert call.name == "programs_for_profile"


# ── Agent beasiswa: rekomendasi mengikuti profil ────────────────────
def test_rekomendasi_semua_tanpa_batas() -> None:
    profil = _buat()
    hasil = _jalankan(
        scholarship_tools.recommend_scholarships(limit=None, student_id=profil.id)
    )

    assert hasil["count"] > 10, f"hanya {hasil['count']} beasiswa"
    assert hasil["total_katalog"] >= 30


def test_skor_berubah_saat_profil_diubah() -> None:
    """Inti permintaan: ubah profil -> skor beasiswa ikut berubah."""
    profil = _buat(gpa=2.6, english_score=None, destination_countries=["Jepang"])
    awal = _jalankan(
        scholarship_tools.recommend_scholarships(limit=5, student_id=profil.id)
    )
    skor_awal = {item["id"]: item["score"] for item in awal["matches"]}

    _buat(
        id=profil.id,
        gpa=3.9,
        english_score=620,
        destination_countries=["Amerika Serikat"],
        skills=[Skill(name="legal drafting", level=5)],
    )
    baru = _jalankan(
        scholarship_tools.recommend_scholarships(limit=20, student_id=profil.id)
    )
    skor_baru = {item["id"]: item["score"] for item in baru["matches"]}

    assert skor_awal != skor_baru
    # Beasiswa yang cocok dengan profil baru harus naik skornya.
    naik = [
        kunci
        for kunci in skor_awal.keys() & skor_baru.keys()
        if skor_baru[kunci] > skor_awal[kunci]
    ]
    assert naik, "tidak ada skor yang naik setelah profil diperbaiki"


def test_profil_negara_berubah_mengubah_urutan() -> None:
    profil = _buat(destination_countries=["Jepang"])
    jepang = _jalankan(
        scholarship_tools.recommend_scholarships(limit=3, student_id=profil.id)
    )
    teratas_awal = jepang["matches"][0]["country"]

    _buat(id=profil.id, destination_countries=["Amerika Serikat"])
    amerika = _jalankan(
        scholarship_tools.recommend_scholarships(limit=3, student_id=profil.id)
    )
    teratas_baru = amerika["matches"][0]["country"]

    assert teratas_awal != teratas_baru or teratas_baru == "Amerika Serikat"


def test_limit_nol_berarti_semua() -> None:
    profil = _buat()
    hasil = _jalankan(
        scholarship_tools.recommend_scholarships(limit=0, student_id=profil.id)
    )
    assert hasil["count"] > 10


# ── Endpoint ────────────────────────────────────────────────────────
def test_endpoint_prodi_rekomendasi(client) -> None:
    _buat()
    data = client.get("/api/programs/rekomendasi").json()

    assert data["action"] == "programs_for_me"
    assert data["items"]
    assert data["jurusan"] == "Ilmu Hukum"


def test_endpoint_rekomendasi_semua(client) -> None:
    _buat()
    data = client.post("/api/scholarships/recommend", json={"limit": None}).json()

    assert data["count"] > 10
    assert data["matches"][0]["score"] >= data["matches"][-1]["score"]


def test_pertanyaan_prodi_tidak_memicu_agent_beasiswa(profil) -> None:
    """"prodi saya apa saja yang cocok?" -> cukup agent kampus."""
    from backend.orchestration.graph import OrchestrationGraph

    hasil = OrchestrationGraph()._router_node({"query": "prodi saya apa saja yang cocok?"})
    assert hasil["plan"] == ["campus_agent"], hasil["plan"]


def test_pertanyaan_beasiswa_tetap_ke_agent_beasiswa(profil) -> None:
    from backend.orchestration.graph import OrchestrationGraph

    hasil = OrchestrationGraph()._router_node(
        {"query": "beasiswa apa yang cocok untuk jurusan saya?"}
    )
    assert "scholarship_agent" in hasil["plan"], hasil["plan"]
