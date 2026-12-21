"""Test endpoint HTTP: health, profil, beasiswa, kampus."""

from __future__ import annotations


def test_health(client, profil) -> None:
    data = client.get("/api/health").json()

    assert data["status"] == "ok"
    assert data["llm_provider"] == "mock"
    assert data["counts"]["scholarships"] > 0
    assert data["counts"]["universities"] > 0
    assert set(data["agents"]) == {
        "profile_agent",
        "scholarship_agent",
        "campus_agent",
        "exam_agent",
        "productivity_agent",
    }


def test_root(client) -> None:
    data = client.get("/").json()
    assert data["framework"] == "langgraph"


def test_agents_endpoint(client) -> None:
    data = client.get("/api/agents").json()

    assert len(data) == 5
    nama = {item["name"] for item in data}
    assert nama == {
        "profile_agent",
        "scholarship_agent",
        "campus_agent",
        "exam_agent",
        "productivity_agent",
    }
    assert all(item["tools"] for item in data)


# ── profil ──────────────────────────────────────────────────────────
def test_simpan_profil_baru(client) -> None:
    payload = {
        "name": "Mahasiswa Baru",
        "major": "Manajemen",
        "degree": "S1",
        "gpa": 3.4,
        "destination_country": "Australia",
    }
    data = client.post("/api/students", json=payload).json()

    assert data["student"]["id"]
    assert data["student"]["name"] == "Mahasiswa Baru"


def test_profil_aktif(client, profil) -> None:
    data = client.get("/api/students/current").json()
    assert data["student"]["id"]
    assert isinstance(data["student"]["name"], str)
    assert "destination_countries" in data["student"]


def test_analisis_profil_endpoint(client, profil) -> None:
    data = client.post("/api/students/analyze").json()

    assert data["action"] == "analyzed"
    assert data["readiness_score"] >= 0
    assert data["development"]


def test_riwayat_analisis(client, profil) -> None:
    client.post("/api/students/analyze")
    data = client.get("/api/students/analyses").json()

    assert isinstance(data, list)
    assert data


def test_hapus_profil_tidak_ada(client) -> None:
    response = client.delete("/api/students/tidak-ada")
    assert response.status_code == 404


# ── beasiswa ────────────────────────────────────────────────────────
def test_katalog_beasiswa(client, profil) -> None:
    data = client.get("/api/scholarships").json()
    assert len(data) > 10
    assert all("name" in item for item in data)


def test_katalog_filter_jenjang(client, profil) -> None:
    data = client.get("/api/scholarships?degree=S2").json()
    assert all("S2" in item["degree_levels"] for item in data)


def test_ringkasan_katalog(client, profil) -> None:
    data = client.get("/api/scholarships/summary").json()
    assert data["total"] > 0
    assert data["per_negara"]


def test_deadline_endpoint(client, profil) -> None:
    data = client.get("/api/scholarships/deadlines?limit=3").json()
    assert data["count"] == 3


def test_rekomendasi_endpoint(client, profil) -> None:
    data = client.post("/api/scholarships/recommend", json={"limit": 3}).json()

    assert data["action"] == "recommended"
    assert data["count"] == 3
    assert data["matches"][0]["score"] >= data["matches"][-1]["score"]


def test_detail_beasiswa_endpoint(client, profil) -> None:
    data = client.get("/api/scholarships/lpdp-luar-negeri").json()

    assert data["id"] == "lpdp-luar-negeri"
    assert data["requirements"]


def test_detail_beasiswa_tidak_ada(client) -> None:
    assert client.get("/api/scholarships/entah").status_code == 404


# ── kampus ──────────────────────────────────────────────────────────
def test_daftar_universitas(client) -> None:
    data = client.get("/api/universities").json()

    assert len(data) >= 8
    assert any(item["id"] == "uib" for item in data)
    assert all("programs" in item for item in data)


def test_detail_universitas(client) -> None:
    data = client.get("/api/universities/uib").json()

    assert data["name"] == "Universitas Internasional Batam"
    assert data["programs"]


def test_universitas_tidak_ada(client) -> None:
    assert client.get("/api/universities/tidak-ada").status_code == 404


def test_daftar_prodi(client) -> None:
    data = client.get("/api/programs").json()
    assert len(data) >= 16
    assert all("jumlah_mata_kuliah" in item for item in data)


def test_detail_prodi(client) -> None:
    data = client.get("/api/programs/uib-sistem-informasi").json()

    assert data["name"] == "Sistem Informasi"
    assert data["courses"]
    assert data["careers"]


def test_prodi_tidak_ada(client) -> None:
    assert client.get("/api/programs/tidak-ada").status_code == 404


def test_prodi_filter_universitas(client) -> None:
    data = client.get("/api/programs?university_id=uib").json()
    assert len(data) >= 2
    assert all(item["university_id"] == "uib" for item in data)
