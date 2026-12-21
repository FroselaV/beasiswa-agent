"""Test: chatbot per agent hanya menjawab bidangnya & mengalihkan yang lain."""

from __future__ import annotations

import asyncio

import pytest


@pytest.mark.parametrize(
    ("agent", "pesan"),
    [
        ("exam_agent", "mulai latihan soal numerik"),
        ("campus_agent", "kurikulum sistem informasi di UIB"),
        ("productivity_agent", "jadwal saya minggu ini"),
        ("scholarship_agent", "rekomendasi beasiswa untuk saya"),
    ],
)
def test_pertanyaan_sesuai_dijawab_agent_itu(client, agent, pesan) -> None:
    data = client.post(f"/api/chat/agent/{agent}", json={"message": pesan}).json()
    assert data["status"] == "dijawab"
    assert data["agent"] == agent
    assert "redirect" not in data


@pytest.mark.parametrize(
    ("agent", "pesan", "tujuan", "tab"),
    [
        ("exam_agent", "carikan beasiswa LPDP", "scholarship_agent", "rekomendasi"),
        ("campus_agent", "jadwal saya minggu ini", "productivity_agent", "jadwal"),
        ("finance_agent", "latihan soal logika", "exam_agent", "ujian"),
        ("profile_agent", "berapa biaya hidup di Jerman", "finance_agent", "keuangan"),
    ],
)
def test_pertanyaan_agent_lain_ditolak_dan_dialihkan(client, agent, pesan, tujuan, tab) -> None:
    data = client.post(f"/api/chat/agent/{agent}", json={"message": pesan}).json()
    assert data["status"] == "dialihkan"
    assert data["redirect"]["agent"] == tujuan
    assert data["redirect"]["tab"] == tab
    assert "tidak bisa menjawab" in data["answer"]


def test_pertanyaan_di_luar_semua_agent_ditolak(client) -> None:
    data = client.post("/api/chat/agent/exam_agent", json={"message": "resep nasi goreng"}).json()
    assert data["status"] == "di_luar_topik"
    assert "di luar bidang saya" in data["answer"]


def test_sapaan_dijawab_dengan_perkenalan(client) -> None:
    data = client.post("/api/chat/agent/exam_agent", json={"message": "halo"}).json()
    assert data["status"] == "sapaan"
    assert "Persiapan Ujian Beasiswa" in data["answer"]


def test_agent_tidak_dikenal(client) -> None:
    respon = client.post("/api/chat/agent/agen_palsu", json={"message": "halo"})
    assert respon.status_code == 404


# ── pembahasan soal nomor tertentu lewat chatbot ujian ───────────
def _latihan_dinilai(jawab: dict[str, str] | None = None) -> str:
    from agents.exam_agent import tools as exam_tools

    mulai = asyncio.run(exam_tools.mulai_latihan(kategori="numerik", tingkat="mudah", jumlah=3))
    asyncio.run(exam_tools.kumpulkan_jawaban(mulai["session_id"], jawab or {"q-1": "A"}))
    return mulai["session_id"]


@pytest.mark.parametrize(
    "pesan",
    ["riwayat terbaru, soal no2 gmna jawabnya", "kenapa soal nomor 2 salah?", "jawaban soal ke-2 apa"],
)
def test_chat_ujian_membuka_pembahasan_nomor(client, pesan) -> None:
    _latihan_dinilai()
    data = client.post("/api/chat/agent/exam_agent", json={"message": pesan}).json()
    assert data["status"] == "dijawab"
    assert data["tool"] == "pembahasan_soal"
    assert "**Soal 2**" in data["answer"]
    assert "**Kunci:**" in data["answer"]


def test_pembahasan_tidak_dibuka_sebelum_dikumpulkan(client) -> None:
    from agents.exam_agent import tools as exam_tools

    _latihan_dinilai()
    asyncio.run(exam_tools.mulai_latihan(kategori="logika", tingkat="mudah", jumlah=3))
    hasil = exam_tools.pembahasan_soal(nomor=1)
    # Latihan terbaru belum dikumpulkan -> yang dibuka latihan sebelumnya yang sudah dinilai.
    assert hasil["action"] == "pembahasan"
    assert hasil["kategori"] == "numerik"
    assert hasil["catatan"]


def test_nomor_di_luar_jumlah_soal(client) -> None:
    from agents.exam_agent import tools as exam_tools

    _latihan_dinilai()
    assert exam_tools.pembahasan_soal(nomor=9)["action"] == "nomor_salah"


def test_riwayat_menampilkan_tanggal_rapi(client) -> None:
    _latihan_dinilai()
    data = client.post(
        "/api/chat/agent/exam_agent", json={"message": "riwayat latihan saya"}
    ).json()
    assert "T" not in data["answer"].split("\n")[1].split("·")[0]
    assert "benar" in data["answer"]


def test_semua_contoh_pertanyaan_dijawab_agentnya_sendiri() -> None:
    from backend.orchestration.scoped_chat import CONTOH, ScopedChat

    chat = ScopedChat()
    for agent, daftar in CONTOH.items():
        for pesan in daftar:
            status, tujuan, _ = chat.tentukan(agent, pesan)
            assert status == "jawab", (agent, pesan, status, tujuan)


@pytest.mark.parametrize(
    ("pesan", "riwayat"),
    [
        ("maksudnya untuk no 2 aja, mau penjelasan yg lbh jelas aku gapaham pls", []),
        ("aku gapaham pls", ["riwayat terbaru, soal no2 gmna jawabnya"]),
        ("jelasin lebih detail dong", ["soal nomor 2 kenapa salah"]),
    ],
)
def test_chat_ujian_penjelasan_lanjutan(client, pesan, riwayat) -> None:
    _latihan_dinilai()
    data = client.post(
        "/api/chat/agent/exam_agent", json={"message": pesan, "history": riwayat}
    ).json()
    assert data["status"] == "dijawab", data["answer"]
    assert data["tool"] == "jelaskan_soal"
    assert "Penjelasan soal 2" in data["answer"]


def test_lanjutan_tanpa_konteks_tetap_ditolak(client) -> None:
    data = client.post(
        "/api/chat/agent/exam_agent", json={"message": "aku gapaham pls", "history": []}
    ).json()
    assert data["status"] == "di_luar_topik"


def test_penjelasan_memakai_llm_bila_ada(monkeypatch) -> None:
    from agents.exam_agent import tools as exam_tools

    class LLMPalsu:
        is_configured = True

        async def complete(self, **_):
            return "Soal ini menanyakan harga beli. 1. ... **Jawaban B**."

    _latihan_dinilai()
    monkeypatch.setattr("shared.llm.get_llm", lambda: LLMPalsu())
    hasil = asyncio.run(exam_tools.jelaskan_soal(nomor=2))
    assert hasil["action"] == "penjelasan"
    assert "Soal ini menanyakan" in exam_tools.render(hasil)
