"""Tool Agent 4 — Persiapan Ujian Beasiswa.

Alur bisnis:
    mulai_latihan()     -> soal dibuat (LLM + bank cadangan), sesi disimpan
    kumpulkan_jawaban() -> dinilai otomatis, pembahasan dibuka, materi lemah
                           diidentifikasi, rekomendasi belajar diberikan
    riwayat_latihan()   -> progres skor sebelumnya
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any

from agents.exam_agent import quiz as _quiz
from backend.db import repositories as repo
from shared.constants import (
    EXAM_CATEGORIES,
    EXAM_DEFAULT_QUESTIONS,
    EXAM_LEVELS,
    EXAM_SECONDS_BY_LEVEL,
    EXAM_SECONDS_PER_QUESTION,
)
from shared.schemas import ExamQuestion, ExamSession
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import normalize

#: Saran materi belajar untuk tiap kategori yang masih lemah.
MATERI_SARAN: dict[str, str] = {
    "bahasa_inggris": (
        "Perkuat grammar (subject-verb agreement, tenses, conditional) dan latihan "
        "reading comprehension."
    ),
    "numerik": (
        "Latih aritmetika dasar, persentase, rata-rata, perbandingan, dan soal cerita."
    ),
    "logika": (
        "Latih silogisme, penalaran deret angka, analogi, dan penarikan kesimpulan."
    ),
    "akademik": (
        "Pelajari metode ilmiah, struktur proposal penelitian, dan etika sitasi."
    ),
}


def _label_kategori(kunci: str) -> str:
    return EXAM_CATEGORIES.get(kunci, kunci)


def _ringkas_soal(soal: ExamQuestion) -> dict[str, Any]:
    """Soal tanpa kunci jawaban (dikirim ke klien sebelum dinilai)."""
    return {
        "id": soal.id,
        "kategori": soal.kategori,
        "label_kategori": _label_kategori(soal.kategori),
        "tingkat": soal.tingkat,
        "pertanyaan": soal.pertanyaan,
        "pilihan": soal.pilihan,
    }


# ═══════════════════════════════════════════════════════════════════
# Latihan adaptif: amati hasil sebelumnya -> putuskan pembagian -> buat soal
# ═══════════════════════════════════════════════════════════════════
#: Banyak latihan terakhir (yang sudah dinilai) yang dipakai sebagai dasar.
SESI_DASAR_ADAPTIF: int = 3
#: Minimal soal terjawab sebelum pembagian adaptif dipakai.
MIN_SOAL_ADAPTIF: int = 4


def performa_per_kategori(batas_sesi: int = SESI_DASAR_ADAPTIF) -> dict[str, dict[str, int]]:
    """Hitung benar/total per kategori dari beberapa latihan terakhir yang sudah dinilai.

    Hanya soal yang benar-benar dijawab yang dihitung; soal kosong diabaikan.
    """
    hasil: dict[str, dict[str, int]] = {}
    sesi_dipakai = 0
    for item in repo.list_exam_sessions(limit=20):
        if sesi_dipakai >= batas_sesi:
            break
        if not item.get("selesai_at"):
            continue  # belum dikumpulkan
        sesi = repo.get_exam_session(item["id"])
        if sesi is None or not sesi.rincian:
            continue
        terjawab = [b for b in sesi.rincian if b.get("jawaban_user")]
        if not terjawab:
            continue  # dikumpulkan tanpa menjawab (mis. waktu habis): bukan bukti lemah
        sesi_dipakai += 1
        for baris in terjawab:
            kat = baris.get("kategori")
            if kat not in EXAM_CATEGORIES:
                continue
            data = hasil.setdefault(kat, {"benar": 0, "total": 0})
            data["total"] += 1
            data["benar"] += 1 if baris.get("benar") else 0
    return hasil


#: Skor bahasa Inggris (kolom TOEFL ITP di profil) di bawah angka ini dianggap
#: masih perlu dilatih. Ini parameter desain aplikasi, BUKAN syarat beasiswa tertentu.
AMBANG_SKOR_INGGRIS: int = 550


def konteks_profil() -> dict[str, Any] | None:
    """Baca profil mahasiswa terakhir dan ubah menjadi arahan latihan.

    Mengembalikan bonus bobot per kategori, alasan yang bisa ditampilkan, dan
    teks konteks untuk prompt LLM. None bila profil belum diisi.
    """
    try:
        profil = repo.get_student()
    except Exception:  # noqa: BLE001 - profil opsional; latihan tetap jalan
        return None
    if profil is None:
        return None

    negara = [n for n in (profil.destination_countries or []) if n]
    luar_negeri = [n for n in negara if normalize(n) != "indonesia"]
    bidang = [b for b in (profil.field_interest or []) if b]
    if profil.major:
        bidang = bidang or [profil.major]
    jenjang = (profil.target_degree or profil.degree or "").upper()
    skor = profil.english_score

    bonus: dict[str, float] = {}
    alasan: list[str] = []
    if luar_negeri:
        bonus["bahasa_inggris"] = bonus.get("bahasa_inggris", 0) + 1.0
        alasan.append(f"negara tujuanmu di luar negeri ({', '.join(luar_negeri)})")
        if skor is None:
            bonus["bahasa_inggris"] += 0.5
            alasan.append("skor bahasa Inggris di profil belum diisi")
        elif skor < AMBANG_SKOR_INGGRIS:
            bonus["bahasa_inggris"] += 0.5
            alasan.append(f"skor bahasa Inggris di profil {skor} masih bisa ditingkatkan")
    if jenjang in {"S2", "S3"}:
        bonus["akademik"] = bonus.get("akademik", 0) + 0.5
        alasan.append(f"jenjang yang dicari {jenjang} menuntut kemampuan akademik/penelitian")

    baris_prompt: list[str] = []
    if luar_negeri:
        baris_prompt.append(
            f"Peserta berencana studi ke luar negeri ({', '.join(luar_negeri)}): untuk soal "
            "bahasa Inggris gunakan gaya tes kemampuan bahasa Inggris akademik "
            "(structure, vocabulary akademik, reading passage pendek)."
        )
    if bidang:
        baris_prompt.append(
            f"Bidang minat peserta: {', '.join(bidang)}. Bila cocok, gunakan topik dari "
            "bidang ini untuk paragraf bacaan dan soal kemampuan akademik."
        )
    if jenjang in {"S2", "S3"}:
        baris_prompt.append(
            f"Peserta mencari beasiswa jenjang {jenjang}: soal akademik boleh menekankan "
            "metodologi penelitian."
        )

    if not (bonus or baris_prompt):
        return None
    return {
        "bonus": bonus,
        "alasan": alasan,
        "bidang": bidang,
        "prompt": "\n".join(baris_prompt),
    }


#: Porsi minimal soal untuk kategori terlemah (dibulatkan ke atas): 10 soal -> 4.
PORSI_TERLEMAH: float = 0.4
#: Porsi minimal bahasa Inggris bila profil menuju luar negeri: 10 soal -> 3.
PORSI_INGGRIS_PROFIL: float = 0.3


def _bulat_atas(nilai: float) -> int:
    return int(-(-round(nilai, 6) // 1))


def kategori_terlemah(performa: dict[str, dict[str, int]]) -> str | None:
    """Kategori dengan persentase benar terendah; bila seri, yang datanya paling banyak."""
    urutan = list(EXAM_CATEGORIES)
    kandidat = [k for k in urutan if performa.get(k, {}).get("total")]
    if not kandidat:
        return None
    return min(
        kandidat,
        key=lambda k: (
            performa[k]["benar"] / performa[k]["total"],
            -performa[k]["total"],
            urutan.index(k),
        ),
    )


def bagi_soal_adaptif(
    jumlah: int, profil: dict[str, Any] | None = None
) -> tuple[dict[str, int], dict[str, Any]]:
    """Bagi soal campuran ke 4 kategori berdasarkan hasil latihan dan profil.

    Aturan (urut prioritas):
    1. Setiap kategori minimal 1 soal (bila jumlah soal cukup).
    2. Kategori dengan nilai terendah di latihan sebelumnya mendapat soal paling
       banyak (40% dari jumlah soal, dibulatkan ke atas; 10 soal -> 4).
    3. Bila profil menuju luar negeri, bahasa Inggris dijamin 30% (10 soal -> 3).
    4. Sisa soal dibagi ke kategori lain menurut bobot 1 + 2 x tingkat salah
       (+ bonus profil, mis. jenjang S2/S3 untuk akademik).
    """
    kategori = list(EXAM_CATEGORIES)
    performa = performa_per_kategori()
    ada_riwayat = sum(d["total"] for d in performa.values()) >= MIN_SOAL_ADAPTIF
    bonus = (profil or {}).get("bonus") or {}

    if not ada_riwayat and not bonus:
        jatah = {k: 0 for k in kategori}
        for i in range(jumlah):
            jatah[kategori[i % len(kategori)]] += 1
        info = {
            "aktif": False,
            "pembagian": {k: v for k, v in jatah.items() if v},
            "alasan": "Pembagian soal merata karena belum ada cukup riwayat latihan "
            "yang dinilai.",
        }
        if profil and profil.get("bidang"):
            info["alasan"] += f" Topik soal disesuaikan dengan bidang {', '.join(profil['bidang'])}."
        return {k: v for k, v in jatah.items() if v}, info

    def tingkat_salah(k: str) -> float:
        d = performa.get(k)
        return 1 - d["benar"] / d["total"] if d and d["total"] else 0.5

    bobot = {
        k: (1 + 2 * tingkat_salah(k) if ada_riwayat else 1.0) + bonus.get(k, 0.0)
        for k in kategori
    }
    terlemah = kategori_terlemah(performa) if ada_riwayat else None
    inggris_dijamin = bonus.get("bahasa_inggris", 0) > 0 and terlemah != "bahasa_inggris"

    jatah = {k: 0 for k in kategori}
    sisa = jumlah
    if jumlah >= len(kategori):
        for k in kategori:
            jatah[k] = 1
        sisa -= len(kategori)

    def isi_sampai(k: str, target: int) -> None:
        nonlocal sisa
        tambah = max(0, min(target - jatah[k], sisa))
        jatah[k] += tambah
        sisa -= tambah

    if terlemah:
        isi_sampai(terlemah, _bulat_atas(PORSI_TERLEMAH * jumlah))
    if inggris_dijamin:
        isi_sampai("bahasa_inggris", _bulat_atas(PORSI_INGGRIS_PROFIL * jumlah))

    # Sisa soal untuk kategori lain (bukan terlemah / Inggris yang sudah dijamin),
    # agar kategori terlemah tetap yang terbanyak.
    kelompok = [k for k in kategori if k != terlemah and not (inggris_dijamin and k == "bahasa_inggris")]
    kelompok = kelompok or kategori
    tambahan = {k: 0 for k in kelompok}
    for _ in range(sisa):
        pilih = max(
            kelompok,
            key=lambda k: (
                bobot[k] / (tambahan[k] + 1),
                performa.get(k, {}).get("total", 0),
                -kategori.index(k),
            ),
        )
        tambahan[pilih] += 1
    for k in kelompok:
        jatah[k] += tambahan[k]

    alasan_bagian: list[str] = []
    if terlemah:
        d = performa[terlemah]
        alasan_bagian.append(
            f"Soal {EXAM_CATEGORIES[terlemah]} paling banyak ({jatah[terlemah]} soal) karena "
            f"nilainya paling rendah (benar {d['benar']}/{d['total']})."
        )
    alasan_inggris = [
        a for a in (profil or {}).get("alasan", []) if "Inggris" in a or "negara" in a
    ]
    if inggris_dijamin and jatah["bahasa_inggris"] > 1 and alasan_inggris:
        alasan_bagian.append(
            f"Bahasa Inggris dijamin {jatah['bahasa_inggris']} soal karena "
            + "; ".join(alasan_inggris)
            + "."
        )
    else:
        alasan_inggris = []
    if not alasan_bagian:
        terbanyak = max(jatah.values())
        diperbanyak = [k for k in kategori if jatah[k] == terbanyak]
        if len(diperbanyak) == len(kategori):
            alasan_bagian.append("Pembagian soal merata karena belum ada kategori yang perlu ditekankan.")
        else:
            nama = " dan ".join(EXAM_CATEGORIES[k] for k in diperbanyak)
            alasan_bagian.append(f"Soal {nama} diperbanyak ({terbanyak} soal).")
    alasan = " ".join(alasan_bagian)

    dasar: list[str] = []
    if ada_riwayat:
        dasar.append(
            "hasil latihan sebelumnya: "
            + ", ".join(
                f"{EXAM_CATEGORIES[k]} benar {performa[k]['benar']}/{performa[k]['total']}"
                for k in kategori
                if k in performa
            )
        )
    dasar.extend(a for a in (profil or {}).get("alasan") or [] if a not in alasan_inggris)
    if dasar:
        alasan += " Dasar: " + "; ".join(dasar) + "."
    if profil and profil.get("bidang"):
        alasan += f" Topik soal disesuaikan dengan bidang {', '.join(profil['bidang'])}."
    return {k: v for k, v in jatah.items() if v}, {
        "aktif": True,
        "pembagian": {k: v for k, v in jatah.items() if v},
        "performa": performa,
        "profil": (profil or {}).get("alasan") or [],
        "terlemah": terlemah,
        "alasan": alasan,
    }


async def mulai_latihan(
    kategori: str = "campuran",
    tingkat: str = "sedang",
    jumlah: int = EXAM_DEFAULT_QUESTIONS,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Buat sesi latihan baru beserta soalnya."""
    kategori = (kategori or "campuran").strip().lower()
    tingkat = (tingkat or "sedang").strip().lower()
    if tingkat not in EXAM_LEVELS:
        tingkat = "sedang"

    jumlah = max(1, min(int(jumlah or EXAM_DEFAULT_QUESTIONS), 20))

    adaptif: dict[str, Any] | None = None
    # Profil mahasiswa (negara tujuan, skor bahasa Inggris, bidang, jenjang).
    profil = konteks_profil()
    if kategori in EXAM_CATEGORIES:
        daftar_kategori = [kategori]
        jatah: dict[str, int] = {kategori: jumlah}
        if profil and profil.get("bidang") and kategori in {"bahasa_inggris", "akademik"}:
            adaptif = {
                "aktif": False,
                "alasan": f"Topik soal disesuaikan dengan bidang {', '.join(profil['bidang'])}.",
            }
    else:
        # "campuran": pembagian soal ADAPTIF berdasarkan hasil latihan sebelumnya
        # dan profil (kategori yang lemah / relevan mendapat lebih banyak soal).
        daftar_kategori = list(EXAM_CATEGORIES)
        jatah, adaptif = bagi_soal_adaptif(jumlah, profil)

    sumber_dipakai: set[str] = set()
    alasan_llm: list[str] = []
    terpakai: set[str] = set()
    per_kategori: dict[str, list[ExamQuestion]] = {}
    # Semua kategori diminta BERSAMAAN (paralel), jadi waktu tunggu = kategori
    # paling lambat, bukan jumlah waktu semua kategori.
    hasil_paralel = await asyncio.gather(
        *(
            _quiz.buat_soal_dengan_alasan(
                bagian, tingkat, banyak, konteks=(profil or {}).get("prompt")
            )
            for bagian, banyak in jatah.items()
        )
    )
    for bagian, (dibuat, sumber, alasan) in zip(jatah, hasil_paralel, strict=True):
        sumber_dipakai.add(sumber)
        if alasan:
            alasan_llm.append(alasan)
        terpakai.update(normalize(item.pertanyaan) for item in dibuat)
        per_kategori[bagian] = dibuat

    # Susun berselang-seling antar kategori (A, B, C, D, A, B, ...).
    soal: list[ExamQuestion] = []
    while len(soal) < jumlah and any(per_kategori.get(b) for b in daftar_kategori):
        for bagian in daftar_kategori:
            if per_kategori.get(bagian) and len(soal) < jumlah:
                soal.append(per_kategori[bagian].pop(0))

    if not soal:
        # Mode hanya-LLM dan LLM tidak menghasilkan satu soal pun: jangan buat sesi kosong.
        return {
            "action": "llm_gagal",
            "error": "Soal belum berhasil dibuat oleh LLM. Coba lagi sebentar lagi "
            "(kemungkinan kuota Groq per menit sedang habis)."
            + (f" Detail: {alasan_llm[0]}" if alasan_llm else ""),
        }

    # Id harus unik antar kategori.
    for index, item in enumerate(soal, start=1):
        item.id = f"q-{index}"

    sesi = ExamSession(
        id="",
        student_id=student_id,
        kategori=kategori,
        tingkat=tingkat,
        batas_detik=len(soal) * EXAM_SECONDS_BY_LEVEL.get(tingkat, EXAM_SECONDS_PER_QUESTION),
        soal=soal,
        total=len(soal),
    )
    sesi.id = repo.save_exam_session(sesi)

    return {
        "action": "started",
        "session_id": sesi.id,
        "kategori": kategori,
        "tingkat": tingkat,
        "jumlah": len(soal),
        "batas_detik": sesi.batas_detik,
        "sumber_soal": "llm"
        if sumber_dipakai <= {"llm", "gagal"}
        else "llm+bank"
        if any("llm" in s for s in sumber_dipakai)
        else "bank",
        "jumlah_diminta": jumlah,
        "soal": [_ringkas_soal(item) for item in soal],
        # Alasan LLM tidak dipakai (kosong bila semua soal dari LLM).
        "catatan_llm": alasan_llm[0] if alasan_llm else None,
        # Penjelasan pembagian soal adaptif (hanya untuk kategori campuran).
        "adaptif": adaptif,
    }


