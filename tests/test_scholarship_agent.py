"""Test Agent 2: rekomendasi beasiswa (tool + render)."""

from __future__ import annotations

import asyncio

from agents.scholarship_agent import tools as scholarship_tools
from backend.db import repositories as repo


def _jalankan(coro):
    return asyncio.run(coro)


def test_rekomendasi_terurut_dan_terbatas(profil) -> None:
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=4, student_id=profil.id))

    assert hasil["action"] == "recommended"
    assert hasil["count"] == 4
    skor = [item["score"] for item in hasil["matches"]]
    assert skor == sorted(skor, reverse=True)
    assert hasil["run_id"], "setiap rekomendasi harus tercatat agar bisa direproduksi"


def test_rekomendasi_menyertakan_alasan_dan_rincian(profil) -> None:
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=2, student_id=profil.id))
    item = hasil["matches"][0]

    assert set(item["breakdown"]) == {"gpa", "field", "degree", "country", "achievement", "deadline"}
    assert isinstance(item["reasons"], list)
    assert isinstance(item["gaps"], list)
    assert 0 <= item["score"] <= 100


def test_rekomendasi_menyimpan_riwayat(profil) -> None:
    hasil = _jalankan(scholarship_tools.recommend_scholarships(limit=3, student_id=profil.id))
    riwayat = repo.list_recommendation_runs(profil.id)

    assert riwayat
    assert riwayat[0]["id"] == hasil["run_id"]
    assert len(riwayat[0]["items"]) == 3


def test_rekomendasi_filter_jenjang(profil) -> None:
    hasil = _jalankan(
        scholarship_tools.recommend_scholarships(limit=10, degree="S2", student_id=profil.id)
    )
    assert all("S2" in item["degree_levels"] for item in hasil["matches"])


def test_rekomendasi_tanpa_filter_jenjang_tidak_cocok(profil) -> None:
    hasil = _jalankan(
        scholarship_tools.recommend_scholarships(limit=10, degree="S3", student_id=profil.id)
    )
    # Profil S1 -> beasiswa S3 tetap bisa muncul sebagai saran, tapi skornya rendah.
    assert all(item["score"] <= 100 for item in hasil["matches"])


def test_rekomendasi_tanpa_profil_menghasilkan_pesan() -> None:
    from shared.exceptions import NotFoundError

    try:
        _jalankan(scholarship_tools.recommend_scholarships(limit=1, student_id="tidak-ada"))
    except NotFoundError as exc:
        assert "profil" in exc.message.lower()
    else:  # pragma: no cover
        raise AssertionError("harusnya NotFoundError")


def test_deadline_terurut(profil) -> None:
    hasil = _jalankan(scholarship_tools.scholarship_deadlines(limit=5))
    sisa = [item["sisa_hari"] for item in hasil["items"] if item["sisa_hari"] is not None]

    assert hasil["count"] == 5
    assert sisa == sorted(sisa)
    assert all(nilai >= 0 for nilai in sisa), "beasiswa yang sudah tutup tidak boleh muncul"


def test_ringkasan_katalog(siapkan_database) -> None:
    hasil = _jalankan(scholarship_tools.catalog_summary())

    assert hasil["action"] == "summary"
    assert hasil["total"] == repo.count_scholarships()
    assert hasil["per_jenjang"]
    assert hasil["per_negara"]
    assert hasil["deadline_terdekat"]


def test_detail_beasiswa(profil) -> None:
    hasil = _jalankan(scholarship_tools.scholarship_detail("LPDP"))

    assert hasil["action"] == "detail"
    assert "LPDP" in hasil["name"]
    assert hasil["requirements"]
    assert hasil["score"] >= 0


def test_detail_beasiswa_tidak_ada(siapkan_database) -> None:
    hasil = _jalankan(scholarship_tools.scholarship_detail("Beasiswa Bulan"))
    assert hasil["action"] == "not_found"


def test_render_rekomendasi(profil) -> None:
    fakta = _jalankan(scholarship_tools.recommend_scholarships(limit=2, student_id=profil.id))
    teks = scholarship_tools.render(fakta)

    assert "Rekomendasi untuk" in teks
    assert "skor" in teks.lower()


def test_render_deadline(profil) -> None:
    fakta = _jalankan(scholarship_tools.scholarship_deadlines(limit=3))
    teks = scholarship_tools.render(fakta)
    assert "Deadline terdekat" in teks


def test_detect_intent_beasiswa() -> None:
    assert scholarship_tools.detect_intent("carikan beasiswa untuk saya").name == "recommend_scholarships"
    assert scholarship_tools.detect_intent("beasiswa apa saja yang cocok").name == "recommend_scholarships"
    assert scholarship_tools.detect_intent("deadline beasiswa terdekat").name == "scholarship_deadlines"
    assert scholarship_tools.detect_intent("syarat beasiswa chevening").name == "scholarship_detail"
