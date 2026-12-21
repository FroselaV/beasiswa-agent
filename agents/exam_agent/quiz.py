"""Bank soal + pembuat soal untuk ujian tertulis seleksi beasiswa.

Soal dihasilkan LLM bila tersedia. Bila tidak (atau balasannya tidak sah), dipakai
BANK_SOAL bawaan supaya fitur tetap berjalan tanpa API key dan tetap bisa diuji.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import threading
from pathlib import Path
from typing import Any

from agents.exam_agent.generator import buat_soal_acak
from shared.constants import EXAM_CATEGORIES, EXAM_LEVELS
from shared.llm import LLMClient
from shared.schemas import ExamQuestion
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Batas tunggu LLM per kategori (detik). Lewat dari ini, soal diambil dari bank
#: supaya pengguna tidak menunggu terlalu lama.
BATAS_DETIK_LLM: float = 40.0

#: Mode hanya-LLM: bila True, soal TIDAK ditambal dari bank soal/generator saat LLM
#: gagal atau kurang (latihan memakai soal LLM yang berhasil dibuat saja). Bank soal
#: tetap dipakai bila LLM belum dikonfigurasi (mis. LLM_PROVIDER=mock).
HANYA_LLM: bool = True

#: Berapa kali agent boleh meminta ulang ke LLM bila soal masih kurang.
PUTARAN_LLM: int = 2

#: Batas total waktu menunggu LLM untuk satu kategori (semua putaran), dan sisa
#: waktu minimal agar putaran berikutnya masih layak dicoba.
BATAS_TOTAL_LLM: float = 60.0
MIN_DETIK_PUTARAN: float = 8.0

#: Banyak soal per satu permintaan ke LLM (permintaan dijalankan paralel).
UKURAN_PERMINTAAN: int = 4

#: Maksimal permintaan ke LLM yang berjalan bersamaan (untuk semua kategori),
#: supaya kuota token per menit penyedia tidak langsung habis.
MAKS_PERMINTAAN_BERSAMAAN: int = 3
_pembatas_per_loop: dict[int, asyncio.Semaphore] = {}


def _pembatas() -> asyncio.Semaphore:
    """Satu pembatas bersama untuk event loop yang sedang berjalan."""
    loop = asyncio.get_running_loop()
    pembatas = _pembatas_per_loop.get(id(loop))
    if pembatas is None:
        _pembatas_per_loop.clear()  # loop lama (mis. dari test) tidak dipakai lagi
        pembatas = _pembatas_per_loop[id(loop)] = asyncio.Semaphore(MAKS_PERMINTAAN_BERSAMAAN)
    return pembatas

#: Tingkat penalaran model gpt-oss (Groq) khusus untuk membuat soal. "low" cepat
#: tetapi sering salah hitung/kunci; "medium" jauh lebih akurat.
TINGKAT_PENALARAN_SOAL: str = "medium"

#: Alasan terakhir LLM tidak dipakai (ditampilkan di UI untuk diagnosis).
alasan_llm_terakhir: str | None = None

HURUF = ("A", "B", "C", "D")

#: Bank soal cadangan. Numerik & logika ditambah soal acak dari generator.py.
BANK_SOAL: dict[str, list[dict[str, Any]]] = {
    "bahasa_inggris": [
        {
            "tingkat": "mudah",
            "pertanyaan": "She ____ to the library every day.",
            "pilihan": {"A": "go", "B": "goes", "C": "going", "D": "gone"},
            "jawaban": "B",
            "pembahasan": "Subjek 'she' orang ketiga tunggal, sehingga kata kerja "
            "mendapat akhiran -s: 'goes'.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "The results of the survey ____ that most students prefer "
            "online classes.",
            "pilihan": {
                "A": "indicates",
                "B": "indicate",
                "C": "indicating",
                "D": "to indicate",
            },
            "jawaban": "B",
            "pembahasan": "Subjek kalimat adalah 'results' (plural), sehingga kata kerja "
            "tidak memakai -s: 'indicate'.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Had the committee approved the proposal, the project ____ "
            "earlier.",
            "pilihan": {
                "A": "would start",
                "B": "would have started",
                "C": "will start",
                "D": "started",
            },
            "jawaban": "B",
            "pembahasan": "Pengandaian tipe 3 (past unreal) memakai 'would have + verb-3'.",
        },
        {
            "tingkat": "mudah",
            "pertanyaan": "They ____ football yesterday afternoon.",
            "pilihan": {"A": "play", "B": "plays", "C": "played", "D": "playing"},
            "jawaban": "C",
            "pembahasan": "Keterangan 'yesterday' menunjukkan simple past, sehingga "
            "kata kerja berbentuk lampau: 'played'.",
        },
        {
            "tingkat": "mudah",
            "pertanyaan": "Choose the correct word: I have lived here ____ 2015.",
            "pilihan": {"A": "for", "B": "since", "C": "during", "D": "at"},
            "jawaban": "B",
            "pembahasan": "'Since' dipakai untuk titik waktu awal (2015); 'for' untuk "
            "lamanya waktu (misalnya for ten years).",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Neither the students nor the teacher ____ aware of the "
            "schedule change.",
            "pilihan": {"A": "were", "B": "are", "C": "was", "D": "have been"},
            "jawaban": "C",
            "pembahasan": "Pada 'neither ... nor', kata kerja mengikuti subjek terdekat "
            "('the teacher', tunggal, lampau): 'was'.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "The word 'reluctant' in 'She was reluctant to leave' is "
            "closest in meaning to ...",
            "pilihan": {"A": "eager", "B": "unwilling", "C": "ready", "D": "proud"},
            "jawaban": "B",
            "pembahasan": "'Reluctant' berarti enggan atau tidak mau, sinonimnya "
            "'unwilling'.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Not only ____ the exam, but she also received a scholarship.",
            "pilihan": {
                "A": "she passed",
                "B": "did she pass",
                "C": "she did pass",
                "D": "passed she",
            },
            "jawaban": "B",
            "pembahasan": "Kalimat yang diawali 'Not only' memakai inversi: auxiliary "
            "sebelum subjek, sehingga 'did she pass'.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "The report, ____ was submitted last week, contains several "
            "errors.",
            "pilihan": {"A": "who", "B": "what", "C": "which", "D": "whom"},
            "jawaban": "C",
            "pembahasan": "Klausa relatif non-defining untuk benda (the report) memakai "
            "'which'; 'that' tidak dipakai setelah koma.",
        },
    ],
    "numerik": [
        {
            "tingkat": "mudah",
            "pertanyaan": "Jika 25% dari 240 adalah x, maka x = ...",
            "pilihan": {"A": "40", "B": "50", "C": "60", "D": "70"},
            "jawaban": "C",
            "pembahasan": "25% x 240 = 0,25 x 240 = 60.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Sebuah barang dijual Rp480.000 dengan keuntungan 20%. "
            "Harga belinya adalah ...",
            "pilihan": {
                "A": "Rp380.000",
                "B": "Rp400.000",
                "C": "Rp420.000",
                "D": "Rp440.000",
            },
            "jawaban": "B",
            "pembahasan": "Harga beli = 480.000 / 1,2 = 400.000.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Rata-rata 5 bilangan adalah 18. Setelah satu bilangan dibuang, "
            "rata-ratanya menjadi 20. Bilangan yang dibuang adalah ...",
            "pilihan": {"A": "8", "B": "10", "C": "12", "D": "14"},
            "jawaban": "B",
            "pembahasan": "Total awal 5 x 18 = 90; total akhir 4 x 20 = 80; "
            "bilangan dibuang = 90 - 80 = 10.",
        },
    ],
    "logika": [
        {
            "tingkat": "mudah",
            "pertanyaan": "Semua mahasiswa wajib mengikuti seminar. Budi adalah mahasiswa. "
            "Kesimpulan yang tepat ...",
            "pilihan": {
                "A": "Budi wajib mengikuti seminar",
                "B": "Budi mungkin mengikuti seminar",
                "C": "Budi tidak wajib mengikuti seminar",
                "D": "Tidak dapat disimpulkan",
            },
            "jawaban": "A",
            "pembahasan": "Silogisme: semua A adalah B, X adalah A, maka X adalah B.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Jika A > B dan B > C, maka pernyataan yang pasti benar ...",
            "pilihan": {
                "A": "A > C",
                "B": "A < C",
                "C": "A = C",
                "D": "Tidak dapat ditentukan",
            },
            "jawaban": "A",
            "pembahasan": "Sifat transitif: A > B > C berarti A > C.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Lanjutkan deret: 3, 6, 11, 18, 27, ...",
            "pilihan": {"A": "36", "B": "38", "C": "40", "D": "42"},
            "jawaban": "B",
            "pembahasan": "Selisih bertambah 2: 3, 5, 7, 9, 11. Maka 27 + 11 = 38.",
        },
    ],
    "akademik": [
        {
            "tingkat": "mudah",
            "pertanyaan": "Langkah pertama dalam metode ilmiah adalah ...",
            "pilihan": {
                "A": "merumuskan hipotesis",
                "B": "mengamati masalah dan merumuskannya",
                "C": "melakukan eksperimen",
                "D": "menarik kesimpulan",
            },
            "jawaban": "B",
            "pembahasan": "Penelitian dimulai dari identifikasi/rumusan masalah, lalu "
            "hipotesis, eksperimen, dan kesimpulan.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Bagian proposal penelitian yang menjelaskan alasan pentingnya "
            "penelitian dilakukan disebut ...",
            "pilihan": {
                "A": "latar belakang",
                "B": "metode penelitian",
                "C": "tinjauan pustaka",
                "D": "jadwal penelitian",
            },
            "jawaban": "A",
            "pembahasan": "Latar belakang memuat konteks, kesenjangan, dan urgensi "
            "penelitian.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Cara paling tepat menghindari plagiarisme dalam tulisan "
            "akademik adalah ...",
            "pilihan": {
                "A": "mengganti beberapa kata tanpa mencantumkan sumber",
                "B": "menyitir sumber dengan benar, termasuk saat memparafrase",
                "C": "menyalin utuh tanpa keterangan",
                "D": "memparafrase tanpa menyebut sumber",
            },
            "jawaban": "B",
            "pembahasan": "Parafrase tetap wajib menyebut sumber; mengganti kata tanpa "
            "sitasi masih termasuk plagiarisme.",
        },
        {
            "tingkat": "mudah",
            "pertanyaan": "Dugaan sementara terhadap rumusan masalah penelitian "
            "disebut ...",
            "pilihan": {
                "A": "hipotesis",
                "B": "variabel",
                "C": "populasi",
                "D": "kesimpulan",
            },
            "jawaban": "A",
            "pembahasan": "Hipotesis adalah jawaban sementara atas rumusan masalah yang "
            "akan diuji melalui penelitian.",
        },
        {
            "tingkat": "mudah",
            "pertanyaan": "Bagian karya tulis yang berisi ringkasan singkat seluruh isi "
            "penelitian disebut ...",
            "pilihan": {
                "A": "pendahuluan",
                "B": "abstrak",
                "C": "lampiran",
                "D": "daftar pustaka",
            },
            "jawaban": "B",
            "pembahasan": "Abstrak meringkas tujuan, metode, hasil, dan kesimpulan "
            "penelitian dalam satu bagian singkat.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Dalam penelitian pengaruh jam belajar terhadap nilai ujian, "
            "'jam belajar' berperan sebagai ...",
            "pilihan": {
                "A": "variabel terikat",
                "B": "variabel bebas",
                "C": "variabel kontrol",
                "D": "sampel",
            },
            "jawaban": "B",
            "pembahasan": "Variabel bebas adalah faktor yang memengaruhi; nilai ujian "
            "yang dipengaruhi adalah variabel terikat.",
        },
        {
            "tingkat": "sedang",
            "pertanyaan": "Data yang dikumpulkan sendiri oleh peneliti langsung dari "
            "responden melalui kuesioner disebut data ...",
            "pilihan": {"A": "sekunder", "B": "primer", "C": "tersier", "D": "historis"},
            "jawaban": "B",
            "pembahasan": "Data primer diperoleh langsung dari sumber pertama; data "
            "sekunder berasal dari pihak lain (laporan, publikasi).",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Peneliti mengambil sampel dengan membagi populasi menjadi "
            "kelompok angkatan, lalu mengambil sampel acak dari tiap angkatan. Teknik "
            "ini disebut ...",
            "pilihan": {
                "A": "simple random sampling",
                "B": "stratified random sampling",
                "C": "purposive sampling",
                "D": "snowball sampling",
            },
            "jawaban": "B",
            "pembahasan": "Populasi dibagi ke strata (angkatan) lalu diambil acak dari "
            "setiap strata: itulah stratified random sampling.",
        },
        {
            "tingkat": "sulit",
            "pertanyaan": "Instrumen yang memberikan hasil konsisten bila pengukuran "
            "diulang pada kondisi yang sama dikatakan memiliki ...",
            "pilihan": {
                "A": "validitas",
                "B": "reliabilitas",
                "C": "objektivitas",
                "D": "generalisasi",
            },
            "jawaban": "B",
            "pembahasan": "Reliabilitas = konsistensi hasil ukur; validitas = ketepatan "
            "instrumen mengukur apa yang seharusnya diukur.",
        },
    ],
}

#: Kriteria tertulis tiap tingkat kesulitan per kategori. Dikirim ke LLM agar
#: arti "mudah/sedang/sulit" selalu sama, tidak ditebak sendiri oleh LLM.
KRITERIA_TINGKAT: dict[str, dict[str, str]] = {
    "numerik": {
        "mudah": "cukup 1 langkah hitung dengan angka bulat sederhana "
        "(contoh: 20% dari 300, rata-rata 3 bilangan).",
        "sedang": "2-3 langkah hitung (contoh: harga setelah diskon lalu ditambah "
        "pajak, mencari bilangan yang hilang dari rata-rata).",
        "sulit": "lebih dari 3 langkah atau menggabungkan dua konsep (contoh: diskon "
        "bertingkat, bunga majemuk, perbandingan kerja dua orang).",
    },
    "logika": {
        "mudah": "pola sederhana dengan satu aturan tetap (contoh: deret +5, "
        "silogisme dua pernyataan).",
        "sedang": "pola dengan aturan yang berubah atau 3 pernyataan yang harus "
        "dihubungkan (contoh: deret selisih bertambah, urutan 3-4 orang).",
        "sulit": "dua pola bergantian atau penalaran bertingkat dengan banyak syarat "
        "(contoh: deret ganda, penjadwalan 5 orang dengan beberapa aturan).",
    },
    "bahasa_inggris": {
        "mudah": "tata bahasa dasar dan kosakata sehari-hari (contoh: simple past, "
        "preposisi waktu).",
        "sedang": "tata bahasa menengah atau kosakata akademik umum (contoh: "
        "subject-verb agreement rumit, sinonim kata akademik).",
        "sulit": "struktur kompleks atau pemahaman bacaan pendek (contoh: inversi, "
        "conditional tipe 3, menyimpulkan maksud paragraf).",
    },
    "akademik": {
        "mudah": "definisi istilah dasar penelitian/penulisan ilmiah (contoh: "
        "hipotesis, abstrak).",
        "sedang": "menerapkan konsep pada contoh kasus (contoh: menentukan variabel "
        "bebas/terikat, jenis data).",
        "sulit": "menganalisis atau membandingkan konsep dalam skenario (contoh: "
        "memilih teknik sampling, membedakan validitas dan reliabilitas).",
    },
}


def kriteria_tingkat(kategori: str, tingkat: str) -> str:
    """Teks kriteria semua tingkat untuk satu kategori, tingkat yang diminta ditandai."""
    aturan = KRITERIA_TINGKAT.get(kategori)
    if not aturan:
        return ""
    baris = [
        f"- {nama.capitalize()}: {isi}" + ("  <-- BUAT TINGKAT INI" if nama == tingkat else "")
        for nama, isi in aturan.items()
    ]
    return (
        "Kriteria tingkat kesulitan (WAJIB diikuti, semua soal harus sesuai "
        f"tingkat {EXAM_LEVELS[tingkat]}):\n" + "\n".join(baris)
    )


#: Instruksi tambahan khusus soal bahasa Inggris.
ATURAN_BAHASA_INGGRIS = (
    "\n\nPENTING: ini soal BAHASA INGGRIS. Tulis pertanyaan, paragraf bacaan (bila "
    "ada), dan keempat pilihan seluruhnya dalam bahasa Inggris. Jangan menulis soal "
    "atau pilihan dalam bahasa Indonesia. Pembahasan boleh bahasa Indonesia."
)

_KATA_INDONESIA = {
    "yang", "dan", "di", "ke", "dari", "adalah", "dengan", "untuk", "tidak", "ini",
    "itu", "pada", "dalam", "akan", "atau", "juga", "karena", "meski", "setelah",
    "berikut", "bacalah", "pilihlah", "apa", "kalimat", "paragraf", "jumlah",
    "menjadi", "sebuah", "tersebut", "kota", "penduduk", "lebih", "bahwa",
}
_KATA_INGGRIS = {
    "the", "a", "an", "is", "are", "was", "were", "of", "to", "in", "and", "which",
    "what", "that", "for", "with", "be", "has", "have", "had", "it", "this", "by",
    "on", "not", "if", "would", "will", "choose", "word", "sentence", "passage",
}


def tampak_bahasa_indonesia(teks: str) -> bool:
    """Perkiraan kasar: True bila teks lebih banyak kata Indonesia daripada Inggris."""
    kata = re.findall(r"[a-zA-Z]+", (teks or "").lower())
    indo = sum(1 for k in kata if k in _KATA_INDONESIA)
    inggris = sum(1 for k in kata if k in _KATA_INGGRIS)
    return indo >= 3 and indo > inggris


# ═══════════════════════════════════════════════════════════════════
# Kolam soal LLM: soal berlebih yang sudah lolos pemeriksaan disimpan dan
# dipakai lebih dulu pada latihan berikutnya, sehingga token Groq lebih hemat.
# ═══════════════════════════════════════════════════════════════════
#: Maksimal soal tersimpan per kombinasi kategori + tingkat.
MAKS_KOLAM: int = 60
_kunci_kolam = threading.Lock()


def _path_kolam() -> Path:
    try:
        from backend.core.config import get_settings

        return get_settings().db_file.parent / "kolam_soal_llm.json"
    except Exception:  # noqa: BLE001 - mis. saat test tanpa konfigurasi
        return Path("storage") / "kolam_soal_llm.json"


def _muat_kolam() -> dict[str, list[dict[str, Any]]]:
    path = _path_kolam()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _simpan_kolam(data: dict[str, list[dict[str, Any]]]) -> None:
    path = _path_kolam()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        logger.warning("Kolam soal tidak bisa disimpan: %s", exc)


def _kunci_kelompok(kategori: str, tingkat: str, konteks: str | None) -> str:
    """Kunci kelompok kolam: kategori + tingkat + sidik konteks profil.

    Soal yang dibuat untuk profil/bidang tertentu hanya dipakai lagi untuk konteks
    yang sama, supaya soal bertema bidang lama tidak muncul setelah profil diubah.
    """
    sidik = hashlib.sha1((konteks or "").encode("utf-8")).hexdigest()[:10] if konteks else "umum"
    return f"{kategori}|{tingkat}|{sidik}"


def ambil_dari_kolam(
    kategori: str,
    tingkat: str,
    jumlah: int,
    terpakai: set[str],
    konteks: str | None = None,
) -> list[ExamQuestion]:
    """Ambil (dan keluarkan) soal tersimpan yang belum dipakai di sesi ini."""
    if jumlah <= 0:
        return []
    kunci = _kunci_kelompok(kategori, tingkat, konteks)
    hasil: list[ExamQuestion] = []
    with _kunci_kolam:
        data = _muat_kolam()
        sisa: list[dict[str, Any]] = []
        for item in data.get(kunci, []):
            if len(hasil) >= jumlah:
                sisa.append(item)
                continue
            soal = validasi_soal(item, kategori, tingkat)
            if soal is None or _kunci_soal(soal.pertanyaan) in terpakai:
                continue  # rusak atau kembar: dibuang dari kolam
            terpakai.add(_kunci_soal(soal.pertanyaan))
            hasil.append(soal)
        if hasil or len(sisa) != len(data.get(kunci, [])):
            data[kunci] = sisa
            _simpan_kolam(data)
    return hasil


def tambah_ke_kolam(
    kategori: str,
    tingkat: str,
    items: list[dict[str, Any]],
    konteks: str | None = None,
) -> None:
    """Simpan soal LLM berlebih (sudah lolos pemeriksaan) untuk dipakai nanti."""
    if not items:
        return
    kunci = _kunci_kelompok(kategori, tingkat, konteks)
    with _kunci_kolam:
        data = _muat_kolam()
        daftar = data.get(kunci, [])
        ada = {_kunci_soal(str(i.get("pertanyaan", ""))) for i in daftar}
        for item in items:
            k = _kunci_soal(str(item.get("pertanyaan", "")))
            if k and k not in ada:
                daftar.append(item)
                ada.add(k)
        data[kunci] = daftar[-MAKS_KOLAM:]
        _simpan_kolam(data)


# ── Acak posisi jawaban ─────────────────────────────────────────────
#: Rujukan huruf pilihan di pembahasan: "(A)", "Jawaban: B", "pilih C", "→ D".
_RE_RUJUKAN_HURUF = re.compile(
    r"(?P<p1>\()(?P<l1>[A-D])(?=\))"
    r"|(?P<p2>\b(?i:jawaban(?:nya)?|pilih(?:an)?|opsi|kunci)\s*(?i:yang\s+benar\s*)?"
    r"(?i:adalah|:|=|->|→)?\s*)(?P<l2>[A-D])\b"
    r"|(?P<p3>(?:->|→|=>)\s*)(?P<l3>[A-D])\b"
)


def acak_pilihan(soal: ExamQuestion, acak: random.Random | None = None) -> ExamQuestion:
    """Acak urutan pilihan A-D dan sesuaikan kunci serta huruf di pembahasan.

    LLM cenderung menaruh jawaban benar di posisi tertentu (sering B/C). Setelah
    diacak, posisi jawaban benar tersebar merata sehingga tidak bisa ditebak.
    """
    acak = acak or random.Random()
    huruf = ["A", "B", "C", "D"]
    if set(soal.pilihan) != set(huruf) or soal.jawaban not in huruf:
        return soal
    asal = huruf[:]
    acak.shuffle(asal)  # posisi baru huruf[i] berisi pilihan lama asal[i]
    peta = {lama: baru for baru, lama in zip(huruf, asal, strict=True)}

    def _ganti(m: re.Match[str]) -> str:
        for no in ("1", "2", "3"):
            if m.group(f"l{no}"):
                return m.group(f"p{no}") + peta[m.group(f"l{no}")]
        return m.group(0)

    return soal.model_copy(
        update={
            "pilihan": {baru: soal.pilihan[lama] for baru, lama in zip(huruf, asal, strict=True)},
            "jawaban": peta[soal.jawaban],
            "pembahasan": _RE_RUJUKAN_HURUF.sub(_ganti, soal.pembahasan or ""),
        }
    )


SISTEM = """Kamu menyusun soal pilihan ganda untuk latihan ujian tertulis seleksi beasiswa.

