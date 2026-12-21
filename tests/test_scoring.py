"""Test mesin penilaian kecocokan beasiswa (content-based + weighted scoring)."""

from __future__ import annotations

import pytest

from agents.scholarship_agent.scoring import (
    country_component,
    deadline_component,
    degree_component,
    field_component,
    gpa_component,
    rank_scholarships,
    score_scholarship,
)
from shared.constants import MATCH_WEIGHTS
from shared.schemas import Scholarship, StudentProfile
from shared.utils import days_until


def _beasiswa(**overrides) -> Scholarship:
    data = {
        "id": "uji",
        "name": "Beasiswa Uji",
        "provider": "Penyedia",
        "country": "Inggris",
        "degree_levels": ["S1"],
        "fields": ["Sistem Informasi"],
        "min_gpa": 3.0,
        "funding": "Biaya kuliah",
        "deadline": None,
    }
    data.update(overrides)
    return Scholarship(**data)


def _profil(**overrides) -> StudentProfile:
    data = {
        "name": "Uji",
        "major": "Sistem Informasi",
        "degree": "S1",
        "gpa": 3.5,
        "destination_country": "Inggris",
        "field_interest": ["Sistem Informasi"],
    }
    data.update(overrides)
    return StudentProfile(**data)


# ── komponen ────────────────────────────────────────────────────────
def test_bobot_total_satu() -> None:
    assert pytest.approx(sum(MATCH_WEIGHTS.values()), abs=1e-9) == 1.0


def test_gpa_di_atas_syarat_lebih_tinggi() -> None:
    assert gpa_component(3.8, 3.0) > gpa_component(3.1, 3.0)


def test_gpa_di_bawah_syarat_terpenalti() -> None:
    assert gpa_component(2.8, 3.0) < gpa_component(3.0, 3.0)
    assert gpa_component(2.0, 3.0) < gpa_component(2.8, 3.0)


def test_field_semua_dapat_skor_netral() -> None:
    assert field_component(_profil(), _beasiswa(fields=["semua"])) == 70.0


def test_field_cocok_lebih_tinggi_dari_tidak_cocok() -> None:
    cocok = field_component(_profil(), _beasiswa(fields=["Sistem Informasi"]))
    tidak = field_component(_profil(major="Psikologi"), _beasiswa(fields=["Teknik Sipil"]))
    assert cocok > tidak


def test_field_awalan_informatika_vs_informasi_dianggap_cocok() -> None:
    """Content-based filtering memakai awalan kata, bukan pencocokan persis."""
    skor = field_component(_profil(major="Sistem Informasi"), _beasiswa(fields=["Teknik Informatika"]))
    assert skor > 25.0


def test_degree_harus_sesuai() -> None:
    assert degree_component(_profil(), _beasiswa(degree_levels=["S1"])) == 100.0
    assert degree_component(_profil(), _beasiswa(degree_levels=["S2"])) == 0.0


def test_country_cocok_dan_luar_negeri() -> None:
    profil = _profil(destination_country="Inggris")
    assert country_component(profil, _beasiswa(country="Inggris")) == 100.0
    assert country_component(profil, _beasiswa(country="Luar Negeri")) == 100.0
    assert country_component(profil, _beasiswa(country="Indonesia")) < 50.0


def test_country_tanpa_tujuan_netral() -> None:
    assert country_component(_profil(destination_country=None), _beasiswa()) == 60.0


def test_deadline_dekat_lebih_baik_dari_lewat() -> None:
    assert deadline_component(None) == 60.0
    assert deadline_component("2020-01-01") == 0.0
    assert deadline_component("2099-01-01") > 0.0


# ── skor keseluruhan ────────────────────────────────────────────────
def test_skor_dalam_rentang_nol_seratus() -> None:
    hasil = score_scholarship(_profil(), _beasiswa())
    assert 0.0 <= hasil.score <= 100.0


def test_skor_ada_rincian_semua_komponen() -> None:
    hasil = score_scholarship(_profil(), _beasiswa())
    assert set(hasil.breakdown) == set(MATCH_WEIGHTS)


def test_alasan_dan_celah_terisi() -> None:
    hasil = score_scholarship(_profil(gpa=2.5), _beasiswa(min_gpa=3.0, deadline="2020-01-01"))
    assert any("IPK" in item for item in hasil.gaps)
    assert any("ditutup" in item for item in hasil.gaps)


def test_syarat_bahasa_jadi_celah_bila_kurang() -> None:
    hasil = score_scholarship(
        _profil(english_score=450),
        _beasiswa(language_requirement="IELTS 7.0"),
    )
    assert any("IELTS" in item for item in hasil.gaps)


def test_skor_lebih_tinggi_untuk_beasiswa_yang_cocok() -> None:
    profil = _profil(gpa=3.8, destination_country="Inggris")
    cocok = score_scholarship(profil, _beasiswa())
    tidak_cocok = score_scholarship(profil, _beasiswa(country="Jepang", degree_levels=["S3"], min_gpa=3.9))
    assert cocok.score > tidak_cocok.score


def test_rank_mengurutkan_menurun() -> None:
    profil = _profil()
    katalog = [
        _beasiswa(id="a", name="A", country="Jepang", degree_levels=["S3"]),
        _beasiswa(id="b", name="B", country="Inggris"),
        _beasiswa(id="c", name="C", country="Inggris", min_gpa=2.0),
    ]
    hasil = rank_scholarships(profil, katalog)
    assert [item.score for item in hasil] == sorted((item.score for item in hasil), reverse=True)
    assert hasil[0].scholarship.country == "Inggris"


def test_rank_limit_dan_min_score() -> None:
    profil = _profil()
    katalog = [_beasiswa(id=f"x{i}", name=f"X{i}") for i in range(5)]
    assert len(rank_scholarships(profil, katalog, limit=2)) == 2
    tinggi = rank_scholarships(profil, katalog, min_score=99.0)
    assert all(item.score >= 99.0 for item in tinggi)


def test_days_until_menangani_format_salah() -> None:
    assert days_until("bukan-tanggal") is None
    assert days_until(None) is None
