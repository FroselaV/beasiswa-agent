"""Test normalisasi input profil (penyebab HTTP 422)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from shared.schemas import Experience, StudentProfile


@pytest.mark.parametrize(
    ("masukan", "harapan"),
    [
        ("organisasi", "organisasi"),
        ("BEM", "organisasi"),
        ("himpunan", "organisasi"),
        ("kompetisi", "prestasi"),
        ("Lomba", "prestasi"),
        ("prestasi", "prestasi"),
        ("magang", "kerja"),
        ("internship", "kerja"),
        ("kepanitiaan", "kegiatan"),
        ("jenis-tidak-dikenal", "lainnya"),
    ],
)
def test_jenis_pengalaman_dinormalkan(masukan: str, harapan: str) -> None:
    """Input bebas seperti "kompetisi" tidak boleh menggagalkan permintaan."""
    item = Experience(kind=masukan, title="Contoh")
    assert item.kind == harapan


@pytest.mark.parametrize(
    ("masukan", "harapan"),
    [
        ("Universitas", "lokal"),
        ("kampus", "lokal"),
        ("Nasional", "nasional"),
        ("provinsi", "wilayah"),
        ("Internasional", "internasional"),
        ("", None),
        (None, None),
    ],
)
def test_tingkat_prestasi_dinormalkan(masukan, harapan) -> None:
    item = Experience(kind="prestasi", title="Contoh", level=masukan)
    assert item.level == harapan


def test_profil_dari_kasus_nyata() -> None:
    """Kasus yang sebelumnya gagal dengan HTTP 422."""
    profil = StudentProfile(
        name="Andi Pratama",
        university="Universitas Gadjah Mada",
        major="Ilmu Hukum",
        degree="S1",
        semester=6,
        gpa=3.72,
        destination_country="indonesia",
        field_interest=["Hukum Internasional", "HAM", "Legal Research"],
        english_score=610,
        skills=[
            {"name": "analytical thinking", "level": 5},
            {"name": "public speaking", "level": 4},
            {"name": "research", "level": 5},
            {"name": "writing", "level": 4},
        ],
        experiences=[
            {
                "kind": "organisasi",
                "title": "Badan Eksekutif Mahasiswa",
                "role": "Staff Kajian Strategis",
                "year": 2025,
                "level": "Universitas",
            },
            {
                "kind": "kompetisi",
                "title": "Debat Hukum Nasional",
                "role": "Juara 2",
                "year": 2025,
                "level": "Nasional",
            },
        ],
    )

    assert profil.experiences[0].kind == "organisasi"
    assert profil.experiences[0].level == "lokal"
    assert profil.experiences[1].kind == "prestasi"
    assert profil.experiences[1].level == "nasional"
    assert len(profil.skills) == 4


def test_level_skill_di_luar_rentang_tetap_ditolak() -> None:
    """Validasi yang memang penting tetap berjalan."""
    with pytest.raises(ValidationError):
        StudentProfile(
            name="X",
            major="Y",
            skills=[{"name": "Python", "level": 9}],
        )


def test_gpa_di_luar_rentang_ditolak() -> None:
    with pytest.raises(ValidationError):
        StudentProfile(name="X", major="Y", gpa=5.0)