Balas HANYA JSON array valid, tanpa penjelasan lain:
[
  {
    "kategori": "bahasa_inggris" | "numerik" | "logika" | "akademik",
    "tingkat": "mudah" | "sedang" | "sulit",
    "pertanyaan": "teks soal",
    "pilihan": {"A": "...", "B": "...", "C": "...", "D": "..."},
    "jawaban": "A" | "B" | "C" | "D",
    "pembahasan": "penjelasan singkat mengapa jawaban itu benar"
  }
]

Aturan:
- Setiap soal punya tepat 4 pilihan (A-D) dan satu jawaban benar.
- Soal harus bisa diselesaikan tanpa kalkulator rumit.
- Soal kategori numerik, logika, dan akademik ditulis dalam bahasa Indonesia.
- Soal kategori bahasa_inggris: pertanyaan, paragraf bacaan, dan SEMUA pilihan
  WAJIB dalam bahasa Inggris (hanya pembahasan yang boleh bahasa Indonesia).
- Pembahasan maksimal 2 kalimat, menjelaskan CARA mendapat jawaban.
- Untuk soal hitungan: hitung dulu dengan teliti, pastikan hasil akhirnya PERSIS
  sama dengan isi salah satu pilihan, dan "jawaban" menunjuk pilihan itu.
