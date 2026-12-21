"""Keterampilan dari daftar resmi + tambahan sendiri yang masuk akal,
dan dropdown saran untuk minat/keterampilan di chatbot perubahan profil."""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import perubahan
from backend.db import repositories as repo
from shared import keterampilan_pilihan as kp
from shared.minat_pilihan import saran_minat
from shared.schemas import Skill, StudentProfile


class _LLMPalsu:
    """LLM tiruan: menganggap 'TensorFlow' keterampilan, selainnya bukan."""

    is_configured = True

    def __init__(self) -> None:
        self.dipanggil = 0

    async def complete(self, *, system: str, user: str, **_: object) -> str:
        self.dipanggil += 1
        if "tensorflow" in user.lower():
            return "YA | TensorFlow"
        return "TIDAK | bukan keterampilan"


@pytest.fixture()
def llm_palsu(monkeypatch):
    palsu = _LLMPalsu()
    monkeypatch.setattr("shared.llm.get_llm", lambda: palsu)
    kp._cache_cek.clear()
    return palsu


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
            skills=[Skill(name="SQL", level=3)],
        )
    )
    repo.lock_student(profil.id)
    return repo.get_student(profil.id)


def _usul(pesan: str) -> dict:
    return asyncio.run(perubahan.usulkan(pesan))


def test_daftar_dan_alias() -> None:
    assert kp.cocokkan_keterampilan("python") == "Python"
    assert kp.cocokkan_keterampilan("excel") == "Microsoft Excel"
    assert kp.cocokkan_keterampilan("doraemon") is None
    assert kp.saran_keterampilan("phyton")[0][0] == "Python"


def test_format_jelas_aneh_ditolak_tanpa_llm(llm_palsu) -> None:
    for teks in ("doraemon", "makan bakso", "aaaaaa", "https://x.com"):
        assert asyncio.run(kp.nilai_keterampilan(teks))["ok"] is False
    assert llm_palsu.dipanggil == 0  # tidak perlu bertanya ke LLM


def test_tambahan_sendiri_dinilai_llm(llm_palsu) -> None:
    assert asyncio.run(kp.nilai_keterampilan("tensorflow")) == {
        "ok": True, "nama": "TensorFlow", "resmi": False, "alasan": ""
    }
    assert asyncio.run(kp.nilai_keterampilan("sepak takraw"))["ok"] is False


def test_tanpa_llm_hanya_daftar(monkeypatch) -> None:
    class Mati:
        is_configured = False

    monkeypatch.setattr("shared.llm.get_llm", lambda: Mati())
    kp._cache_cek.clear()
    assert asyncio.run(kp.nilai_keterampilan("TensorFlow"))["ok"] is False
    assert asyncio.run(kp.nilai_keterampilan("Python"))["ok"] is True


def test_saran_minat_dari_kata_topik() -> None:
    opsi, rumpun, asal = saran_minat("apa bidang minat yg berhubungan dengan komputer")
    assert rumpun == "Teknologi & Data"
    assert asal == "topik"
    assert "Data Science" in opsi


def test_bot_skill_doraemon_ditolak_dengan_dropdown(terkunci, llm_palsu) -> None:
    hasil = _usul("tambah skill doraemon")
    assert hasil["status"] == "ditolak"
    assert hasil["pilihan"]["bagian"] == "keterampilan"
    assert hasil["pilihan"]["opsi"]  # ada pilihan pengganti
    assert "SQL" not in hasil["pilihan"]["opsi"]  # yang sudah dimiliki tidak ditawarkan


def test_bot_skill_kustom_masuk_akal_jadi_usulan(terkunci, llm_palsu) -> None:
    hasil = _usul("tambah skill tensorflow level 4")
    assert hasil["status"] == "usulan"
    assert "TensorFlow (level 4)" in hasil["usulan"]["ringkas"]


def test_bot_skill_resmi_tidak_perlu_llm(terkunci, llm_palsu) -> None:
    hasil = _usul("tambah skill python level 4")
    assert hasil["status"] == "usulan"
    assert llm_palsu.dipanggil == 0


def test_bot_minat_tidak_ada_diberi_dropdown(terkunci) -> None:
    hasil = _usul("Mau ubah bidang minat ke doraemon")
    assert hasil["status"] == "ditolak"
    assert "doraemon" in hasil["answer"].lower()
    assert hasil["pilihan"]["bagian"] == "minat"
    assert "Sistem Informasi" not in hasil["pilihan"]["opsi"]  # sudah dipilih
    # Doraemon tidak berhubungan dengan teknologi: judul tidak boleh bilang begitu.
    assert "minatmu sekarang" in hasil["pilihan"]["judul"]


def test_bot_pertanyaan_minat_dijawab_pilihan(terkunci) -> None:
    hasil = _usul("apa bidang minat yg berhubungan dengan komputer")
    assert hasil["status"] == "info"
    assert "Data Science" in hasil["pilihan"]["opsi"]


def test_bot_pertanyaan_skill_dijawab_pilihan(terkunci) -> None:
    hasil = _usul("skill apa yang cocok untuk tambang?")
    assert hasil["status"] == "info"
    assert "Perencanaan Tambang" in hasil["pilihan"]["opsi"]
    assert hasil["pilihan"]["pakai_level"] is True
