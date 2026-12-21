"""Test Agent 4 — Persiapan Ujian Beasiswa."""

from __future__ import annotations

import asyncio

import pytest

from agents.exam_agent import quiz
from agents.exam_agent import tools as exam_tools
from shared.constants import EXAM_CATEGORIES, EXAM_LEVELS


def _jalankan(coro):
    return asyncio.run(coro)


def _mulai(kategori="numerik", tingkat="sedang", jumlah=3):
    return _jalankan(
        exam_tools.mulai_latihan(kategori=kategori, tingkat=tingkat, jumlah=jumlah)
    )


# ── 1. pembuatan soal ─────────────────────────────────────────────
def test_bank_soal_lengkap_untuk_semua_kombinasi() -> None:
    for kategori in EXAM_CATEGORIES:
        for tingkat in EXAM_LEVELS:
            soal = quiz.soal_dari_bank(kategori, tingkat, 1)
            assert soal, f"bank kosong untuk {kategori}/{tingkat}"
            assert soal[0].jawaban in ("A", "B", "C", "D")
            assert set(soal[0].pilihan) == {"A", "B", "C", "D"}


def test_soal_dari_bank_selalu_terisi_walau_jumlah_banyak() -> None:
    soal = quiz.soal_dari_bank("logika", "sulit", 5)

    assert len(soal) == 5
    assert all(item.pertanyaan for item in soal)
    assert all(item.pembahasan for item in soal)


def test_validasi_menolak_soal_tidak_lengkap() -> None:
    assert quiz.validasi_soal({"pertanyaan": "pendek"}, "logika", "mudah") is None
    assert (
        quiz.validasi_soal(
            {
                "pertanyaan": "Soal tanpa pilihan lengkap",
                "pilihan": {"A": "satu", "B": "dua"},
                "jawaban": "A",
            },
            "logika",
            "mudah",
        )
        is None
    )


def test_validasi_menerima_soal_lengkap() -> None:
    soal = quiz.validasi_soal(
        {
            "kategori": "logika",
            "tingkat": "sulit",
            "pertanyaan": "Jika semua A adalah B, dan X adalah A, maka ...",
            "pilihan": {"A": "X adalah B", "B": "X bukan B", "C": "B adalah X", "D": "-"},
            "jawaban": "A",
            "pembahasan": "Silogisme.",
        },
        "logika",
        "mudah",
    )

    assert soal is not None
    assert soal.jawaban == "A"
    # Tingkat dikunci sesuai permintaan pengguna, bukan label yang ditulis LLM.
    assert soal.tingkat == "mudah"
    assert soal.kategori == "logika"


# ── 2. sesi latihan ──────────────────────────────────────────────
def test_mulai_latihan_membuat_sesi_tanpa_kunci(siapkan_database) -> None:
    hasil = _mulai(jumlah=4)

    assert hasil["action"] == "started"
    assert hasil["session_id"].startswith("exam-")
    assert hasil["jumlah"] == 4
    assert hasil["batas_detik"] == 4 * 90
    assert len(hasil["soal"]) == 4
    # kunci jawaban & pembahasan tidak boleh bocor sebelum dinilai
    for item in hasil["soal"]:
        assert "jawaban" not in item
        assert "pembahasan" not in item
        assert set(item["pilihan"]) == {"A", "B", "C", "D"}


def test_mulai_latihan_campuran_memakai_semua_kategori(siapkan_database) -> None:
    hasil = _mulai(kategori="campuran", jumlah=4)
    kategori = {item["kategori"] for item in hasil["soal"]}

    assert len(kategori) == 4


# ── 3. penilaian otomatis ────────────────────────────────────────
def test_penilaian_benar_salah_dan_pembahasan(siapkan_database) -> None:
    sesi = _mulai(kategori="numerik", jumlah=3)
    kunci = {soal.id: soal.jawaban for soal in repo_session(sesi["session_id"]).soal}

    # jawab benar semua
    hasil = _jalankan(
        exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban=kunci)
    )

    assert hasil["action"] == "graded"
    assert hasil["skor"] == 100.0
    assert hasil["benar"] == 3
    assert all(item["benar"] for item in hasil["rincian"])
    assert all(item["pembahasan"] for item in hasil["rincian"])


