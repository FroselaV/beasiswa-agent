"""Test pengecekan beasiswa terbaru: validasi, staging, persetujuan, TTL."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from agents.scholarship_agent import sync as sync_mod
from agents.scholarship_agent.extract import validasi_kandidat
from backend.db import repositories as repo
from shared.schemas import Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def bersihkan_staging(siapkan_database):
    """Setiap test mulai dari staging kosong agar tidak saling memengaruhi."""
    from backend.db.database import connection

    with connection() as conn:
        conn.execute("DELETE FROM scholarship_candidates")
        conn.execute("DELETE FROM sync_runs")
        conn.execute("DELETE FROM scholarships WHERE id LIKE 'cand-%'")
        conn.execute("DELETE FROM meta WHERE key = 'last_scholarship_sync'")
    yield


KANDIDAT_VALID = {
    "name": "Beasiswa Uji Coba 2027",
    "provider": "Yayasan Uji",
    "country": "Indonesia",
    "degree_levels": ["S1"],
    "fields": ["semua"],
    "min_gpa": 3.2,
    "funding": "Biaya kuliah penuh",
    "deadline": (date.today() + timedelta(days=120)).isoformat(),
    "requirements": ["IPK minimal 3.20"],
    "benefits": ["Bantuan biaya kuliah"],
    "confidence": 0.8,
}


class FakeLLM:
    """LLM palsu: mengembalikan daftar kandidat yang sudah ditentukan."""

    is_configured = True

    def __init__(self, items: list[dict] | None = None) -> None:
        self.items = items if items is not None else [KANDIDAT_VALID]
        self.calls = 0

    async def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls += 1
        return SimpleNamespace(content=json.dumps(self.items))


class FakeLLMTidakSiap:
    is_configured = False

    async def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        raise AssertionError("tidak boleh dipanggil")


async def _fetcher(url: str, **kwargs) -> str:  # noqa: ANN003
    return (
        "Beasiswa Uji Coba 2027 dibuka untuk mahasiswa S1. "
        "Penyedia: Yayasan Uji. IPK minimal 3.20. Deadline 120 hari lagi."
    )


def _profil() -> StudentProfile:
    return repo.upsert_student(
        StudentProfile(
            name="Uji",
            major="Sistem Informasi",
            degree="S1",
            gpa=3.6,
            destination_countries=["Indonesia"],
            skills=[Skill(name="SQL", level=4)],
        )
    )


# ── validasi kandidat ───────────────────────────────────────────────
def test_validasi_kandidat_sah() -> None:
    hasil = validasi_kandidat(KANDIDAT_VALID, sumber_url="https://contoh.test")
    assert hasil is not None
    assert hasil["name"] == "Beasiswa Uji Coba 2027"
    assert hasil["degree_levels"] == ["S1"]
    assert 0 <= hasil["confidence"] <= 1


def test_validasi_menolak_deadline_lewat() -> None:
    item = {**KANDIDAT_VALID, "deadline": "2020-01-01"}
    assert validasi_kandidat(item) is None


def test_validasi_menolak_ipk_mustahil() -> None:
    assert validasi_kandidat({**KANDIDAT_VALID, "min_gpa": 5.0}) is None


def test_validasi_menolak_nama_terlalu_pendek() -> None:
    assert validasi_kandidat({**KANDIDAT_VALID, "name": "Bes"}) is None


def test_validasi_menolak_bukan_beasiswa() -> None:
    item = {**KANDIDAT_VALID, "name": "Berita Kampus", "provider": "Redaksi"}
    assert validasi_kandidat(item) is None


def test_validasi_menormalkan_jenjang_ngawur() -> None:
    hasil = validasi_kandidat({**KANDIDAT_VALID, "degree_levels": ["SMA", "s1"]})
    assert hasil is not None
    assert hasil["degree_levels"] == ["S1"]


# ── sinkronisasi ────────────────────────────────────────────────────
def test_sinkronisasi_menyimpan_kandidat_pending(siapkan_database) -> None:
    awal = repo.count_candidates("pending")
    llm = FakeLLM()

    hasil = _jalankan(
        sync_mod.sinkronkan(trigger="manual", llm=llm, fetcher=_fetcher, max_sources=1)
    )

    assert hasil["ok"] is True
    assert hasil["pages_fetched"] == 1
    assert hasil["candidates_new"] >= 1
    assert repo.count_candidates("pending") > awal
    assert llm.calls >= 1

    pending = repo.list_candidates("pending")
    nama = {item["name"] for item in pending}
    assert "Beasiswa Uji Coba 2027" in nama


def test_sinkronisasi_tidak_duplikat(siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    kedua = _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )

    assert kedua["candidates_new"] == 0, "kandidat yang sama tidak boleh masuk dua kali"


def test_sinkronisasi_menolak_tanpa_llm(siapkan_database) -> None:
    hasil = _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLMTidakSiap(), fetcher=_fetcher, max_sources=1
        )
    )

    assert hasil["ok"] is False
    assert "LLM" in hasil["error"]


def test_sinkronisasi_tetap_jalan_bila_satu_halaman_gagal(siapkan_database) -> None:
    async def fetcher_gagal(url: str, **kwargs) -> str:  # noqa: ANN003
        raise RuntimeError("koneksi putus")

    hasil = _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=fetcher_gagal, max_sources=2
        )
    )

    assert hasil["ok"] is False
    assert hasil["pages_fetched"] == 0
    assert hasil["errors"]


def test_sinkronisasi_mencatat_run(siapkan_database) -> None:
    hasil = _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    runs = repo.list_sync_runs(5)

    assert runs
    assert runs[0]["id"] == hasil["run_id"]
    assert runs[0]["status"] == "ok"


# ── TTL / on-demand ────────────────────────────────────────────────
def test_setelah_sinkron_katalog_dianggap_segar(siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )

    assert sync_mod.umur_jam() is not None
    assert sync_mod.perlu_sinkron() is False
    # Karena masih segar, on-demand tidak memanggil sinkronisasi lagi.
    assert _jalankan(sync_mod.pastikan_segar(llm=FakeLLM())) is None


def test_ttl_bisa_dipaksa_nol(siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    assert sync_mod.perlu_sinkron(ttl_jam=0) is True


# ── persetujuan ────────────────────────────────────────────────────
def test_setujui_kandidat_masuk_katalog(siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    kandidat = next(
        item for item in repo.list_candidates("pending") if item["name"] == "Beasiswa Uji Coba 2027"
    )
    sebelum = repo.count_scholarships()

    hasil = repo.approve_candidate(kandidat["id"])

    assert hasil is not None
    assert repo.count_scholarships() == sebelum + 1
    assert repo.get_scholarship(kandidat["id"]) is not None
    assert repo.get_candidate(kandidat["id"])["status"] == "approved"


def test_tolak_kandidat(siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    kandidat = repo.list_candidates("pending")[0]

    assert repo.reject_candidate(kandidat["id"]) is True
    assert repo.get_candidate(kandidat["id"])["status"] == "rejected"
    # Menolak dua kali tidak berpengaruh.
    assert repo.reject_candidate(kandidat["id"]) is False


# ── pengaruh ke rekomendasi ────────────────────────────────────────
def test_rekomendasi_menyebut_hasil_pengecekan(siapkan_database, monkeypatch) -> None:
    from agents.scholarship_agent import tools as scholarship_tools

    _profil()
    palsu = {
        "ok": True,
        "pages_fetched": 3,
        "candidates_new": 2,
        "pending_total": 2,
    }

    async def fake_pastikan(**kwargs):  # noqa: ANN003
        return palsu

    monkeypatch.setattr(sync_mod, "pastikan_segar", fake_pastikan)

    fakta = _jalankan(scholarship_tools.recommend_scholarships(limit=3))
    teks = scholarship_tools.render(fakta)

    assert "MENUNGGU PERSETUJUAN" in teks
    assert "3 halaman" in teks


# ── endpoint ───────────────────────────────────────────────────────
def test_endpoint_status_sinkron(client) -> None:
    data = client.get("/api/scholarships/sync-status").json()

    assert "ttl_hours" in data
    # Satu sumber dinonaktifkan karena domainnya tidak dapat dihubungi.
    assert data["sources"] >= 7
    assert isinstance(data["runs"], list)


def test_endpoint_kandidat(client, siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    data = client.get("/api/scholarships/candidates").json()

    assert isinstance(data, list)
    assert any(item["status"] == "pending" for item in data)


def test_endpoint_setujui_kandidat(client, siapkan_database) -> None:
    _jalankan(
        sync_mod.sinkronkan(
            trigger="manual", llm=FakeLLM(), fetcher=_fetcher, max_sources=1
        )
    )
    kandidat = repo.list_candidates("pending")[0]

    data = client.post(f"/api/scholarships/candidates/{kandidat['id']}/approve").json()
    assert data["approved"] is True
    assert data["scholarship"]["name"]


def test_endpoint_kandidat_tidak_ada(client) -> None:
    response = client.post("/api/scholarships/candidates/tidak-ada/approve")
    assert response.status_code == 404
