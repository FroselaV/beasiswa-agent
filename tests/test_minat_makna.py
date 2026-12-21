"""Test pemahaman MAKNA minat (LLM) + penggunaannya di rencana & pencarian."""

from __future__ import annotations

import asyncio

import pytest

from agents.profile_agent import minat as m
from agents.profile_agent import tools as pt
from backend.db import repositories as repo
from shared.llm import LLMReply
from shared.schemas import Skill, StudentProfile


def _jalankan(coro):
    return asyncio.run(coro)


class LLMpalsu:
    def __init__(self, jawaban: str) -> None:
        self.jawaban = jawaban
        self.dipanggil = 0

    @property
    def is_configured(self) -> bool:
        return True

    async def complete(self, *, system, user, temperature=0.3):  # noqa: ANN001
        self.dipanggil += 1
        return self.jawaban


class LLMtidakSiap:
    """LLM tanpa API key: is_configured False dan complete tidak boleh dipanggil."""

    is_configured = False

    async def complete(self, *, system, user, temperature=0.3):  # noqa: ANN001
        raise AssertionError("complete tidak boleh dipanggil saat LLM tidak siap")


@pytest.fixture(autouse=True)
def bersihkan_cache():
    m._CACHE.clear()
    yield
    m._CACHE.clear()


# ── 1. pemahaman makna lewat LLM ──────────────────────────────────
def test_pemahaman_memakai_llm(monkeypatch) -> None:
    jawaban = (
        '{"kelompok": "video", "ringkas": "menyuarakan narasi", '
        '"keterampilan": ["Teknik vokal", "Penggunaan DAW"], '
        '"aktivitas": ["Buat demo reel voice over"], '
        '"sertifikasi": ["Sertifikat voice acting"], '
        '"kata_kunci_pencarian": ["kelas voice over"]}'
    )
    llm = LLMpalsu(jawaban)
    monkeypatch.setattr(m, "get_llm", lambda: llm)

    hasil = _jalankan(m.pahami_minat(["voice over"]))

    assert llm.dipanggil == 1
    assert hasil["kelompok"] == "video"
    assert "Teknik vokal" in hasil["keterampilan"]
    assert hasil["kata_kunci_pencarian"] == ["kelas voice over"]


def test_pemahaman_di_cache(monkeypatch) -> None:
    llm = LLMpalsu('{"kelompok": "data", "ringkas": "x", "keterampilan": ["SQL"]}')
    monkeypatch.setattr(m, "get_llm", lambda: llm)

    _jalankan(m.pahami_minat(["data intelligence"]))
    _jalankan(m.pahami_minat(["data intelligence"]))

    assert llm.dipanggil == 1, "minat yang sama tidak boleh memanggil LLM dua kali"


def test_llm_mengembalikan_json_rusak_memakai_cadangan(monkeypatch) -> None:
    llm = LLMpalsu("maaf saya tidak bisa")
    monkeypatch.setattr(m, "get_llm", lambda: llm)

    hasil = _jalankan(m.pahami_minat(["video making"]))

    assert hasil["kelompok"] == "video"
    assert hasil["aktivitas"], "cadangan kata kunci harus terisi"


def test_tanpa_llm_memakai_kata_kunci(monkeypatch) -> None:
    monkeypatch.setattr(m, "get_llm", lambda: LLMtidakSiap())

    hasil = _jalankan(m.pahami_minat(["data intelligence"]))

    assert hasil["kelompok"] == "data"
    assert hasil["aktivitas"]


def test_dua_minat_cadangan_menggabung(monkeypatch) -> None:
    monkeypatch.setattr(m, "get_llm", lambda: LLMtidakSiap())

    hasil = _jalankan(m.pahami_minat(["video making", "data intelligence"]))
    teks = " ".join(hasil["aktivitas"]).lower()

    assert "video" in teks or "editing" in teks
    assert "data" in teks


# ── 2. rencana memakai pemahaman, bukan hanya jurusan ────────────
def test_rencana_memakai_hasil_pemahaman() -> None:
    pemahaman = {
        "kelompok": "video",
        "ringkas": "menyuarakan narasi",
        "keterampilan": ["Teknik vokal"],
        "aktivitas": ["Buat demo reel voice over"],
        "sertifikasi": ["Sertifikat voice acting"],
        "kata_kunci_pencarian": ["kelas voice over"],
    }
    butir = m.rencana_dari_pemahaman(pemahaman, ["voice over"])

    aktivitas = [item[0] for item in butir]
    assert any("demo reel" in teks for teks in aktivitas)
    assert any("Teknik vokal" in teks for teks in aktivitas)
    # sertifikasi dari LLM harus diberi catatan untuk diperiksa
    sertifikat = [item for item in butir if item[1] == "sertifikasi"]
    assert sertifikat and "periksa" in sertifikat[0][2].lower()


def test_analyze_profile_memakai_pemahaman(siapkan_database, monkeypatch) -> None:
    jawaban = (
        '{"kelompok": "video", "ringkas": "menyuarakan narasi", '
        '"keterampilan": ["Teknik vokal"], "aktivitas": ["Buat demo reel voice over"], '
        '"sertifikasi": [], "kata_kunci_pencarian": ["kelas voice over"]}'
    )
    llm = LLMpalsu(jawaban)
    monkeypatch.setattr(m, "get_llm", lambda: llm)

    profil = repo.upsert_student(
        StudentProfile(
            name="Rani",
            major="Ilmu Komunikasi",
            degree="S1",
            semester=4,
            gpa=3.6,
            destination_countries=["Indonesia"],
            english_score=560,
            field_interest=["voice over"],
            skills=[Skill(name="public speaking", level=4)],
        )
    )

    hasil = _jalankan(pt.analyze_profile(student_id=profil.id))
    aktivitas = " ".join(item["activity"] for item in hasil["development"]).lower()

    assert "demo reel voice over" in aktivitas
    assert "teknik vokal" in aktivitas
    assert hasil["minat_pemahaman"]["ringkas"] == "menyuarakan narasi"
