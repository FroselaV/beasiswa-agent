"""Chatbot perubahan profil: hanya bagian tertentu, nilai dari daftar resmi,
wajib konfirmasi, dan dibatasi per hari."""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import perubahan
from backend.db import repositories as repo
from shared.negara_pilihan import cari_negara_dalam_teks, cocokkan_negara
from shared.schemas import Skill, StudentProfile


@pytest.fixture()
def terkunci(siapkan_database):
    profil = repo.upsert_student(
        StudentProfile(
            name="Wilson Uji",
            university="Universitas Internasional Batam",
            major="Pertambangan",
            semester=3,
            gpa=3.0,
            destination_countries=["Amerika Serikat"],
            field_interest=["Sistem Informasi", "Pengembangan Web"],
            skills=[Skill(name="SQL", level=3), Skill(name="AI", level=3)],
        )
    )
    repo.lock_student(profil.id)
    return repo.get_student(profil.id)


def _usul(pesan: str) -> dict:
    return asyncio.run(perubahan.usulkan(pesan))


def test_alias_negara() -> None:
    assert cocokkan_negara("usa") == "Amerika Serikat"
    assert cocokkan_negara("Korea") == "Korea Selatan"
    assert cocokkan_negara("planet mars") is None
    assert [n for _, n in cari_negara_dalam_teks("ganti Amerika Serikat jadi Jepang")] == [
        "Amerika Serikat",
        "Jepang",
    ]
    # "as" biasa di kalimat bukan Amerika Serikat.
    assert cari_negara_dalam_teks("sama seperti as biasa") == []


def test_ganti_negara_butuh_konfirmasi(terkunci) -> None:
    hasil = _usul("ganti negara tujuan Amerika Serikat jadi Jepang")
    assert hasil["status"] == "usulan"
    # Belum berubah sebelum dikonfirmasi.
    assert repo.get_student(terkunci.id).destination_countries == ["Amerika Serikat"]

    jadi = perubahan.konfirmasi(hasil["usulan"]["id"])
    assert jadi["status"] == "diterapkan"
    profil = repo.get_student(terkunci.id)
    assert profil.destination_countries == ["Jepang"]
    assert profil.locked_at  # tetap terkunci
    # Usulan yang sama tidak bisa dipakai dua kali.
    assert perubahan.konfirmasi(hasil["usulan"]["id"])["status"] == "ditolak"


def test_tambah_negara_dan_batas_maksimal(terkunci) -> None:
    hasil = _usul("tambah negara Korea dan Belanda")
    assert hasil["status"] == "usulan"
    perubahan.konfirmasi(hasil["usulan"]["id"])
    assert repo.get_student(terkunci.id).destination_countries == [
        "Amerika Serikat",
        "Korea Selatan",
        "Belanda",
    ]
    tolak = _usul("tambah negara Jerman")
    assert tolak["status"] == "ditolak"
    assert "maksimal" in tolak["answer"]


def test_negara_asal_ditolak(terkunci) -> None:
    hasil = _usul("ganti negara tujuan jadi Wakanda")
    assert hasil["status"] == "ditolak"


@pytest.mark.parametrize(
    "pesan",
    ["ubah IPK saya jadi 3.9", "ganti nama jadi Budi", "ganti jurusan jadi Kedokteran", "toefl saya 600"],
)
def test_data_resmi_tidak_bisa_diubah(terkunci, pesan) -> None:
    hasil = _usul(pesan)
    assert hasil["status"] == "ditolak"
    assert "tidak bisa diubah" in hasil["answer"]


def test_minat_harus_dari_daftar(terkunci) -> None:
    assert _usul("tambah minat main game seharian")["status"] in {"ditolak", "info"}
    hasil = _usul("tambah minat Data Science")
    assert hasil["status"] == "usulan"
    perubahan.konfirmasi(hasil["usulan"]["id"])
    assert "Data Science" in repo.get_student(terkunci.id).field_interest


def test_keterampilan_tambah_dan_ubah_level(terkunci) -> None:
    hasil = _usul("tambah skill Python level 4")
    assert hasil["status"] == "usulan"
    perubahan.konfirmasi(hasil["usulan"]["id"])
    hasil = _usul("ubah level SQL jadi 5")
    assert hasil["status"] == "usulan"
    perubahan.konfirmasi(hasil["usulan"]["id"])
    skill = {s.name: s.level for s in repo.get_student(terkunci.id).skills}
    assert skill["Python"] == 4 and skill["SQL"] == 5
    assert _usul("ubah level SQL jadi 9")["status"] in {"ditolak", "info"}


def test_tambah_prestasi(terkunci) -> None:
    hasil = _usul("tambah prestasi juara 2 lomba UI/UX nasional 2025")
    assert hasil["status"] == "usulan"
    perubahan.konfirmasi(hasil["usulan"]["id"])
    exp = repo.get_student(terkunci.id).experiences[-1]
    assert exp.kind == "prestasi" and exp.level == "nasional" and exp.year == 2025
    assert _usul("tambah prestasi juara 1 lomba 2099")["status"] == "ditolak"


def test_batas_harian(terkunci) -> None:
    for pesan in ("ubah jenjang jadi S2", "tambah minat Manajemen Bisnis", "tambah skill Excel"):
        hasil = _usul(pesan)
        assert hasil["status"] == "usulan", hasil
        assert perubahan.konfirmasi(hasil["usulan"]["id"])["status"] == "diterapkan"
    habis = _usul("tambah negara Jepang")
    assert habis["status"] == "ditolak"
    assert "Batas" in habis["answer"]


def test_batal_tidak_mengubah(terkunci) -> None:
    hasil = _usul("hapus negara Amerika Serikat")
    perubahan.batalkan(hasil["usulan"]["id"])
    assert repo.get_student(terkunci.id).destination_countries == ["Amerika Serikat"]


def test_endpoint(client, terkunci) -> None:
    usul = client.post("/api/students/changes/propose", json={"message": "ganti negara jadi Jepang"}).json()
    assert usul["status"] == "usulan"
    jadi = client.post(f"/api/students/changes/{usul['usulan']['id']}/confirm").json()
    assert jadi["student"]["destination_countries"] == ["Jepang"]
    riwayat = client.get("/api/students/changes").json()
    assert riwayat["items"][0]["bagian"] == "negara"
    assert riwayat["kuota"]["terpakai"] == 1
