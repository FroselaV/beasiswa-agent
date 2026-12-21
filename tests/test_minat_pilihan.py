"""Test: bidang minat hanya boleh dipilih dari daftar resmi (tidak diketik bebas)."""

from __future__ import annotations

import asyncio

import pytest

from shared.exceptions import ValidationProblem
from shared.minat_pilihan import MAKS_MINAT, cocokkan_minat, saring_minat, semua_minat


def test_daftar_minat_sekitar_seratus_dan_unik() -> None:
    daftar = semua_minat()
    assert 100 <= len(daftar) <= 120
    assert len(daftar) == len(set(daftar))


def test_cocokkan_tidak_peka_huruf_dan_alias() -> None:
    assert cocokkan_minat("sistem informasi") == "Sistem Informasi"
    assert cocokkan_minat("  HAM ") == "Hak Asasi Manusia (HAM)"
    assert cocokkan_minat("makan bakso") is None


def test_saring_minat_memisahkan_sah_dan_ditolak() -> None:
    sah, ditolak = saring_minat(["data science", "Data Science", "asdf", ""])
    assert sah == ["Data Science"]
    assert ditolak == ["asdf"]


def test_api_daftar_pilihan_minat(client) -> None:
    data = client.get("/api/students/minat-options").json()
    assert data["maks"] == MAKS_MINAT
    semua = [m for grup in data["kategori"] for m in grup["minat"]]
    assert "Hukum Internasional" in semua
    assert len(semua) == len(semua_minat())


def _payload(minat: list[str]) -> dict:
    return {
        "name": "Uji Minat",
        "major": "Ilmu Hukum",
        "degree": "S1",
        "gpa": 3.5,
        "field_interest": minat,
    }


def test_api_menolak_minat_di_luar_daftar(client) -> None:
    respon = client.post("/api/students", json=_payload(["Hukum Internasional", "rebahan"]))
    assert respon.status_code == 422
    assert "rebahan" in respon.json()["error"]


def test_api_menolak_minat_terlalu_banyak(client) -> None:
    respon = client.post("/api/students", json=_payload(semua_minat()[: MAKS_MINAT + 1]))
    assert respon.status_code == 422


def test_api_merapikan_nama_minat(client) -> None:
    respon = client.post("/api/students", json=_payload(["hukum internasional", "ham"]))
    assert respon.status_code == 200
    assert respon.json()["student"]["field_interest"] == [
        "Hukum Internasional",
        "Hak Asasi Manusia (HAM)",
    ]


def test_ubah_minat_lewat_chat_juga_dibatasi(profil) -> None:
    from agents.profile_agent import tools as profile_tools

    with pytest.raises(ValidationProblem):
        asyncio.run(profile_tools.update_profile("minat", "main game, tidur", student_id=profil.id))

    hasil = asyncio.run(
        profile_tools.update_profile("minat", "data science, keamanan siber", student_id=profil.id)
    )
    assert hasil["action"] == "updated"


# ── profil terkunci setelah disimpan ─────────────────────────────
def test_profil_terkunci_setelah_disimpan(client) -> None:
    pertama = client.post("/api/students", json=_payload(["Data Science"])).json()["student"]
    assert pertama["locked_at"]

    ubah = {**_payload(["Keamanan Siber"]), "id": pertama["id"], "name": "Nama Baru"}
    respon = client.post("/api/students", json=ubah)
    assert respon.status_code == 409
    assert respon.json()["code"] == "profile_locked"

    from backend.db import repositories as repo

    tetap = repo.get_student(pertama["id"])
    assert tetap.name == "Uji Minat"
    assert tetap.field_interest == ["Data Science"]


def test_profil_terkunci_tidak_bisa_diubah_lewat_chat(client) -> None:
    from agents.profile_agent import tools as profile_tools

    siswa = client.post("/api/students", json=_payload(["Data Science"])).json()["student"]
    for coro in (
        profile_tools.update_profile("ipk", "4.0", student_id=siswa["id"]),
        profile_tools.add_skill("Python", 5, student_id=siswa["id"]),
        profile_tools.add_experience("prestasi", "Juara 1", student_id=siswa["id"]),
    ):
        with pytest.raises(ValidationProblem):
            asyncio.run(coro)
