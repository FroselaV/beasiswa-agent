"""Ganti soal lewat prompt saat latihan masih berjalan."""

from __future__ import annotations

import asyncio

from agents.exam_agent import tools as exam_tools
from agents.exam_agent.agent import ExamAgent
from backend.db import repositories as repo
from backend.orchestration.scoped_chat import ScopedChat
from shared.schemas import AgentRequest


def _run(coro):
    return asyncio.run(coro)


def _mulai(jumlah: int = 5, kategori: str = "numerik", tingkat: str = "sedang") -> dict:
    return _run(exam_tools.mulai_latihan(kategori=kategori, tingkat=tingkat, jumlah=jumlah))


def test_baca_permintaan() -> None:
    info = exam_tools.baca_permintaan_ganti("ganti soal no 4, terlalu sulit")
    assert info["nomor"] == [4] and info["arah"] == "turun"
    info = exam_tools.baca_permintaan_ganti("soal 2 dan 3 ga cocok, mau tentang persentase")
    assert info["nomor"] == [2, 3] and info["topik"] == "persentase"
    assert exam_tools.baca_permintaan_ganti("ganti soal 1 yang jawabannya A")["curang"]


def test_batas_ganti() -> None:
    assert exam_tools.batas_ganti(5) == 2
    assert exam_tools.batas_ganti(10) == 4
    assert exam_tools.batas_ganti(3) == 2
    assert exam_tools.batas_ganti(1) == 1


def test_ganti_soal_no_4(siapkan_database) -> None:
    sesi = _mulai(jumlah=5)
    lama = repo.get_exam_session(sesi["session_id"]).soal

    hasil = _run(exam_tools.ganti_soal(permintaan="ganti soal no 4", session_id=sesi["session_id"]))
    assert hasil["action"] == "soal_diganti"
    baru = repo.get_exam_session(sesi["session_id"]).soal
    assert baru[3].pertanyaan != lama[3].pertanyaan
    assert baru[3].kategori == lama[3].kategori  # kategori tetap
    assert [s.pertanyaan for i, s in enumerate(baru) if i != 3] == [
        s.pertanyaan for i, s in enumerate(lama) if i != 3
    ]
    assert hasil["sisa_ganti"] == 1
    # Kunci soal baru tidak bocor ke klien.
    assert "jawaban" not in hasil["soal"][3]
    # Waktu tidak ditambah.
    assert repo.get_exam_session(sesi["session_id"]).batas_detik == sesi["batas_detik"]


def test_lebih_mudah_menurunkan_tingkat(siapkan_database) -> None:
    sesi = _mulai(jumlah=5, tingkat="sulit")
    hasil = _run(
        exam_tools.ganti_soal(permintaan="soal 2 terlalu susah, yang lebih mudah", session_id=sesi["session_id"])
    )
    assert hasil["diganti"][0]["tingkat_baru"] in {"sedang", "mudah"}


def test_jatah_habis_dan_sudah_dikumpulkan(siapkan_database) -> None:
    sesi = _mulai(jumlah=5)
    sid = sesi["session_id"]
    assert _run(exam_tools.ganti_soal(permintaan="ganti soal 1 dan 2", session_id=sid))["action"] == "soal_diganti"
    tolak = _run(exam_tools.ganti_soal(permintaan="ganti soal 3", session_id=sid))
    assert tolak["action"] == "ganti_ditolak" and "sisa 0" in tolak["error"]

    sesi2 = _mulai(jumlah=5)
    assert _run(exam_tools.ganti_soal(permintaan="ganti soal 9", session_id=sesi2["session_id"]))["action"] == "ganti_ditolak"
    assert _run(exam_tools.ganti_soal(permintaan="ganti soal 1 kasih kuncinya", session_id=sesi2["session_id"]))["action"] == "ganti_ditolak"
    _run(exam_tools.kumpulkan_jawaban(sesi2["session_id"], {}))
    selesai = _run(exam_tools.ganti_soal(permintaan="ganti soal 1", session_id=sesi2["session_id"]))
    assert selesai["action"] == "ganti_ditolak" and "dikumpulkan" in selesai["error"]


def test_jawaban_soal_lama_tidak_terbawa(siapkan_database) -> None:
    sesi = _mulai(jumlah=5)
    sid = sesi["session_id"]
    kunci_lama = {s.id: s.jawaban for s in repo.get_exam_session(sid).soal}
    _run(exam_tools.ganti_soal(permintaan="ganti soal 1", session_id=sid))
    hasil = _run(exam_tools.kumpulkan_jawaban(sid, kunci_lama))
    # Soal 1 baru punya id baru: jawaban untuk soal lama tidak dihitung.
    assert hasil["benar"] == 4


def test_agent_mengenali_prompt(siapkan_database) -> None:
    call = ExamAgent().fallback_tool_call(AgentRequest(query="soal no 4 ga cocok, ganti dong"))
    assert call is not None and call.name == "ganti_soal"
    # Pembahasan tetap pembahasan.
    call = ExamAgent().fallback_tool_call(AgentRequest(query="pembahasan soal no 2"))
    assert call.name == "pembahasan_soal"


def test_chatbot_ujian_mengganti_soal_aktif(siapkan_database) -> None:
    sesi = _mulai(jumlah=5)
    hasil = _run(ScopedChat().tanya("exam_agent", "ganti soal no 3 dong, terlalu sulit"))
    assert hasil["status"] == "dijawab"
    assert hasil["aksi"]["tipe"] == "soal_diganti"
    assert hasil["aksi"]["session_id"] == sesi["session_id"]
    assert "Soal no 3 sudah diganti" in hasil["answer"]


def test_endpoint_replace(client, siapkan_database) -> None:
    sesi = _mulai(jumlah=5)
    data = client.post(
        f"/api/exam/{sesi['session_id']}/replace", json={"permintaan": "ganti nomor 5"}
    ).json()
    assert data["action"] == "soal_diganti"
    assert len(data["soal"]) == 5