async def kumpulkan_jawaban(
    session_id: str,
    jawaban: dict[str, str] | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Nilai jawaban, buka pembahasan, dan tunjukkan materi yang perlu diperbaiki."""
    sesi = repo.get_exam_session(session_id)
    if sesi is None:
        return {
            "action": "no_session",
            "error": f"Sesi latihan '{session_id}' tidak ditemukan.",
        }
    if sesi.selesai_at:
        return {
            "action": "already_graded",
            "session_id": sesi.id,
            "skor": sesi.skor,
            "benar": sesi.benar,
            "total": sesi.total,
            "rincian": sesi.rincian,
            "error": "Sesi ini sudah dinilai.",
        }

    jawaban = {str(k): str(v).strip().upper()[:1] for k, v in (jawaban or {}).items()}

    rincian: list[dict[str, Any]] = []
    benar = 0
    salah_per_kategori: dict[str, int] = {}
    total_per_kategori: dict[str, int] = {}

    for soal in sesi.soal:
        pilihan_user = jawaban.get(soal.id, "")
        tepat = bool(pilihan_user) and pilihan_user == soal.jawaban
        if tepat:
            benar += 1

        total_per_kategori[soal.kategori] = total_per_kategori.get(soal.kategori, 0) + 1
        if not tepat:
            salah_per_kategori[soal.kategori] = salah_per_kategori.get(soal.kategori, 0) + 1

        rincian.append(
            {
                "id": soal.id,
                "kategori": soal.kategori,
                "label_kategori": _label_kategori(soal.kategori),
                "pertanyaan": soal.pertanyaan,
                "pilihan": soal.pilihan,
                "jawaban_user": pilihan_user or None,
                "jawaban_benar": soal.jawaban,
                "benar": tepat,
                "pembahasan": soal.pembahasan,
            }
        )

    total = len(sesi.soal)
    skor = round(benar / total * 100, 1) if total else 0.0

    kategori_lemah = [
        {
            "kategori": kunci,
            "label": _label_kategori(kunci),
            "salah": jumlah_salah,
            "total": total_per_kategori.get(kunci, 0),
            "akurasi": round(
                (1 - jumlah_salah / total_per_kategori[kunci]) * 100, 1
            )
            if total_per_kategori.get(kunci)
            else 0.0,
        }
        for kunci, jumlah_salah in sorted(
            salah_per_kategori.items(), key=lambda item: -item[1]
        )
    ]

    rekomendasi = [
        {
            "kategori": item["kategori"],
            "label": item["label"],
            "saran": MATERI_SARAN.get(item["kategori"], "Ulangi materi ini."),
        }
        for item in kategori_lemah
    ]

    repo.finish_exam_session(
        sesi.id, skor=skor, benar=benar, total=total, rincian=rincian
    )

    return {
        "action": "graded",
        "session_id": sesi.id,
        "skor": skor,
        "benar": benar,
        "total": total,
        "kategori": sesi.kategori,
        "tingkat": sesi.tingkat,
        "rincian": rincian,
        "kategori_lemah": kategori_lemah,
        "rekomendasi": rekomendasi,
    }


def riwayat_latihan(limit: int = 5, student_id: str | None = None) -> dict[str, Any]:
    """Riwayat latihan untuk melihat progres skor."""
    items = repo.list_exam_sessions(limit=max(1, min(int(limit), 20)))
    return {
        "action": "history",
        "count": len(items),
        "items": items,
    }


def pembahasan_soal(
    nomor: int | None = None,
    session_id: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Kunci + pembahasan soal nomor tertentu dari latihan yang SUDAH dikumpulkan.

    Tanpa `session_id` dipakai latihan terbaru yang sudah dinilai. Latihan yang
    belum dikumpulkan tidak dibuka kuncinya (supaya tidak bisa menyontek).
    """
    sesi = None
    belum_dinilai = False
    if session_id:
        sesi = repo.get_exam_session(session_id)
        if sesi is not None and not sesi.selesai_at:
            belum_dinilai, sesi = True, None
    else:
        daftar = repo.list_exam_sessions(limit=20)
        dinilai = [item for item in daftar if item.get("selesai_at")]
        belum_dinilai = bool(daftar) and not daftar[0].get("selesai_at")
        if dinilai:
            sesi = repo.get_exam_session(dinilai[0]["id"])

    if sesi is None:
        if belum_dinilai:
            return {
                "action": "belum_dikumpulkan",
                "error": (
                    "Latihan terakhirmu belum dikumpulkan, jadi kunci dan pembahasannya "
                    "belum bisa dibuka. Kumpulkan jawaban dulu di tab Ujian."
                ),
            }
        return {"action": "no_session", "error": "Belum ada latihan yang sudah dinilai."}

    rincian = sesi.rincian or []
    info = {
        "session_id": sesi.id,
        "kategori": sesi.kategori,
        "tingkat": sesi.tingkat,
        "waktu": sesi.selesai_at,
        "skor": sesi.skor,
        "benar": sesi.benar,
        "total": sesi.total or len(rincian),
        "catatan": (
            "Latihan terakhir belum dikumpulkan; yang ditampilkan latihan terbaru "
            "yang sudah dinilai."
            if belum_dinilai and not session_id
            else None
        ),
    }

    if nomor is None:
        return {"action": "pembahasan_semua", **info, "soal": rincian}

    try:
        nomor = int(nomor)
    except (TypeError, ValueError):
        nomor = 0
    if not 1 <= nomor <= len(rincian):
        return {
            "action": "nomor_salah",
            **info,
            "error": f"Latihan itu hanya berisi {len(rincian)} soal (nomor 1–{len(rincian)}).",
        }
    return {"action": "pembahasan", **info, "nomor": nomor, "item": rincian[nomor - 1]}


SISTEM_PENJELASAN = """Kamu tutor ujian beasiswa yang sabar untuk mahasiswa Indonesia.
Jelaskan SATU soal pilihan ganda dengan bahasa sederhana, langkah demi langkah.

Aturan:
- Mulai dengan inti soalnya dalam 1 kalimat ("Soal ini menanyakan ...").
- Uraikan cara mengerjakan dalam langkah bernomor (maksimal 5 langkah), tulis
  hitungannya bila ada.
- Jelaskan singkat kenapa jawaban siswa salah (bila salah) dan kenapa kunci benar.
- Tutup dengan 1 tips singkat untuk soal sejenis.
- Pakai bahasa Indonesia santai tapi jelas, maksimal 180 kata.
- JANGAN mengganti kunci jawaban. Tetapi bila menurut perhitunganmu kunci itu
  keliru, katakan terus terang: "Catatan: kunci soal ini kemungkinan keliru" dan
  tunjukkan hitungan yang benar.
- Jangan pakai tabel. Boleh **tebal** untuk angka penting."""


async def jelaskan_soal(
    nomor: int | None = None,
    session_id: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Penjelasan LEBIH RINCI (langkah demi langkah) untuk satu soal yang sudah dinilai."""
    dasar = pembahasan_soal(nomor=nomor or 1, session_id=session_id)
    if dasar.get("action") != "pembahasan":
        return dasar

    item = dasar["item"]
    pilihan = item.get("pilihan") or {}
    kunci = item.get("jawaban_benar") or ""
    teks_pilihan = "\n".join(f"{h}. {t}" for h, t in pilihan.items())
    permintaan = (
        f"Soal ({item.get('kategori', '')}):\n{item.get('pertanyaan', '')}\n\n"
        f"Pilihan:\n{teks_pilihan}\n\n"
        f"Kunci: {kunci} ({pilihan.get(kunci, '')})\n"
        f"Jawaban siswa: {item.get('jawaban_user') or 'tidak dijawab'}\n"
        f"Pembahasan singkat dari sistem: {item.get('pembahasan') or '-'}"
    )

    from shared.llm import get_llm

    klien = get_llm()
    penjelasan = None
    if klien.is_configured:
        try:
            penjelasan = (
                await asyncio.wait_for(
                    klien.complete(
                        system=SISTEM_PENJELASAN,
                        user=permintaan,
                        temperature=0.3,
                        reasoning_effort="medium",
                    ),
                    timeout=40,
                )
            ).strip()
        except Exception:  # noqa: BLE001 - LLM gagal -> pakai pembahasan singkat
            penjelasan = None

    return {
        **dasar,
        "action": "penjelasan",
        "penjelasan": penjelasan,
    }


def hapus_riwayat(session_id: str) -> dict[str, Any]:
    """Hapus satu sesi latihan dari riwayat."""
    if not repo.delete_exam_session(session_id):
        return {"action": "no_session", "error": "Sesi latihan tidak ditemukan."}
    return {"action": "deleted", "session_id": session_id}


def reset_riwayat() -> dict[str, Any]:
    """Kosongkan seluruh riwayat latihan."""
    jumlah = repo.delete_all_exam_sessions()
    return {"action": "reset", "deleted": jumlah}


# ═══════════════════════════════════════════════════════════════════
# Ganti soal lewat prompt (saat latihan masih berjalan)
# ═══════════════════════════════════════════════════════════════════
#: Porsi soal yang boleh diganti per sesi (40%: 5 soal -> 2, 10 soal -> 4).
PORSI_GANTI = 0.4
_URUT_TINGKAT = ("mudah", "sedang", "sulit")
_KATA_GANTI = ("ganti", "gantikan", "tukar", "ubah", "replace", "skip", "lewati", "ga cocok",
               "gak cocok", "tidak cocok", "nggak cocok", "kurang cocok", "soal lain", "yang lain")
_KATA_CURANG = ("kunci", "jawabannya apa", "jawaban benar", "jawabanya", "bocoran", "jawabannya a",
                "jawabannya b", "jawabannya c", "jawabannya d", "yang jawabannya")
_RE_DAFTAR_NOMOR = re.compile(r"(?:soal|nomor|nomer|no)\.?\s*(?:ke\s*-?\s*)?(\d{1,2}(?:\s*(?:,|dan|&|\+)\s*\d{1,2})*)")
_RE_TOPIK = re.compile(r"\b(?:tentang|topik|materi|bahas|membahas|seputar|soal soal)\s+(.{3,60}?)(?:[.,!?]|$)")


def batas_ganti(total: int) -> int:
    return max(1, -(-int(total) * 4 // 10)) if total else 0


def baca_permintaan_ganti(permintaan: str) -> dict[str, Any]:
    """'ganti soal no 4, terlalu susah' -> {nomor:[4], arah:'turun', kategori:None, topik:None}."""
    text = normalize(permintaan)
    nomor: list[int] = []
    for grup in _RE_DAFTAR_NOMOR.findall(text):
        nomor.extend(int(n) for n in re.findall(r"\d{1,2}", grup))
    arah = None
    if any(k in text for k in ("lebih mudah", "lebih gampang", "terlalu susah", "terlalu sulit",
                                "kesusahan", "kesulitan", "lebih simpel", "lebih ringan")):
        arah = "turun"
    elif any(k in text for k in ("lebih sulit", "lebih susah", "terlalu mudah", "terlalu gampang",
                                  "menantang", "lebih berat", "kemudahan")):
        arah = "naik"
    tingkat = next((t for t in _URUT_TINGKAT if re.search(rf"\btingkat {t}\b|\byang {t}\b", text)), None)

    kategori = None
    if any(k in text for k in ("bahasa inggris", "b inggris", "english", "toefl", "ielts")):
        kategori = "bahasa_inggris"
    elif any(k in text for k in ("numerik", "matematika", "hitungan", "hitung")):
        kategori = "numerik"
    elif "logika" in text:
        kategori = "logika"
    elif "akademik" in text:
        kategori = "akademik"

    topik = None
    m = _RE_TOPIK.search(text)
    if m:
        topik = re.sub(r"\b(aja|saja|dong|ya|ok|deh)\b", "", m.group(1)).strip()[:60] or None
    return {
        "nomor": list(dict.fromkeys(nomor)),
        "arah": arah,
        "tingkat": tingkat,
        "kategori": kategori,
        "topik": topik,
        "curang": any(k in text for k in _KATA_CURANG),
    }


async def ganti_soal(
    nomor: int | list[int] | None = None,
    permintaan: str = "",
    session_id: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Ganti soal tertentu di latihan yang MASIH BERJALAN dengan soal baru.

    Aturan (supaya tidak dipakai untuk curang):
    - hanya sebelum jawaban dikumpulkan; timer tidak ditambah;
    - kategori boleh diganti jika diminta user (mis. 'ganti dengan soal logika');
    - maksimal 40% soal per sesi; tingkat boleh diturunkan/naikkan satu tingkat;
    - tidak bisa meminta kunci jawaban atau soal dengan jawaban tertentu.
    """
    info = baca_permintaan_ganti(permintaan or "")
    if info["curang"]:
        return {
            "action": "ganti_ditolak",
            "error": "Permintaan itu tidak bisa dipenuhi: soal pengganti tidak boleh "
            "ditentukan jawabannya dan kunci baru dibuka setelah jawaban dikumpulkan.",
        }
    daftar_nomor: list[int] = (
        [int(n) for n in nomor] if isinstance(nomor, list) else [int(nomor)] if nomor else []
    ) or info["nomor"]

    sid = session_id or repo.latest_active_exam_session()
    sesi = repo.get_exam_session(sid) if sid else None
    if sesi is None:
        return {"action": "ganti_ditolak", "error": "Tidak ada latihan yang sedang berjalan. "
                "Mulai latihan dulu di tab Ujian, lalu minta ganti soal."}
    if sesi.selesai_at:
        return {"action": "ganti_ditolak", "error": "Latihan ini sudah dikumpulkan, "
                "jadi soalnya tidak bisa diganti lagi."}
    total = len(sesi.soal)
    if not daftar_nomor:
        return {"action": "ganti_tanya_nomor", "session_id": sesi.id, "total": total,
                "error": f"Soal nomor berapa yang mau diganti? (1–{total}). "
                "Contoh: \"ganti soal no 4, terlalu sulit\"."}
    salah = [n for n in daftar_nomor if not 1 <= n <= total]
    if salah:
        return {"action": "ganti_ditolak", "error": f"Latihan ini hanya berisi {total} soal "
                f"(nomor 1–{total}); nomor {', '.join(map(str, salah))} tidak ada."}

    log = repo.get_exam_replacements(sesi.id)
    batas = batas_ganti(total)
    sisa = batas - len(log)
    if len(daftar_nomor) > sisa:
        return {"action": "ganti_ditolak", "error": (
            f"Jatah ganti soal di latihan ini {batas} soal (40% dari {total}), "
            f"sisa {max(0, sisa)}. " + ("Pilih nomor yang paling tidak cocok saja." if sisa > 0 else
                                        "Kerjakan soal yang ada, ya."))}

    profil = konteks_profil()
    hindari = {normalize(s.pertanyaan) for s in sesi.soal} | {
        normalize(item.get("pertanyaan_lama") or "") for item in log
    }
    soal_baru_list = list(sesi.soal)
    diganti: list[dict[str, Any]] = []
    for n in daftar_nomor:
        lama = soal_baru_list[n - 1]
        kategori_baru = info["kategori"] or lama.kategori
        tingkat = info["tingkat"] or lama.tingkat or sesi.tingkat
        if info["arah"] and not info["tingkat"]:
            i = _URUT_TINGKAT.index(tingkat) if tingkat in _URUT_TINGKAT else 1
            i = max(0, i - 1) if info["arah"] == "turun" else min(2, i + 1)
            tingkat = _URUT_TINGKAT[i]
        konteks = (profil or {}).get("prompt")
        if info["topik"]:
            konteks = ((konteks + "\n") if konteks else "") + (
                f"Pengguna meminta soal tentang: {info['topik']} (kategori "
                f"{_label_kategori(kategori_baru)})."
            )
        dibuat, sumber, _ = await _quiz.buat_soal_dengan_alasan(
            kategori_baru, tingkat, 1, hindari=hindari, konteks=konteks
        )
        if not dibuat:
            return {"action": "ganti_ditolak", "error": "Soal pengganti belum berhasil dibuat. "
                    "Coba lagi sebentar lagi."}
        baru = dibuat[0]
        baru.id = f"q-{n}-g{len(log) + len(diganti) + 1}"
        hindari.add(normalize(baru.pertanyaan))
        soal_baru_list[n - 1] = baru
        diganti.append({
            "nomor": n,
            "kategori": kategori_baru,
            "tingkat_lama": lama.tingkat,
            "tingkat_baru": baru.tingkat,
            "pertanyaan_lama": lama.pertanyaan,
            "alasan": (permintaan or "").strip()[:200] or None,
            "sumber": sumber,
            "waktu": datetime.now().replace(microsecond=0).isoformat(),
        })

    for catatan in diganti:
        repo.replace_exam_question(sesi.id, soal_baru_list, catatan)

    return {
        "action": "soal_diganti",
        "session_id": sesi.id,
        "diganti": [
            {**{k: c[k] for k in ("nomor", "kategori", "tingkat_lama", "tingkat_baru")},
             "label_kategori": _label_kategori(c["kategori"]),
             "soal": _ringkas_soal(soal_baru_list[c["nomor"] - 1])}
            for c in diganti
        ],
        "soal": [_ringkas_soal(item) for item in soal_baru_list],
        "topik": info["topik"],
        "batas_ganti": batas,
        "sisa_ganti": batas - len(log) - len(diganti),
    }


def deteksi_ganti(query: str) -> ToolCall | None:
    """'ganti soal no 4' / 'soal 4 ga cocok' -> ganti_soal."""
    text = normalize(query)
    if not any(k in text for k in _KATA_GANTI):
        return None
    if not re.search(r"\b(soal|nomor|nomer|no)\b", text):
        return None
    # "ubah soal" untuk pembahasan bukan permintaan ganti.
    if any(k in text for k in ("pembahasan", "jelaskan", "jelasin")):
        return None
    return ToolCall(name="ganti_soal", arguments={"permintaan": query})


# ═══════════════════════════════════════════════════════════════════
# Tool + render
# ═══════════════════════════════════════════════════════════════════
async def _tool_mulai(
    kategori: str = "campuran",
    tingkat: str = "sedang",
    jumlah: int = EXAM_DEFAULT_QUESTIONS,
    student_id: str | None = None,
) -> dict[str, Any]:
    return await mulai_latihan(
        kategori=kategori, tingkat=tingkat, jumlah=jumlah, student_id=student_id
    )


async def _tool_kumpulkan(
    session_id: str, jawaban: dict[str, str] | None = None, student_id: str | None = None
) -> dict[str, Any]:
    return await kumpulkan_jawaban(
        session_id=session_id, jawaban=jawaban, student_id=student_id
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="mulai_latihan",
        description=(
            "Buat sesi latihan soal ujian beasiswa (bahasa Inggris, numerik, logika, "
            "kemampuan akademik). Mengembalikan soal pilihan ganda dan batas waktu."
        ),
        parameters=object_schema(
            {
                "kategori": {
                    "type": "string",
                    "enum": [*EXAM_CATEGORIES, "campuran"],
                    "description": "Kategori materi; 'campuran' untuk semua",
                },
                "tingkat": {"type": "string", "enum": list(EXAM_LEVELS)},
                "jumlah": {"type": "integer", "minimum": 1, "maximum": 20},
                "student_id": {"type": "string"},
            }
        ),
        handler=_tool_mulai,
    ),
    Tool(
        name="kumpulkan_jawaban",
        description=(
            "Nilai jawaban sesi latihan: skor, jumlah benar, pembahasan tiap soal, "
            "materi yang masih lemah, dan rekomendasi belajar."
        ),
        parameters=object_schema(
            {
                "session_id": {"type": "string"},
                "jawaban": {
                    "type": "object",
                    "description": "Peta id soal -> huruf jawaban (A/B/C/D)",
                },
                "student_id": {"type": "string"},
            },
            required=["session_id"],
        ),
        handler=_tool_kumpulkan,
    ),
    Tool(
        name="ganti_soal",
        description=(
            "Ganti soal tertentu di latihan yang SEDANG BERJALAN (belum dikumpulkan) "
            "dengan soal baru, bisa ganti kategori (mis. 'ganti soal no 1 dengan soal logika'), "
            "tingkat kesulitan ('soal 2 ga cocok, yang lebih mudah'), atau topik tertentu "
            "('ganti nomor 3 tentang persentase'). Kirim kalimat user apa adanya di `permintaan`."
        ),
        parameters=object_schema(
            {
                "permintaan": {"type": "string"},
                "nomor": {"type": "integer", "minimum": 1, "maximum": 20},
                "session_id": {"type": "string"},
            }
        ),
        handler=ganti_soal,
    ),
    Tool(
        name="pembahasan_soal",
        description=(
            "Tampilkan kunci jawaban dan pembahasan soal dari latihan terakhir yang "
            "sudah dikumpulkan, mis. 'soal no 2 jawabannya apa', 'kenapa nomor 3 salah', "
            "'pembahasan latihan terakhir'. Isi `nomor` bila user menyebut nomor soal."
        ),
        parameters=object_schema(
            {
                "nomor": {"type": "integer", "minimum": 1, "maximum": 20},
                "session_id": {"type": "string"},
            }
        ),
        handler=pembahasan_soal,
    ),
    Tool(
        name="jelaskan_soal",
        description=(
            "Penjelasan LEBIH RINCI langkah demi langkah untuk satu soal latihan yang "
            "sudah dikumpulkan, dipakai bila user belum paham / minta dijelaskan lebih "
            "jelas, mis. 'aku gapaham soal no 2', 'jelasin lebih detail nomor 3'."
        ),
        parameters=object_schema(
            {
                "nomor": {"type": "integer", "minimum": 1, "maximum": 20},
                "session_id": {"type": "string"},
            }
        ),
        handler=jelaskan_soal,
    ),
    Tool(
        name="riwayat_latihan",
        description="Riwayat latihan ujian beserta skor terakhir.",
        parameters=object_schema({"limit": {"type": "integer", "minimum": 1, "maximum": 20}}),
        handler=riwayat_latihan,
    ),
    Tool(
        name="hapus_riwayat",
        description="Hapus satu sesi riwayat latihan berdasarkan session_id.",
        parameters=object_schema({"session_id": {"type": "string"}}, required=["session_id"]),
        handler=hapus_riwayat,
    ),
    Tool(
        name="reset_riwayat",
        description="Hapus seluruh riwayat latihan ujian.",
        parameters=object_schema({}),
        handler=reset_riwayat,
    ),
)


_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


def _tanggal(iso: Any) -> str:
    """'2026-12-08T19:52:57' -> '8 Des 2026, 19:52'."""
    try:
        t = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return str(iso or "-")
    return f"{t.day} {_BULAN[t.month - 1]} {t.year}, {t.hour:02d}:{t.minute:02d}"


def _render_satu_pembahasan(nomor: int, item: dict[str, Any]) -> list[str]:
    jawaban = item.get("jawaban_user") or ""
    kunci = item.get("jawaban_benar") or "-"
    pilihan = item.get("pilihan") or {}
    status = "✅ benar" if item.get("benar") else ("⚪ tidak dijawab" if not jawaban else "❌ salah")
    baris = [f"**Soal {nomor}** ({status})", item.get("pertanyaan", "")]
    for huruf, teks in pilihan.items():
        tanda = " ← kunci" if huruf == kunci else (" ← jawabanmu" if huruf == jawaban else "")
        baris.append(f"- {huruf}. {teks}{tanda}")
    baris.append("")
    baris.append(
        f"**Jawabanmu:** {jawaban or '-'} · **Kunci:** {kunci}"
        + (f" ({pilihan.get(kunci)})" if pilihan.get(kunci) else "")
    )
    if item.get("pembahasan"):
        baris.append(f"**Pembahasan:** {item['pembahasan']}")
    return baris


def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action in {"no_session", "belum_dikumpulkan", "nomor_salah"}:
        return facts.get("error", "Sesi latihan tidak ditemukan.")

    if action in {"ganti_ditolak", "ganti_tanya_nomor"}:
        return facts.get("error", "Soal tidak bisa diganti.")

    if action == "soal_diganti":
        baris = []
        for item in facts.get("diganti") or []:
            tingkat = (
                f"{item['tingkat_lama']} → {item['tingkat_baru']}"
                if item["tingkat_lama"] != item["tingkat_baru"]
                else item["tingkat_baru"]
            )
            soal = item.get("soal") or {}
            baris.append(
                f"🔄 **Soal no {item['nomor']} sudah diganti** "
                f"({item['label_kategori']}, tingkat {tingkat})."
            )
            baris.append(soal.get("pertanyaan", ""))
            for huruf, teks in (soal.get("pilihan") or {}).items():
                baris.append(f"- {huruf}. {teks}")
            baris.append("")
        if facts.get("topik"):
            baris.append(f"Topik yang diminta: {facts['topik']}.")
        baris.append(
            f"Sisa jatah ganti soal: {facts.get('sisa_ganti')} dari {facts.get('batas_ganti')}. "
            "Waktu latihan tidak ditambah. Soal baru juga sudah muncul di tab Ujian."
        )
        return "\n".join(baris)

    if action == "penjelasan":
        item = facts.get("item") or {}
        kunci = item.get("jawaban_benar") or "-"
        pilihan = item.get("pilihan") or {}
        baris = [f"**Penjelasan soal {facts.get('nomor')}**", item.get("pertanyaan", ""), ""]
        for huruf, teks in pilihan.items():
            tanda = " ← kunci" if huruf == kunci else (
                " ← jawabanmu" if huruf == item.get("jawaban_user") else ""
            )
            baris.append(f"- {huruf}. {teks}{tanda}")
        baris.append("")
        if facts.get("penjelasan"):
            baris.append(facts["penjelasan"])
        else:
            baris.append(f"**Kunci:** {kunci} ({pilihan.get(kunci, '')})")
            baris.append(f"**Pembahasan:** {item.get('pembahasan') or '-'}")
            baris.append("")
            baris.append(
                "Penjelasan rinci butuh LLM (Groq), tetapi sedang tidak tersedia, jadi "
                "yang tampil pembahasan singkat."
            )
        return "\n".join(baris).strip()

    if action in {"pembahasan", "pembahasan_semua"}:
        skor = facts.get("skor")
        kepala = (
            f"Latihan {facts.get('kategori')} ({facts.get('tingkat')}) · "
            f"{_tanggal(facts.get('waktu'))} · skor "
            f"{skor if skor is not None else '-'} ({facts.get('benar')}/{facts.get('total')} benar)"
        )
        baris = [kepala]
        if facts.get("catatan"):
            baris.append(f"Catatan: {facts['catatan']}")
        baris.append("")
        if action == "pembahasan":
            nomor_list = [(facts["nomor"], facts["item"])]
        else:
            nomor_list = list(enumerate(facts.get("soal") or [], start=1))
        for nomor, item in nomor_list:
            baris.extend(_render_satu_pembahasan(nomor, item))
            baris.append("")
        return "\n".join(baris).strip()

    if action == "llm_gagal":
        return facts.get("error", "Soal belum berhasil dibuat. Coba lagi sebentar lagi.")

    if action == "started":
        detik_total = max(0, int(facts.get("batas_detik") or 0))
        menit, detik = divmod(detik_total, 60)
        kat = str(facts.get("kategori") or "campuran")
        label_kat = (
            _label_kategori(kat)
            if kat in EXAM_CATEGORIES
            else "Campuran (semua materi)"
        )
        baris = [
            "✅ **Latihan siap dikerjakan di panel Persiapan Ujian Beasiswa.**",
            "",
            f"- **Kategori:** {label_kat}",
            f"- **Tingkat:** {facts.get('tingkat')}",
            f"- **Jumlah soal:** {facts.get('jumlah')} soal",
            f"- **Waktu:** {menit:02d}:{detik:02d}",
        ]
        adaptif = facts.get("adaptif")
        if isinstance(adaptif, dict) and adaptif.get("alasan"):
            baris.append(f"- **Pembagian:** {adaptif['alasan']}")
        if facts.get("catatan_llm"):
            baris.append(f"- **Catatan:** {facts['catatan_llm']}")
        baris.append("")
        baris.append(
            "Kerjakan langsung di panel kiri, lalu tekan **Kumpulkan jawaban** untuk "
            "melihat skor dan pembahasannya. Kamu juga bisa minta ganti soal dari sini "
            '(contoh: "ganti soal no 4, terlalu sulit" atau "ganti soal no 1 dengan soal logika").'
        )
        return "\n".join(baris).strip()

    if action == "graded":
        baris = [
            f"**Skor:** {facts.get('skor')}/100 · benar {facts.get('benar')} dari "
            f"{facts.get('total')} soal",
            "",
        ]
        for index, item in enumerate(facts.get("rincian", []), start=1):
            tanda = "BENAR" if item["benar"] else "SALAH"
            baris.append(f"{index}. [{tanda}] {item['pertanyaan'][:90]}")
            baris.append(
                f"   Jawabanmu: {item['jawaban_user'] or '-'} · kunci: "
                f"{item['jawaban_benar']}"
            )
            if item.get("pembahasan"):
                baris.append(f"   Pembahasan: {item['pembahasan']}")
            baris.append("")

        if facts.get("kategori_lemah"):
            baris.append("**Materi yang perlu diperbaiki**")
            for item in facts["kategori_lemah"]:
                baris.append(
                    f"- {item['label']}: {item['salah']} salah dari {item['total']} "
                    f"(akurasi {item['akurasi']}%)"
                )

        if facts.get("rekomendasi"):
            baris.append("")
            baris.append("**Rekomendasi belajar**")
            for item in facts["rekomendasi"]:
                baris.append(f"- {item['label']}: {item['saran']}")

        return "\n".join(baris).strip()

    if action == "already_graded":
        return (
            f"Sesi ini sudah dinilai: skor {facts.get('skor')}/100 "
            f"({facts.get('benar')} benar dari {facts.get('total')})."
        )

    if action == "history":
        if not facts.get("items"):
            return "Belum ada riwayat latihan. Mulai latihan pertama di tab Ujian."
        baris = ["**Riwayat latihan** (terbaru di atas)"]
        for item in facts["items"]:
            if item.get("selesai_at"):
                hasil = (
                    f"skor **{item.get('skor')}** · {item.get('benar')}/{item.get('total')} benar"
                )
            else:
                hasil = "belum dikumpulkan"
            baris.append(
                f"- {_tanggal(item.get('selesai_at') or item.get('mulai_at'))} · "
                f"{_label_kategori(item.get('kategori') or '')} ({item.get('tingkat')}) · {hasil}"
            )
        baris.append("")
        baris.append('Tanya misalnya "pembahasan soal no 2" untuk melihat kunci & pembahasannya.')
        return "\n".join(baris)

    if action == "deleted":
        return f"Riwayat latihan `{facts.get('session_id')}` berhasil dihapus."

    if action == "reset":
        return f"Seluruh riwayat latihan direset ({facts.get('deleted', 0)} sesi dihapus)."

    return str(facts)


_RE_NOMOR_SOAL = re.compile(r"(?:soal|nomor|nomer|no)\.?\s*(?:ke\s*-?\s*)?(\d{1,2})\b")
_KATA_PEMBAHASAN = (
    "pembahasan", "jawaban", "jawabnya", "jawabannya", "kunci", "kenapa", "mengapa",
    "gimana", "gmna", "bagaimana", "jelaskan", "salah", "benar",
)


_KATA_RINCI = (
    "jelas", "jelasin", "jelaskan", "paham", "ngerti", "mengerti", "bingung", "detail",
    "rinci", "langkah", "step", "pelan", "maksud",
)


def deteksi_pembahasan(query: str) -> ToolCall | None:
    """'soal no 2 gimana jawabnya' -> pembahasan_soal(nomor=2).

    Bila user belum paham / minta lebih jelas -> jelaskan_soal (penjelasan rinci).
    """
    text = normalize(query)
    cocok = _RE_NOMOR_SOAL.search(text)
    rinci = any(kata in text for kata in _KATA_RINCI)
    if cocok and (rinci or any(kata in text for kata in _KATA_PEMBAHASAN)):
        nama = "jelaskan_soal" if rinci else "pembahasan_soal"
        return ToolCall(name=nama, arguments={"nomor": int(cocok.group(1))})
    if "pembahasan" in text or "kunci jawaban" in text:
        return ToolCall(name="pembahasan_soal", arguments={})
    return None


def deteksi_riwayat_aksi(query: str) -> ToolCall | None:
    text = normalize(query)
    if any(k in text for k in ("reset riwayat", "hapus semua riwayat", "bersihkan riwayat")):
        return ToolCall(name="reset_riwayat", arguments={})
    if "hapus riwayat" in text:
        sisa = re.split(r"riwayat", query, flags=re.IGNORECASE)[-1]
        for kandidat in re.findall(r"([a-z0-9_-]{6,})", sisa, flags=re.IGNORECASE):
            if kandidat.lower() not in {"latihan", "ujian", "semua", "seluruh"}:
                return ToolCall(name="hapus_riwayat", arguments={"session_id": kandidat})
    return None


def detect_intent(query: str) -> ToolCall | None:
    text = normalize(query)

    ganti = deteksi_ganti(query)
    if ganti is not None:
        return ganti

    pembahasan = deteksi_pembahasan(query)
    if pembahasan is not None:
        return pembahasan

    riwayat_aksi = deteksi_riwayat_aksi(query)
    if riwayat_aksi is not None:
        return riwayat_aksi

    if any(
        kata in text
        for kata in (
            "latihan soal",
            "soal latihan",
            "try out",
            "tryout",
            "kuis",
            "quiz",
            "ujian beasiswa",
            "tes beasiswa",
            "latihan ujian",
            "soal numerik",
            "soal logika",
            "soal bahasa inggris",
        )
    ):
        kategori = "campuran"
        for kunci in EXAM_CATEGORIES:
            if kunci.replace("_", " ") in text or kunci in text:
                kategori = kunci
                break
        if "bahasa inggris" in text or "english" in text:
            kategori = "bahasa_inggris"
        elif "numerik" in text or "hitung" in text:
            kategori = "numerik"
        elif "logika" in text:
            kategori = "logika"
        elif "akademik" in text:
            kategori = "akademik"

        tingkat = "sedang"
        for kunci in EXAM_LEVELS:
            if kunci in text:
                tingkat = kunci
                break

        return ToolCall(
            name="mulai_latihan",
            arguments={"kategori": kategori, "tingkat": tingkat},
        )

    if any(kata in text for kata in ("riwayat latihan", "riwayat ujian", "progres ujian")):
        return ToolCall(name="riwayat_latihan", arguments={"limit": 5})

    return None