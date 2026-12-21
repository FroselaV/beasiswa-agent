"""Test fitur lanjutan Agent 4 (Persiapan Ujian Beasiswa).

Mencakup: pemeriksa kunci jawaban, pemeriksa bahasa, kriteria tingkat, acak posisi
jawaban, generator soal acak, latihan adaptif, personalisasi profil, kolam soal,
model cadangan LLM, waktu per tingkat, dan hapus/reset riwayat.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections import Counter
from types import SimpleNamespace

import pytest

from agents.exam_agent import generator, quiz
from agents.exam_agent import tools as exam_tools
from shared.constants import EXAM_CATEGORIES, EXAM_LEVELS, EXAM_SECONDS_BY_LEVEL
from shared.schemas import ExamQuestion


def _jalankan(coro):
    return asyncio.run(coro)


def _soal_llm(pertanyaan: str, pilihan: dict, jawaban: str, pembahasan: str) -> dict:
    return {
        "pertanyaan": pertanyaan,
        "pilihan": pilihan,
        "jawaban": jawaban,
        "pembahasan": pembahasan,
    }


class LLMPalsu:
    """Pengganti klien LLM: mengembalikan soal JSON tanpa jaringan."""

    is_configured = True

    def __init__(self, pembuat=None) -> None:
        self.permintaan: list[dict] = []
        self._nomor = 0
        self._pembuat = pembuat

    async def complete(self, *, system, user, temperature=0.3, reasoning_effort=None):
        banyak = int(user.split()[1])
        self.permintaan.append({"banyak": banyak, "user": user, "penalaran": reasoning_effort})
        if self._pembuat:
            return self._pembuat(banyak)
        daftar = []
        for _ in range(banyak):
            self._nomor += 1
            daftar.append(
                _soal_llm(
                    f"Soal LLM nomor {self._nomor}: berapa hasil {self._nomor} + 1?",
                    {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "A",
                    "Hasilnya 1. Jawaban: A",
                )
            )
        return json.dumps(daftar)


# ── 1. pemeriksa kunci jawaban ─────────────────────────────────────
ANGKA = {"A": "50", "B": "60", "C": "70", "D": "80"}


def test_kunci_cocok_dengan_pembahasan_diterima() -> None:
    assert quiz.jawaban_konsisten(ANGKA, "B", "25% x 240 = 60. Jawaban: B")


def test_huruf_di_pembahasan_berbeda_dengan_kunci_ditolak() -> None:
    assert not quiz.jawaban_konsisten(ANGKA, "C", "25% x 240 = 60 (B).")


def test_hasil_hitungan_menunjuk_pilihan_lain_ditolak() -> None:
    assert not quiz.jawaban_konsisten(ANGKA, "C", "Total = 48 x 5 = 240; 25% dari 240 = 60.")


def test_pilihan_kembar_ditolak() -> None:
    pilihan = {"A": "09.45", "B": "10.00", "C": "10.00", "D": "10.00"}
    assert not quiz.jawaban_konsisten(pilihan, "B", "07.15 + 2 jam 45 menit = 10.00")


@pytest.mark.parametrize(
    "pembahasan",
    [
        "Hasilnya 0,473 -> tidak ada pilihan; soal tidak tepat.",
        "Ternyata pilihan A salah, hitung ulang: hasilnya 60.",
        "Hasil 502,4, pilih yang paling dekat yaitu 502.",
    ],
)
def test_pembahasan_yang_mengaku_bermasalah_ditolak(pembahasan: str) -> None:
    assert not quiz.jawaban_konsisten(ANGKA, "B", pembahasan)


def test_menyebut_pilihan_lain_yang_salah_tetap_diterima() -> None:
    pilihan = {"A": "play", "B": "plays", "C": "played", "D": "playing"}
    pembahasan = "Pilihan A salah karena yesterday menunjukkan simple past, jadi jawabannya C."
    assert quiz.jawaban_konsisten(pilihan, "C", pembahasan)


def test_validasi_membuang_soal_dengan_kunci_salah() -> None:
    item = _soal_llm("Berapa 25% dari 240?", ANGKA, "D", "25% x 240 = 60 (B).")
    assert quiz.validasi_soal(item, "numerik", "mudah") is None


# ── 2. pemeriksa bahasa (soal bahasa Inggris) ──────────────────────
def test_soal_bahasa_inggris_dalam_bahasa_indonesia_ditolak() -> None:
    item = _soal_llm(
        "Bacalah paragraf berikut: setelah kota itu melarang kendaraan, jumlah penduduk "
        "yang memakai sepeda naik. Apa akibat dari kebijakan tersebut?",
        {"A": "Polusi turun", "B": "Kecelakaan turun", "C": "Jalur sepeda padat", "D": "Bus ramai"},
        "C",
        "Jawaban: C",
    )
    assert quiz.validasi_soal(item, "bahasa_inggris", "sulit") is None


def test_soal_bahasa_inggris_asli_diterima_dan_kategori_dikunci() -> None:
    item = _soal_llm(
        "Choose the correct word: I have lived here ____ 2015.",
        {"A": "for", "B": "since", "C": "during", "D": "at"},
        "B",
        "'Since' untuk titik waktu awal. Jawaban: B",
    )
    item["kategori"] = "akademik"  # label LLM diabaikan
    soal = quiz.validasi_soal(item, "bahasa_inggris", "mudah")
    assert soal is not None
    assert soal.kategori == "bahasa_inggris"


# ── 3. kriteria tingkat kesulitan ──────────────────────────────────
@pytest.mark.parametrize("kategori", list(EXAM_CATEGORIES))
@pytest.mark.parametrize("tingkat", list(EXAM_LEVELS))
def test_kriteria_tingkat_tertulis_untuk_semua_kombinasi(kategori: str, tingkat: str) -> None:
    teks = quiz.kriteria_tingkat(kategori, tingkat)
    assert "BUAT TINGKAT INI" in teks
    assert teks.count("BUAT TINGKAT INI") == 1
    baris_ditandai = next(b for b in teks.splitlines() if "BUAT TINGKAT INI" in b)
    assert baris_ditandai.lower().startswith(f"- {tingkat}")


# ── 3b. membaca balasan LLM yang formatnya sedikit rusak ──────────
def _objek(no: int) -> str:
    return json.dumps(
        _soal_llm(f"Soal {no}?", {"A": "1", "B": "2", "C": "3", "D": "4"}, "A", "Jawaban: A")
    )


def test_balasan_json_utuh_dibaca() -> None:
    assert len(quiz._ambil_json_array(f"[{_objek(1)}, {_objek(2)}]")) == 2


def test_balasan_terpotong_tetap_diselamatkan() -> None:
    terpotong = f'[\n{_objek(1)},\n{_objek(2)},\n{{"pertanyaan": "Soal 3 terpot'
    assert len(quiz._ambil_json_array(terpotong)) == 2


def test_satu_soal_rusak_tidak_membuang_soal_lain() -> None:
    rusak = f'[{_objek(1)}, {{"pertanyaan": "rusak" "pilihan": 1}}, {_objek(2)},]'
    hasil = quiz._ambil_json_array(rusak)
    assert [s["pertanyaan"] for s in hasil] == ["Soal 1?", "Soal 2?"]


def test_balasan_tanpa_json_dikembalikan_none() -> None:
    assert quiz._ambil_json_array("Maaf, saya tidak bisa.") is None


# ── 4. acak posisi jawaban ─────────────────────────────────────────
def _contoh_soal() -> ExamQuestion:
    return ExamQuestion(
        id="q-1",
        kategori="numerik",
        tingkat="mudah",
        pertanyaan="Berapa 25% dari 240?",
        pilihan={"A": "50", "B": "60", "C": "70", "D": "80"},
        jawaban="B",
        pembahasan="25% x 240 = 60 (B). Jawaban: B",
    )


def test_acak_pilihan_mempertahankan_isi_jawaban_benar() -> None:
    for benih in range(50):
        soal = quiz.acak_pilihan(_contoh_soal(), random.Random(benih))
        assert soal.pilihan[soal.jawaban] == "60"
        assert sorted(soal.pilihan.values()) == ["50", "60", "70", "80"]
        # huruf di pembahasan ikut berpindah ke posisi baru
        assert f"({soal.jawaban})" in soal.pembahasan
        assert f"Jawaban: {soal.jawaban}" in soal.pembahasan
        assert quiz.jawaban_konsisten(soal.pilihan, soal.jawaban, soal.pembahasan)


def test_acak_pilihan_menyebar_ke_semua_posisi() -> None:
    acak = random.Random(7)
    posisi = Counter(quiz.acak_pilihan(_contoh_soal(), acak).jawaban for _ in range(400))
    assert set(posisi) == {"A", "B", "C", "D"}
    assert min(posisi.values()) > 50  # tidak menumpuk di satu huruf


# ── 5. generator soal acak ─────────────────────────────────────────
@pytest.mark.parametrize("kategori", ["numerik", "logika"])
@pytest.mark.parametrize("tingkat", list(EXAM_LEVELS))
def test_generator_selalu_valid_dan_konsisten(kategori: str, tingkat: str) -> None:
    acak = random.Random(42)
    for _ in range(150):
        soal = generator.buat_soal_acak(kategori, tingkat, acak)
        assert soal is not None
        assert set(soal["pilihan"]) == {"A", "B", "C", "D"}
        assert len(set(soal["pilihan"].values())) == 4
        assert quiz.jawaban_konsisten(soal["pilihan"], soal["jawaban"], soal["pembahasan"])


def test_bank_cadangan_tidak_berulang_selama_masih_ada() -> None:
    soal = quiz.soal_dari_bank("numerik", "sedang", 12)
    assert len({s.pertanyaan for s in soal}) == 12


# ── 6. pembuatan soal lewat LLM (paralel, pemeriksa, kolam) ────────
def _llm_rusak(banyak: int) -> str:
    return json.dumps(
        [_soal_llm(f"Soal rusak {i}", ANGKA, "D", "25% x 240 = 60 (B).") for i in range(banyak)]
    )


def test_mode_hanya_llm_tidak_memakai_bank(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    monkeypatch.setattr(quiz, "HANYA_LLM", True)
    llm = LLMPalsu(_llm_rusak)

    soal, sumber, alasan = _jalankan(quiz.buat_soal_dengan_alasan("numerik", "sedang", 3, llm=llm))

    assert soal == []
    assert sumber == "gagal"
    assert "hanya 0 dari 3" in alasan
    # sudah mencoba ulang (lebih dari satu putaran) sebelum menyerah
    assert len(llm.permintaan) >= 2


def test_putaran_kedua_melengkapi_soal_yang_kurang(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    monkeypatch.setattr(quiz, "HANYA_LLM", True)
    panggilan = {"n": 0}

    def paket_pertama_rusak(banyak: int) -> str:
        panggilan["n"] += 1
        if panggilan["n"] == 1:
            return _llm_rusak(banyak)  # paket pertama rusak semua
        return json.dumps(
            [
                _soal_llm(
                    f"Soal bagus {panggilan['n']}-{i}?",
                    {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "A",
                    "Hasilnya 1. Jawaban: A",
                )
                for i in range(banyak)
            ]
        )

    soal, sumber, alasan = _jalankan(
        quiz.buat_soal_dengan_alasan("numerik", "sedang", 8, llm=LLMPalsu(paket_pertama_rusak))
    )

    assert len(soal) == 8
    assert sumber == "llm"
    assert alasan is None


def test_tanpa_mode_hanya_llm_soal_rusak_diganti_bank(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    monkeypatch.setattr(quiz, "HANYA_LLM", False)

    soal, sumber, alasan = _jalankan(
        quiz.buat_soal_dengan_alasan("numerik", "sedang", 3, llm=LLMPalsu(_llm_rusak))
    )
    assert len(soal) == 3
    assert sumber == "bank"
    assert "dibuang" in (alasan or "")


def test_mulai_latihan_memberi_pesan_jelas_saat_llm_gagal(monkeypatch, tmp_path, siapkan_database) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    monkeypatch.setattr(quiz, "HANYA_LLM", True)
    import shared.llm as llm_mod

    monkeypatch.setattr(llm_mod, "get_llm", lambda: LLMPalsu(_llm_rusak))

    hasil = _jalankan(exam_tools.mulai_latihan(kategori="numerik", tingkat="sedang", jumlah=3))

    assert hasil["action"] == "llm_gagal"
    assert "Coba lagi" in hasil["error"]
    assert "Coba lagi" in exam_tools.render(hasil)


def test_soal_llm_diminta_paralel_dengan_penalaran_medium(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    llm = LLMPalsu()

    soal, sumber, alasan = _jalankan(quiz.buat_soal_dengan_alasan("numerik", "sulit", 10, llm=llm))

    assert sumber == "llm" and alasan is None
    assert len(soal) == 10
    assert len(llm.permintaan) > 1  # dipecah menjadi beberapa paket
    assert all(p["banyak"] <= quiz.UKURAN_PERMINTAAN for p in llm.permintaan)
    assert {p["penalaran"] for p in llm.permintaan} == {quiz.TINGKAT_PENALARAN_SOAL}
    assert all("BUAT TINGKAT INI" in p["user"] for p in llm.permintaan)


def test_kolam_menyimpan_soal_berlebih_dan_memakainya_lagi(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    llm = LLMPalsu()

    pertama, _, _ = _jalankan(quiz.buat_soal_dengan_alasan("logika", "mudah", 4, llm=llm))
    tersimpan = json.loads((tmp_path / "kolam.json").read_text())["logika|mudah|umum"]
    assert tersimpan, "soal berlebih seharusnya disimpan"

    sebelum = sum(p["banyak"] for p in llm.permintaan)
    kedua, _, _ = _jalankan(quiz.buat_soal_dengan_alasan("logika", "mudah", 4, llm=llm))
    diminta_kedua = sum(p["banyak"] for p in llm.permintaan) - sebelum

    assert diminta_kedua < sebelum  # lebih hemat karena memakai kolam
    assert not {s.pertanyaan for s in pertama} & {s.pertanyaan for s in kedua}


def test_kolam_dipisah_per_konteks_profil(monkeypatch, tmp_path) -> None:
    """Soal bertema bidang lama tidak boleh dipakai setelah profil berganti bidang."""
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    lama = "Bidang minat peserta: Machine learning."
    baru = "Bidang minat peserta: Neuroscience."

    _jalankan(quiz.buat_soal_dengan_alasan("akademik", "sedang", 4, llm=LLMPalsu(), konteks=lama))
    assert quiz.ambil_dari_kolam("akademik", "sedang", 5, set(), baru) == []
    assert quiz.ambil_dari_kolam("akademik", "sedang", 5, set(), lama)


def test_konteks_profil_ikut_dikirim_ke_llm(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    llm = LLMPalsu()
    _jalankan(
        quiz.buat_soal_dengan_alasan(
            "akademik", "sedang", 2, llm=llm, konteks="Bidang minat peserta: Hukum."
        )
    )
    assert all("Hukum" in p["user"] for p in llm.permintaan)


# ── 7. latihan adaptif ─────────────────────────────────────────────
def test_tanpa_riwayat_pembagian_merata(monkeypatch) -> None:
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: {})
    jatah, info = exam_tools.bagi_soal_adaptif(8)
    assert set(jatah.values()) == {2}
    assert info["aktif"] is False


def test_kategori_lemah_mendapat_soal_terbanyak(monkeypatch) -> None:
    performa = {
        "bahasa_inggris": {"benar": 2, "total": 2},
        "numerik": {"benar": 0, "total": 2},
        "logika": {"benar": 1, "total": 2},
        "akademik": {"benar": 2, "total": 2},
    }
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: performa)

    jatah, info = exam_tools.bagi_soal_adaptif(8)

    assert sum(jatah.values()) == 8
    assert all(jatah[k] >= 1 for k in EXAM_CATEGORIES)
    assert max(jatah, key=jatah.get) == "numerik"
    assert jatah["numerik"] > jatah["bahasa_inggris"]
    assert "Numerik" in info["alasan"]


@pytest.mark.parametrize("jumlah", [1, 3, 4, 5, 10, 20])
def test_jumlah_soal_adaptif_selalu_tepat(monkeypatch, jumlah: int) -> None:
    performa = {"numerik": {"benar": 0, "total": 5}}
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: performa)
    jatah, _ = exam_tools.bagi_soal_adaptif(jumlah)
    assert sum(jatah.values()) == jumlah


# ── 8. personalisasi dari profil ───────────────────────────────────
def _profil(**isi) -> SimpleNamespace:
    dasar = dict(
        destination_countries=[],
        field_interest=[],
        major="",
        target_degree="",
        degree="S1",
        english_score=None,
    )
    return SimpleNamespace(**{**dasar, **isi})


def test_profil_luar_negeri_memperbanyak_bahasa_inggris(monkeypatch) -> None:
    monkeypatch.setattr(
        exam_tools.repo,
        "get_student",
        lambda *a, **k: _profil(destination_countries=["Inggris"], field_interest=["Hukum"]),
    )
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: {})

    profil = exam_tools.konteks_profil()
    jatah, info = exam_tools.bagi_soal_adaptif(8, profil)

    assert profil["bonus"]["bahasa_inggris"] > 0
    assert "Hukum" in profil["prompt"]
    assert max(jatah, key=jatah.get) == "bahasa_inggris"
    assert "Inggris" in info["alasan"]


def test_profil_dalam_negeri_tanpa_data_tidak_mengubah_apa_pun(monkeypatch) -> None:
    monkeypatch.setattr(
        exam_tools.repo, "get_student", lambda *a, **k: _profil(destination_countries=["Indonesia"])
    )
    assert exam_tools.konteks_profil() is None


def test_profil_s2_menambah_bobot_akademik(monkeypatch) -> None:
    monkeypatch.setattr(
        exam_tools.repo, "get_student", lambda *a, **k: _profil(target_degree="S2")
    )
    profil = exam_tools.konteks_profil()
    assert profil["bonus"].get("akademik", 0) > 0


# ── 9. model cadangan saat kena batas kuota (HTTP 429) ─────────────
def test_llm_pindah_ke_model_cadangan_saat_429() -> None:
    from langchain_core.messages import AIMessage

    from shared.llm import LLMClient

    klien = LLMClient(
        provider="openai-compatible",
        model="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        api_key="kunci-uji",
    )
    dipanggil: list[str] = []

    class ModelPalsu:
        def __init__(self, nama: str) -> None:
            self.nama = nama

        def bind(self, **_):
            return self

        def invoke(self, _pesan):
            dipanggil.append(self.nama)
            if self.nama == "openai/gpt-oss-120b":
                raise RuntimeError("Error code: 429 - Rate limit reached")
            return AIMessage(content="ok")

    klien._buat_model = lambda nama=None: ModelPalsu(nama or klien.model)

    hasil = _jalankan(klien.complete(system="s", user="u"))

    assert hasil == "ok"
    assert dipanggil == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_waktu_tunggu_429_dibaca_dari_pesan_error() -> None:
    from shared.llm import BATAS_TUNGGU_429, waktu_tunggu_429

    assert waktu_tunggu_429(RuntimeError("Error code: 429 ... try again in 82.5ms.")) == pytest.approx(0.0825)
    assert waktu_tunggu_429(RuntimeError("Error code: 429 ... try again in 9.3s.")) == pytest.approx(9.3)
    assert waktu_tunggu_429(RuntimeError("Error code: 429 rate limit")) > BATAS_TUNGGU_429
    assert waktu_tunggu_429(RuntimeError("Error code: 500")) is None


def test_429_singkat_ditunggu_lalu_berhasil_tanpa_model_cadangan() -> None:
    from langchain_core.messages import AIMessage

    from shared.llm import LLMClient

    klien = LLMClient(
        provider="openai-compatible",
        model="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        api_key="kunci-uji",
    )
    dipanggil: list[str] = []

    class ModelPalsu:
        def __init__(self, nama: str) -> None:
            self.nama = nama

        def bind(self, **_):
            return self

        def invoke(self, _pesan):
            dipanggil.append(self.nama)
            if len(dipanggil) == 1:
                raise RuntimeError("Error code: 429 - Please try again in 50ms.")
            return AIMessage(content="ok")

    klien._buat_model = lambda nama=None: ModelPalsu(nama or klien.model)

    assert _jalankan(klien.complete(system="s", user="u")) == "ok"
    assert dipanggil == ["openai/gpt-oss-120b", "openai/gpt-oss-120b"]


def test_permintaan_llm_dibatasi_yang_berjalan_bersamaan(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(quiz, "_path_kolam", lambda: tmp_path / "kolam.json")
    berjalan = 0
    puncak = 0

    class LLMLambat(LLMPalsu):
        async def complete(self, **kw):
            nonlocal berjalan, puncak
            berjalan += 1
            puncak = max(puncak, berjalan)
            await asyncio.sleep(0.02)
            berjalan -= 1
            return await super().complete(**kw)

    _jalankan(quiz.buat_soal_dengan_alasan("numerik", "sedang", 20, llm=LLMLambat()))
    assert 1 < puncak <= quiz.MAKS_PERMINTAAN_BERSAMAAN


# ── 10. sesi latihan: waktu per tingkat & hapus riwayat ────────────
@pytest.mark.parametrize("tingkat", list(EXAM_LEVELS))
def test_waktu_mengikuti_tingkat(siapkan_database, tingkat: str) -> None:
    hasil = _jalankan(exam_tools.mulai_latihan(kategori="numerik", tingkat=tingkat, jumlah=3))
    assert hasil["batas_detik"] == 3 * EXAM_SECONDS_BY_LEVEL[tingkat]


def test_hapus_satu_riwayat(siapkan_database) -> None:
    sesi = _jalankan(exam_tools.mulai_latihan(kategori="logika", jumlah=2))

    assert exam_tools.hapus_riwayat(sesi["session_id"])["action"] == "deleted"
    assert exam_tools.hapus_riwayat(sesi["session_id"])["action"] == "no_session"


def test_reset_riwayat_lewat_endpoint(client, siapkan_database) -> None:
    client.post("/api/exam/start?kategori=numerik&tingkat=mudah&jumlah=2")

    hasil = client.delete("/api/exam/history").json()

    assert hasil["action"] == "reset"
    assert hasil["deleted"] >= 1
    assert client.get("/api/exam/history").json()["count"] == 0


def test_mulai_latihan_campuran_menyertakan_info_adaptif(siapkan_database) -> None:
    hasil = _jalankan(exam_tools.mulai_latihan(kategori="campuran", jumlah=8))
    assert hasil["adaptif"] is not None
    assert hasil["adaptif"]["alasan"]
    assert sum(hasil["adaptif"]["pembagian"].values()) == 8


# ── 7b. aturan adaptif: terlemah terbanyak, Inggris dijamin dari profil ──
_PROFIL_LUAR_NEGERI = {
    "bonus": {"bahasa_inggris": 1.5},
    "alasan": ["negara tujuanmu di luar negeri (Amerika Serikat)"],
    "bidang": [],
}


def test_kategori_terlemah_mengalahkan_bonus_profil(monkeypatch) -> None:
    performa = {
        "bahasa_inggris": {"benar": 2, "total": 5},
        "numerik": {"benar": 0, "total": 4},
        "logika": {"benar": 0, "total": 8},
        "akademik": {"benar": 0, "total": 3},
    }
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: performa)

    jatah, info = exam_tools.bagi_soal_adaptif(10, _PROFIL_LUAR_NEGERI)

    assert jatah["logika"] == 4  # nilai 0%, data paling banyak -> terlemah
    assert jatah["bahasa_inggris"] == 3  # dijamin karena tujuan luar negeri
    assert max(jatah.values()) == jatah["logika"]
    assert sum(jatah.values()) == 10
    assert info["terlemah"] == "logika"
    assert "Logika paling banyak" in info["alasan"]


def test_inggris_terlemah_mendapat_empat_soal(monkeypatch) -> None:
    performa = {k: {"benar": 4, "total": 5} for k in EXAM_CATEGORIES}
    performa["bahasa_inggris"] = {"benar": 0, "total": 5}
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: performa)

    jatah, _ = exam_tools.bagi_soal_adaptif(10, _PROFIL_LUAR_NEGERI)

    assert jatah == {"bahasa_inggris": 4, "numerik": 2, "logika": 2, "akademik": 2}


def test_pengguna_baru_luar_negeri_inggris_tiga_dari_sepuluh(monkeypatch) -> None:
    monkeypatch.setattr(exam_tools, "performa_per_kategori", lambda *a, **k: {})

    jatah, info = exam_tools.bagi_soal_adaptif(10, _PROFIL_LUAR_NEGERI)

    assert jatah["bahasa_inggris"] == 3
    assert all(v <= 3 for v in jatah.values())
    assert "dijamin 3 soal" in info["alasan"]