def test_penilaian_mengidentifikasi_materi_lemah(siapkan_database) -> None:
    sesi = _mulai(kategori="logika", jumlah=3)
    daftar = repo_session(sesi["session_id"]).soal
    # sengaja salah semua
    jawaban = {soal.id: "Z" for soal in daftar}

    hasil = _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban=jawaban))

    assert hasil["skor"] == 0.0
    assert hasil["kategori_lemah"]
    assert hasil["kategori_lemah"][0]["kategori"] == "logika"
    assert hasil["kategori_lemah"][0]["salah"] == 3
    assert hasil["rekomendasi"]
    assert hasil["rekomendasi"][0]["saran"]


def test_jawaban_kosong_dihitung_salah(siapkan_database) -> None:
    sesi = _mulai(jumlah=2)
    hasil = _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban={}))

    assert hasil["skor"] == 0.0
    assert all(item["jawaban_user"] is None for item in hasil["rincian"])


def test_tidak_bisa_dinilai_dua_kali(siapkan_database) -> None:
    sesi = _mulai(jumlah=2)
    pertama = _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban={}))
    kedua = _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban={}))

    assert pertama["action"] == "graded"
    assert kedua["action"] == "already_graded"


def test_sesi_tidak_ditemukan(siapkan_database) -> None:
    hasil = _jalankan(exam_tools.kumpulkan_jawaban("exam-tidak-ada", jawaban={}))

    assert hasil["action"] == "no_session"


# ── 4. riwayat ───────────────────────────────────────────────────
def test_riwayat_latihan_menampilkan_skor(siapkan_database) -> None:
    sesi = _mulai(jumlah=2)
    _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban={}))

    hasil = exam_tools.riwayat_latihan(limit=5)

    assert hasil["action"] == "history"
    assert hasil["count"] >= 1
    assert any(item["skor"] is not None for item in hasil["items"])


# ── 5. render & deteksi niat ────────────────────────────────────
def test_render_soal_tidak_membocorkan_kunci(siapkan_database) -> None:
    sesi = _mulai(jumlah=1)
    teks = exam_tools.render(sesi)

    assert "Latihan" in teks
    # kunci dan pembahasan belum boleh terbuka sebelum dinilai
    assert "kunci:" not in teks.lower()
    assert "akan terbuka" in teks.lower()


def test_render_hasil_memuat_pembahasan(siapkan_database) -> None:
    sesi = _mulai(jumlah=1)
    hasil = _jalankan(exam_tools.kumpulkan_jawaban(sesi["session_id"], jawaban={}))
    teks = exam_tools.render(hasil)

    assert "Skor:" in teks
    assert "Pembahasan:" in teks
    assert "Materi yang perlu diperbaiki" in teks


@pytest.mark.parametrize(
    ("kalimat", "kategori"),
    [
        ("buat latihan soal numerik", "numerik"),
        ("kasih tryout logika dong", "logika"),
        ("latihan soal bahasa inggris", "bahasa_inggris"),
        ("kuis akademik", "akademik"),
    ],
)
def test_detect_intent_kategori(kalimat: str, kategori: str) -> None:
    call = exam_tools.detect_intent(kalimat)

    assert call is not None
    assert call.name == "mulai_latihan"
    assert call.arguments["kategori"] == kategori


def test_detect_intent_riwayat() -> None:
    call = exam_tools.detect_intent("lihat riwayat latihan saya")

    assert call is not None
    assert call.name == "riwayat_latihan"


# ── 6. endpoint ─────────────────────────────────────────────────
def test_endpoint_mulai_dan_kumpulkan(client, siapkan_database) -> None:
    mulai = client.post("/api/exam/start?kategori=numerik&tingkat=mudah&jumlah=2").json()
    assert mulai["action"] == "started"
    assert len(mulai["soal"]) == 2

    sesi = repo_session(mulai["session_id"])
    kunci = {soal.id: soal.jawaban for soal in sesi.soal}

    nilai = client.post(
        f"/api/exam/{mulai['session_id']}/submit", json={"jawaban": kunci}
    ).json()

    assert nilai["action"] == "graded"
    assert nilai["skor"] == 100.0


def test_endpoint_history_dan_options(client, siapkan_database) -> None:
    opsi = client.get("/api/exam/options").json()
    assert set(opsi["kategori"]) == set(EXAM_CATEGORIES)

    riwayat = client.get("/api/exam/history").json()
    assert riwayat["action"] == "history"


def test_agent_terdaftar_di_registry() -> None:
    from agents.registry import available_agents

    assert "exam_agent" in available_agents()


def repo_session(session_id: str):
    from backend.db import repositories as repo

    return repo.get_exam_session(session_id)
