"""Logika penjadwalan berbasis aturan untuk agen produktivitas.

Semua fungsi di sini murni (tanpa database, tanpa LLM) supaya bisa diuji dan
hasilnya dapat dijelaskan ke pengguna:

    skor prioritas = 50% kepentingan + 40% urgensi tenggat (+ bonus terlambat)
    kuadran        = Eisenhower (penting/mendesak)
    bentrok        = dua kegiatan yang waktunya bertumpang tindih
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable

from shared.constants import IMPORTANCE_LABELS, URGENT_DAYS
from shared.schemas import Activity

FORMAT_TAMPIL = "%d %b %Y %H:%M"
BULAN_SINGKAT = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)


def _parse_waktu(nilai: str | None) -> datetime | None:
    """Baca ISO '2026-12-01T08:00' atau '2026-12-01' (tanpa jam)."""
    if not nilai:
        return None
    teks = str(nilai).strip().replace(" ", "T")
    try:
        if len(teks) == 10:
            return datetime.fromisoformat(f"{teks}T00:00")
        return datetime.fromisoformat(teks)
    except ValueError:
        return None


def _parse_tenggat(nilai: str | None) -> datetime | None:
    """Tenggat tanpa jam dianggap berakhir pukul 23:59 hari itu."""
    hasil = _parse_waktu(nilai)
    if hasil is not None and len(str(nilai).strip()) == 10:
        return hasil.replace(hour=23, minute=59)
    return hasil


def format_waktu(nilai: datetime | None) -> str:
    if nilai is None:
        return "-"
    bulan = BULAN_SINGKAT[nilai.month - 1]
    return f"{nilai.day} {bulan} {nilai.year} {nilai.hour:02d}:{nilai.minute:02d}"


def sisa_hari(tenggat: datetime | None, sekarang: datetime) -> float | None:
    if tenggat is None:
        return None
    return (tenggat - sekarang).total_seconds() / 86400


def urgensi(akt: Activity, sekarang: datetime) -> int:
    """1 (tidak mendesak) sampai 5 (terlambat / kurang dari sehari)."""
    sisa = sisa_hari(_parse_tenggat(akt.tenggat), sekarang)
    if sisa is None:
        return 1
    if sisa < 0 or sisa <= 1:
        return 5
    if sisa <= URGENT_DAYS:
        return 4
    if sisa <= 7:
        return 3
    if sisa <= 14:
        return 2
    return 1


def mendesak(akt: Activity, sekarang: datetime) -> bool:
    return urgensi(akt, sekarang) >= 4


def penting(akt: Activity) -> bool:
    return akt.kepentingan >= 4


def skor_prioritas(akt: Activity, sekarang: datetime) -> float:
    """Skor 0-100: 50% kepentingan, 40% urgensi, 10% bonus keterlambatan."""
    bobot = 0.5 * akt.kepentingan + 0.4 * urgensi(akt, sekarang)

    tenggat = _parse_tenggat(akt.tenggat)
    if tenggat is not None and tenggat < sekarang:
        bobot = min(5.0, bobot + 0.1)

    return round(bobot / 5.0 * 100, 1)


def kuadran(akt: Activity, sekarang: datetime) -> str:
    """Kotak Eisenhower: apa yang harus dikerjakan lebih dulu."""
    p, m = penting(akt), mendesak(akt, sekarang)
    if p and m:
        return "kerjakan sekarang"
    if p and not m:
        return "jadwalkan"
    if not p and m:
        return "selesaikan cepat"
    return "tunda"


def ringkas(akt: Activity, sekarang: datetime) -> dict[str, Any]:
    """Bentuk siap-render untuk satu kegiatan."""
    tenggat = _parse_tenggat(akt.tenggat)
    sisa = sisa_hari(tenggat, sekarang)
    return {
        "id": akt.id,
        "nama": akt.nama,
        "jenis": akt.jenis,
        "mulai": format_waktu(_parse_waktu(akt.mulai)) if akt.mulai else None,
        "selesai": format_waktu(_parse_waktu(akt.selesai)) if akt.selesai else None,
        "tenggat": format_waktu(tenggat) if tenggat else None,
        "sisa_hari": round(sisa, 1) if sisa is not None else None,
        "terlambat": bool(sisa is not None and sisa < 0),
        "kepentingan": akt.kepentingan,
        "label_kepentingan": IMPORTANCE_LABELS.get(akt.kepentingan, "sedang"),
        "urgensi": urgensi(akt, sekarang),
        "skor_prioritas": skor_prioritas(akt, sekarang),
        "kuadran": kuadran(akt, sekarang),
        "selesai_dikerjakan": akt.selesai_dikerjakan,
    }


def belum_selesai(daftar: Iterable[Activity]) -> list[Activity]:
    return [akt for akt in daftar if not akt.selesai_dikerjakan]


def urutkan_prioritas(
    daftar: Iterable[Activity], sekarang: datetime, limit: int = 10
) -> list[Activity]:
    """Urutkan kegiatan: skor tertinggi dulu, lalu tenggat terdekat."""
    aktif = belum_selesai(daftar)
    return sorted(
        aktif,
        key=lambda akt: (
            -skor_prioritas(akt, sekarang),
            _parse_tenggat(akt.tenggat) or datetime.max,
            akt.nama.lower(),
        ),
    )[: max(1, int(limit))]


def deteksi_bentrok(daftar: Iterable[Activity]) -> list[dict[str, Any]]:
    """Cari pasangan kegiatan yang waktunya bertumpang tindih."""
    aktif = [akt for akt in belum_selesai(daftar) if akt.mulai and akt.selesai]
    bentrok: list[dict[str, Any]] = []

    for index, satu in enumerate(aktif):
        mulai_satu = _parse_waktu(satu.mulai)
        selesai_satu = _parse_waktu(satu.selesai)
        if mulai_satu is None or selesai_satu is None:
            continue

        for lain in aktif[index + 1 :]:
            mulai_lain = _parse_waktu(lain.mulai)
            selesai_lain = _parse_waktu(lain.selesai)
            if mulai_lain is None or selesai_lain is None:
                continue

            awal = max(mulai_satu, mulai_lain)
            akhir = min(selesai_satu, selesai_lain)
            if awal >= akhir:
                continue

            menit = int((akhir - awal).total_seconds() // 60)
            bentrok.append(
                {
                    "pertama": satu.nama,
                    "kedua": lain.nama,
                    "waktu": format_waktu(awal),
                    "menit_tumpang_tindih": menit,
                    "id_pertama": satu.id,
                    "id_kedua": lain.id,
                }
            )

    return sorted(bentrok, key=lambda item: -item["menit_tumpang_tindih"])


def saran_jadwal_ulang(
    bentrok: list[dict[str, Any]],
    daftar: Iterable[Activity],
    sekarang: datetime,
) -> list[dict[str, Any]]:
    """Usulan penjadwalan ulang untuk setiap bentrokan.

    Aturan: yang skor prioritasnya LEBIH RENDAH yang digeser, dimulai setelah
    kegiatan prioritas tinggi selesai, dengan durasi yang sama.
    """
    peta = {akt.id: akt for akt in daftar}
    saran: list[dict[str, Any]] = []

    for item in bentrok:
        satu = peta.get(item["id_pertama"])
        dua = peta.get(item["id_kedua"])
        if satu is None or dua is None:
            continue

        skor_satu = skor_prioritas(satu, sekarang)
        skor_dua = skor_prioritas(dua, sekarang)
        tetap, geser = (satu, dua) if skor_satu >= skor_dua else (dua, satu)

        selesai_tetap = _parse_waktu(tetap.selesai)
        mulai_geser = _parse_waktu(geser.mulai)
        selesai_geser = _parse_waktu(geser.selesai)
        if selesai_tetap is None or mulai_geser is None or selesai_geser is None:
            continue

        durasi = selesai_geser - mulai_geser
        usul_mulai = selesai_tetap
        usul_selesai = usul_mulai + durasi

        saran.append(
            {
                "geser": geser.nama,
                "tetap": tetap.nama,
                "waktu_baru": (
                    f"{format_waktu(usul_mulai)} - {format_waktu(usul_selesai)}"
                ),
                "alasan": (
                    f"'{geser.nama}' memiliki skor prioritas lebih rendah "
                    f"({skor_prioritas(geser, sekarang)}) daripada "
                    f"'{tetap.nama}' ({skor_prioritas(tetap, sekarang)})."
                ),
            }
        )

    return saran


def pengingat(
    daftar: Iterable[Activity], sekarang: datetime, hari: int = 7
) -> list[dict[str, Any]]:
    """Kegiatan yang tenggatnya mendekat (atau sudah lewat)."""
    batas = sekarang + timedelta(days=max(1, int(hari)))
    hasil: list[dict[str, Any]] = []

    for akt in belum_selesai(daftar):
        tenggat = _parse_tenggat(akt.tenggat)
        if tenggat is None or tenggat > batas:
            continue

        sisa = sisa_hari(tenggat, sekarang)
        if sisa is not None and sisa < 0:
            pesan = f"TERLAMBAT {abs(int(sisa))} hari — segera selesaikan"
        elif sisa is not None and sisa <= 1:
            pesan = "hari ini/besok — prioritas utama"
        else:
            pesan = f"{int(sisa)} hari lagi"

        hasil.append(
            {
                "nama": akt.nama,
                "tenggat": format_waktu(tenggat),
                "sisa_hari": round(sisa, 1) if sisa is not None else None,
                "pesan": pesan,
                "skor_prioritas": skor_prioritas(akt, sekarang),
            }
        )

    return sorted(hasil, key=lambda item: item["sisa_hari"] if item["sisa_hari"] is not None else 999)


def jadwal_per_hari(
    daftar: Iterable[Activity], sekarang: datetime, hari: int = 7
) -> list[dict[str, Any]]:
    """Susun kegiatan berwaktu menjadi jadwal harian terurut."""
    akhir = (sekarang + timedelta(days=max(1, int(hari)))).date()
    kelompok: dict[str, list[dict[str, Any]]] = {}

    for akt in belum_selesai(daftar):
        mulai = _parse_waktu(akt.mulai)
        if mulai is None or mulai.date() > akhir:
            continue
        kunci = mulai.date().isoformat()
        kelompok.setdefault(kunci, []).append(
            {
                "nama": akt.nama,
                "jam": f"{mulai.hour:02d}:{mulai.minute:02d}",
                "selesai": (
                    _parse_waktu(akt.selesai).strftime("%H:%M") if akt.selesai else "-"
                ),
                "jenis": akt.jenis,
                "skor_prioritas": skor_prioritas(akt, sekarang),
            }
        )

    hasil = []
    for tanggal in sorted(kelompok):
        isi = sorted(kelompok[tanggal], key=lambda item: item["jam"])
        hasil.append({"tanggal": tanggal, "kegiatan": isi})
    return hasil