- Akhiri pembahasan dengan "Jawaban: X" (X = huruf yang sama dengan field "jawaban").
"""


def _kunci_soal(pertanyaan: str) -> str:
    """Kunci pembanding agar soal yang sama tidak muncul dua kali."""
    return normalize(pertanyaan)


def soal_dari_bank(
    kategori: str,
    tingkat: str,
    jumlah: int,
    hindari: set[str] | None = None,
) -> list[ExamQuestion]:
    """Ambil soal dari bank cadangan.

    Soal yang tingkatnya cocok didahulukan, lalu soal tingkat lain di kategori yang
    sama. Soal di ``hindari`` (sudah terpakai) dilewati. Soal baru diulang hanya
    bila bank memang sudah habis.
    """
    acak = random.Random()
    hindari = hindari or set()
    kandidat = BANK_SOAL.get(kategori) or [
        soal for daftar in BANK_SOAL.values() for soal in daftar
    ]

    utama = [soal for soal in kandidat if soal["tingkat"] == tingkat]
    lain = [soal for soal in kandidat if soal["tingkat"] != tingkat]
    acak.shuffle(utama)
    acak.shuffle(lain)

    def _belum(daftar: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [s for s in daftar if _kunci_soal(s["pertanyaan"]) not in hindari]

    utama_baru, lain_baru = _belum(utama), _belum(lain)
    jumlah = max(1, int(jumlah))

    # Soal numerik/logika acak (angka berbeda tiap kali, tingkat sesuai pilihan)
    # untuk menambal kekurangan, supaya soal tidak berulang walau bank habis.
    acakan: list[dict[str, Any]] = []
    terpakai_baru = set(hindari) | {
        _kunci_soal(s["pertanyaan"]) for s in utama_baru + lain_baru
    }
    percobaan = 0
    while len(utama_baru) + len(acakan) < jumlah and percobaan < jumlah * 10:
        percobaan += 1
        soal = buat_soal_acak(kategori, tingkat, acak)
        if soal is None:
            break  # kategori tanpa generator (bahasa Inggris/akademik)
        kunci = _kunci_soal(soal["pertanyaan"])
        if kunci in terpakai_baru:
            continue
        terpakai_baru.add(kunci)
        acakan.append(soal)

    # Urutan: bank tingkat sama -> soal acak tingkat sama -> bank tingkat lain ->
    # (bila masih kurang) ulangi bank dari awal.
    belum_terpakai = [*utama_baru, *acakan, *lain_baru]
    semua = [*utama, *lain]
    urutan = belum_terpakai + [s for s in semua if s not in belum_terpakai]
    hasil: list[ExamQuestion] = []
    for index in range(jumlah):
        sumber = urutan[index % len(urutan)]
        hasil.append(
            ExamQuestion(
                id=f"q-{index + 1}",
                kategori=kategori,
                tingkat=sumber["tingkat"],
                pertanyaan=sumber["pertanyaan"],
                pilihan=dict(sumber["pilihan"]),
                jawaban=sumber["jawaban"],
                pembahasan=sumber["pembahasan"],
            )
        )
    return hasil


# ── Pemeriksa konsistensi kunci jawaban ─────────────────────────────
_RE_HURUF_DISEBUT = re.compile(
    # Kata kunci tidak peka huruf besar/kecil; huruf pilihan harus kapital A-D.
    r"\(([A-D])\)"
    r"|\b(?i:jawaban(?:nya)?|pilih|kunci)\s*(?i:yang\s+benar\s*)?"
    r"(?i:adalah|:|=|->|→)?\s*([A-D])\b"
    r"|(?:->|→|=>)\s*([A-D])\b"
)
#: Tanda LLM sendiri mengakui soalnya bermasalah.
_RE_SOAL_BERMASALAH = re.compile(
    r"tidak ada (?:pilihan|opsi|jawaban)|soal (?:ini )?(?:salah|keliru|tidak tepat|tidak konsisten)"
    r"|tidak konsisten|hitung ulang|ternyata|paling dekat|pilihan terdekat",
    re.IGNORECASE,
)
_RE_ANGKA = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")


def _ke_angka(teks: str) -> float | None:
    """'Rp11.576.250' -> 11576250; '502,4' -> 502.4; '75' -> 75."""
    cocok = _RE_ANGKA.findall(teks)
    if len(cocok) != 1:
        return None
    angka = cocok[0]
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", angka):
        angka = angka.replace(".", "")
    try:
        return float(angka.replace(",", "."))
    except ValueError:
        return None


def jawaban_konsisten(pilihan: dict[str, str], jawaban: str, pembahasan: str) -> bool:
    """Cek apakah kunci jawaban cocok dengan pembahasan buatan LLM sendiri.

    LLM kadang menghitung benar di pembahasan tetapi menulis huruf kunci yang
    salah. Soal seperti itu dibuang agar jawaban benar tidak dinilai salah.
    """
    # 0) Pilihan harus berbeda semua, dan pembahasan tidak boleh mengakui soalnya rusak.
    if len({normalize(v) for v in pilihan.values()}) < len(pilihan):
        return False
    if _RE_SOAL_BERMASALAH.search(pembahasan or ""):
        return False

    # 1) Huruf yang disebut di pembahasan, misal "(A)", "pilih B", "Jawaban: C".
    #    Huruf disebut hanya dari bagian akhir kalimat terakhir agar penjelasan
    #    tentang pilihan lain ("pilihan A salah karena ...") tidak mengecoh.
    disebut = [
        (a or b or c).upper() for a, b, c in _RE_HURUF_DISEBUT.findall(pembahasan or "")
    ]
    if disebut and disebut[-1] != jawaban:
        return False

    # 2) Angka hasil akhir di pembahasan dibandingkan dengan isi pilihan.
    nilai_pilihan = {huruf: _ke_angka(isi) for huruf, isi in pilihan.items()}
    if all(v is not None for v in nilai_pilihan.values()):
        angka_pembahasan = _RE_ANGKA.findall(pembahasan or "")
        if angka_pembahasan:
            akhir = _ke_angka(angka_pembahasan[-1])
            if akhir is not None:
                sama = [h for h, v in nilai_pilihan.items() if abs(v - akhir) < 1e-6]
                # Angka terakhir pembahasan = isi pilihan lain -> kunci salah.
                if len(sama) == 1 and sama[0] != jawaban:
                    return False
            # Nilai pilihan yang muncul di pembahasan: bila ada, kunci harus termasuk.
            angka_semua = [_ke_angka(a) for a in angka_pembahasan]
            muncul = {
                h
                for h, v in nilai_pilihan.items()
                if any(a is not None and abs(a - v) < 1e-6 for a in angka_semua)
            }
            if muncul and jawaban not in muncul:
                return False
    return True


def validasi_soal(data: Any, kategori: str, tingkat: str) -> ExamQuestion | None:
    """Saring satu soal hasil LLM sebelum dipakai."""
    if not isinstance(data, dict):
        return None

    pertanyaan = " ".join(str(data.get("pertanyaan") or "").split())
    if len(pertanyaan) < 10:
        return None

    pilihan_mentah = data.get("pilihan")
    if not isinstance(pilihan_mentah, dict):
        return None

    pilihan = {
        huruf: " ".join(str(pilihan_mentah.get(huruf) or "").split()) for huruf in HURUF
    }
    if any(not isi for isi in pilihan.values()):
        return None

    jawaban = str(data.get("jawaban") or "").strip().upper()
    if jawaban not in HURUF:
        return None

    # Kategori selalu mengikuti permintaan, bukan label yang ditulis LLM.
    kategori_hasil = kategori

    # Tingkat selalu mengikuti pilihan pengguna, bukan label yang ditulis LLM.
    tingkat_hasil = tingkat

    pembahasan = " ".join(str(data.get("pembahasan") or "").split())
    if kategori_hasil == "bahasa_inggris" and tampak_bahasa_indonesia(
        pertanyaan + " " + " ".join(pilihan.values())
    ):
        logger.warning("Soal bahasa Inggris dibuang: ditulis dalam bahasa Indonesia (%s)", pertanyaan[:60])
        return None
    if not jawaban_konsisten(pilihan, jawaban, pembahasan):
        logger.warning(
            "Soal LLM dibuang: kunci %s tidak cocok dengan pembahasan (%s)",
            jawaban,
            pertanyaan[:60],
        )
        return None

    return ExamQuestion(
        id="",
        kategori=kategori_hasil,
        tingkat=tingkat_hasil,
        pertanyaan=pertanyaan[:600],
        pilihan=pilihan,
        jawaban=jawaban,
        pembahasan=pembahasan[:400],
    )


def _ambil_json_array(teks: str) -> list[Any] | None:
    """Ambil daftar soal dari balasan LLM.

    Coba baca sebagai JSON array utuh dulu. Bila gagal (mis. balasan terpotong,
    ada koma berlebih, atau satu soal formatnya rusak), selamatkan setiap objek
    soal yang masih utuh satu per satu, jadi satu kesalahan kecil tidak membuat
    seluruh balasan terbuang.
    """
    isi = (teks or "").strip()
    awal, akhir = isi.find("["), isi.rfind("]")
    if awal >= 0 and akhir > awal:
        try:
            data = json.loads(isi[awal : akhir + 1])
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

    pembaca = json.JSONDecoder()
    hasil: list[Any] = []
    posisi = isi.find("{")
    while posisi >= 0:
        try:
            objek, selesai = pembaca.raw_decode(isi, posisi)
        except json.JSONDecodeError:
            posisi = isi.find("{", posisi + 1)
            continue
        if isinstance(objek, dict) and "pertanyaan" in objek:
            hasil.append(objek)
            posisi = isi.find("{", selesai)
        else:
            posisi = isi.find("{", posisi + 1)
    return hasil or None


async def buat_soal(
    kategori: str,
    tingkat: str,
    jumlah: int,
    *,
    llm: LLMClient | None = None,
    hindari: set[str] | None = None,
) -> tuple[list[ExamQuestion], str]:
    """Buat soal latihan. Kembalikan (soal, sumber): 'llm', 'llm+bank', atau 'bank'."""
    global alasan_llm_terakhir

    soal, sumber, alasan_llm_terakhir = await buat_soal_dengan_alasan(
        kategori, tingkat, jumlah, llm=llm, hindari=hindari
    )
    return soal, sumber


async def buat_soal_dengan_alasan(
    kategori: str,
    tingkat: str,
    jumlah: int,
    *,
    llm: LLMClient | None = None,
    hindari: set[str] | None = None,
    konteks: str | None = None,
) -> tuple[list[ExamQuestion], str, str | None]:
    """Sama seperti buat_soal, ditambah alasan bila LLM tidak dipakai (atau None)."""
    from shared.llm import get_llm

    kategori = kategori if kategori in EXAM_CATEGORIES else "bahasa_inggris"
    tingkat = tingkat if tingkat in EXAM_LEVELS else "sedang"
    jumlah = max(1, min(int(jumlah), 20))

    klien = llm or get_llm()
    hasil: list[ExamQuestion] = []
    alasan: str | None = None
    if not klien.is_configured:
        alasan = "LLM belum dikonfigurasi (cek LLM_PROVIDER/LLM_API_KEY di .env)"
    # Kunci soal yang sudah terpakai (dari pemanggil + yang dibuat di sini).
    terpakai: set[str] = set(hindari or set())

    if klien.is_configured:
        # Pakai dulu soal LLM tersimpan dari latihan sebelumnya (hemat token).
        hasil.extend(ambil_dari_kolam(kategori, tingkat, jumlah, terpakai, konteks))

    dibuang = 0
    if klien.is_configured and len(hasil) < jumlah:
        label = EXAM_CATEGORIES[kategori]
        mulai = asyncio.get_running_loop().time()

        async def _minta(banyak: int, urutan: int) -> str:
            balasan = await _minta_sekali(banyak, urutan, TINGKAT_PENALARAN_SOAL)
            if not (balasan or "").strip():
                # Model penalaran kadang membalas kosong; coba sekali lagi lebih ringan.
                logger.warning("Balasan LLM kosong; mencoba ulang dengan penalaran 'low'.")
                balasan = await _minta_sekali(banyak, urutan, "low")
            return balasan

        async def _minta_sekali(banyak: int, urutan: int, penalaran: str) -> str:
            return await klien.complete(
                system=SISTEM,
                user=(
                    f"Buat {banyak} soal BERBEDA kategori {label} ({kategori}) "
                    f"tingkat {EXAM_LEVELS[tingkat]}. Setiap soal harus membahas "
                    "topik yang berbeda; jangan ada soal yang mirip satu sama lain. "
                    f"(Paket variasi #{urutan + 1}: pilih topik yang tidak umum.)\n\n"
                    + kriteria_tingkat(kategori, tingkat)
                    + (ATURAN_BAHASA_INGGRIS if kategori == "bahasa_inggris" else "")
                    + (f"\n\nKonteks peserta:\n{konteks}" if konteks else "")
                ),
                temperature=0.9,
                reasoning_effort=penalaran,
            )

        async def _minta_terbatas(banyak: int, urutan: int) -> str:
            # Antre bila sudah ada MAKS_PERMINTAAN_BERSAMAAN permintaan berjalan.
            async with _pembatas():
                return await _minta(banyak, urutan)

        # Beberapa putaran: bila soal masih kurang (dibuang pemeriksa, balasan rusak,
        # atau kena batas kuota), minta ulang kekurangannya sebelum menyerah.
        nomor_paket = 0
        for putaran in range(1, PUTARAN_LLM + 1):
            perlu = jumlah - len(hasil)
            sisa_waktu = BATAS_TOTAL_LLM - (asyncio.get_running_loop().time() - mulai)
            if perlu <= 0 or sisa_waktu < MIN_DETIK_PUTARAN:
                break
            if putaran > 1:
                logger.info("Soal LLM %s masih kurang %d; meminta ulang (putaran %d).", kategori, perlu, putaran)
            # Minta sedikit lebih banyak (sebagian soal bisa dibuang pemeriksa), dipecah
            # menjadi beberapa permintaan kecil yang dijalankan BERSAMAAN supaya cepat.
            diminta = min(perlu + max(1, perlu // 3), 24)
            bagian = [UKURAN_PERMINTAAN] * (diminta // UKURAN_PERMINTAAN)
            if diminta % UKURAN_PERMINTAAN:
                bagian.append(diminta % UKURAN_PERMINTAAN)
            urutan_paket = list(range(nomor_paket, nomor_paket + len(bagian)))
            nomor_paket += len(bagian)

            try:
                balasan_semua = await asyncio.wait_for(
                    asyncio.gather(
                        *(_minta_terbatas(n, i) for i, n in zip(urutan_paket, bagian, strict=True)),
                        return_exceptions=True,
                    ),
                    timeout=min(BATAS_DETIK_LLM, sisa_waktu),
                )
            except TimeoutError:
                balasan_semua = []
                alasan = f"LLM terlalu lama (lebih dari {BATAS_DETIK_LLM:g} detik)"
                logger.warning("LLM melewati batas waktu pada putaran %d.", putaran)

            berlebih: list[dict[str, Any]] = []
            for jawaban in balasan_semua:
                if isinstance(jawaban, BaseException):
                    alasan = str(jawaban)[:300]
                    logger.warning("Gagal membuat soal via LLM: %s", jawaban)
                    continue
                daftar = _ambil_json_array(jawaban)
                if daftar is None:
                    alasan = (
                        f"balasan LLM bukan JSON ({len(jawaban or '')} karakter): "
                        f"{(jawaban or '(kosong)')[:120]!r}"
                    )
                    logger.warning(
                        "Balasan LLM bukan JSON array (panjang %d karakter). Awal balasan: %r",
                        len(jawaban or ""),
                        (jawaban or "")[:300],
                    )
                    continue
                for item in daftar:
                    soal = validasi_soal(item, kategori, tingkat)
                    if soal is None:
                        dibuang += 1
                        continue
                    kunci = _kunci_soal(soal.pertanyaan)
                    if kunci in terpakai:
                        continue  # soal kembar dari LLM dibuang
                    terpakai.add(kunci)
                    if len(hasil) < jumlah:
                        hasil.append(soal)
                    elif isinstance(item, dict):
                        berlebih.append(item)  # disimpan untuk latihan berikutnya
            tambah_ke_kolam(kategori, tingkat, berlebih, konteks)

        logger.info(
            "Soal LLM %s/%s: %d dipakai, %d dibuang pemeriksa (diminta %d).",
            kategori, tingkat, len(hasil), dibuang, jumlah,
        )
        if len(hasil) < jumlah and alasan is None and dibuang:
            alasan = f"{dibuang} soal dari LLM dibuang karena kunci/pembahasannya tidak sesuai"

    sumber = "llm"
    if len(hasil) < jumlah and klien.is_configured and HANYA_LLM:
        # Mode hanya-LLM: tidak ditambal bank soal. Latihan memakai soal yang ada.
        sumber = "llm" if hasil else "gagal"
        alasan = f"hanya {len(hasil)} dari {jumlah} soal berhasil dibuat LLM" + (
            f" ({alasan})" if alasan else ""
        )
    elif len(hasil) < jumlah:
        sumber = "llm+bank" if hasil else "bank"
        if alasan is None and klien.is_configured:
            alasan = "soal dari LLM tidak lolos validasi format"
        hasil.extend(
            soal_dari_bank(kategori, tingkat, jumlah - len(hasil), hindari=terpakai)
        )

    # Posisi jawaban benar diacak supaya tidak bisa ditebak dari polanya.
    hasil = [acak_pilihan(soal) for soal in hasil]
    for index, soal in enumerate(hasil, start=1):
        soal.id = f"q-{index}"
    return hasil[:jumlah], sumber, alasan
