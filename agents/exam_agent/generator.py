"""Pembuat soal numerik & logika secara acak (cadangan tanpa LLM).

Angka diacak setiap kali dipanggil dan kunci jawaban DIHITUNG oleh kode, jadi soal
selalu benar dan tidak berulang walau LLM tidak tersedia. Dipakai oleh
``quiz.soal_dari_bank`` setelah soal di BANK_SOAL habis terpakai.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

HURUF = ("A", "B", "C", "D")


def _rp(nilai: int) -> str:
    return "Rp" + f"{nilai:,}".replace(",", ".")


def _desimal(nilai: float) -> str:
    """Angka desimal gaya Indonesia: 1.5 -> '1,5'."""
    return f"{nilai:g}".replace(".", ",")


def _susun(
    acak: random.Random,
    tingkat: str,
    pertanyaan: str,
    benar: Any,
    pengecoh: list[Any],
    pembahasan: str,
    fmt: Callable[[Any], str] = str,
) -> dict[str, Any] | None:
    """Acak posisi jawaban benar di antara 3 pengecoh yang berbeda."""
    unik = [p for p in dict.fromkeys(pengecoh) if p != benar]
    if len(unik) < 3:
        return None
    opsi = [benar, *unik[:3]]
    acak.shuffle(opsi)
    pilihan = {huruf: fmt(nilai) for huruf, nilai in zip(HURUF, opsi, strict=True)}
    return {
        "tingkat": tingkat,
        "pertanyaan": pertanyaan,
        "pilihan": pilihan,
        "jawaban": HURUF[opsi.index(benar)],
        "pembahasan": pembahasan,
    }


# ── Numerik ──────────────────────────────────────────────────────────
def _persen(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    persen = acak.choice({"mudah": [10, 20, 25, 50], "sedang": [15, 30, 40, 75],
                          "sulit": [12, 35, 45, 65]}[tingkat])
    basis = acak.randint(4, 40) * 20
    benar = basis * persen // 100
    if basis * persen % 100:
        return None
    return _susun(
        acak, tingkat, f"Berapakah {persen}% dari {basis}?", benar,
        [benar + 10, benar - 10, benar * 2, benar + 20],
        f"{persen}% x {basis} = {persen}/100 x {basis} = {benar}.",
    )


def _harga_beli(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    untung = acak.choice({"mudah": [10, 20, 25], "sedang": [20, 25, 40],
                          "sulit": [15, 30, 35]}[tingkat])
    beli = acak.randint(10, 90) * 20_000
    jual = beli * (100 + untung) // 100
    if beli * (100 + untung) % 100:
        return None
    return _susun(
        acak, tingkat,
        f"Sebuah barang dijual {_rp(jual)} dengan keuntungan {untung}%. "
        "Harga belinya adalah ...",
        beli,
        [jual - jual * untung // 100, beli + 20_000, beli - 20_000, beli + 40_000],
        f"Harga beli = harga jual / (1 + {untung}%) = {_rp(jual)} / "
        f"{_desimal((100 + untung) / 100)} = {_rp(beli)}.",
        fmt=_rp,
    )


def _rata_rata(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    n = acak.randint(4, 8)
    rata_awal = acak.randint(10, 40)
    dibuang = acak.randint(2, rata_awal - 1)
    total_awal = n * rata_awal
    sisa = total_awal - dibuang
    if sisa % (n - 1):
        return None
    rata_akhir = sisa // (n - 1)
    return _susun(
        acak, tingkat,
        f"Rata-rata {n} bilangan adalah {rata_awal}. Setelah satu bilangan dibuang, "
        f"rata-ratanya menjadi {rata_akhir}. Bilangan yang dibuang adalah ...",
        dibuang,
        [dibuang + 2, dibuang - 2, dibuang + 4, dibuang + 1],
        f"Total awal {n} x {rata_awal} = {total_awal}; total akhir {n - 1} x "
        f"{rata_akhir} = {sisa}; bilangan dibuang = {total_awal} - {sisa} = {dibuang}.",
    )


def _diskon(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    d1 = acak.choice([10, 20, 25, 30])
    harga = acak.randint(5, 50) * 20_000
    if tingkat == "sulit":
        d2 = acak.choice([10, 20])
        akhir = harga * (100 - d1) * (100 - d2) // 10_000
        if harga * (100 - d1) * (100 - d2) % 10_000:
            return None
        return _susun(
            acak, tingkat,
            f"Harga sebuah tas {_rp(harga)} mendapat diskon {d1}% lalu diskon lagi "
            f"{d2}% dari harga setelah diskon pertama. Harga akhirnya adalah ...",
            akhir,
            [harga * (100 - d1 - d2) // 100, akhir + 10_000, akhir - 10_000,
             harga * (100 - d1) // 100],
            f"Setelah diskon {d1}%: {_rp(harga * (100 - d1) // 100)}; setelah diskon "
            f"{d2}%: {_rp(akhir)}. Diskon bertingkat tidak sama dengan diskon "
            f"{d1 + d2}%.",
            fmt=_rp,
        )
    akhir = harga * (100 - d1) // 100
    if harga * (100 - d1) % 100:
        return None
    return _susun(
        acak, tingkat,
        f"Harga sebuah buku {_rp(harga)} didiskon {d1}%. Harga yang dibayar adalah ...",
        akhir,
        [harga * d1 // 100, akhir + 10_000, akhir - 10_000, harga - d1 * 1_000],
        f"Potongan = {d1}% x {_rp(harga)} = {_rp(harga * d1 // 100)}; dibayar = "
        f"{_rp(harga)} - {_rp(harga * d1 // 100)} = {_rp(akhir)}.",
        fmt=_rp,
    )


def _kecepatan(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    v = acak.choice([40, 50, 60, 70, 80])
    jam = acak.randint(2, 5)
    if tingkat == "mudah":
        jarak = v * jam
        return _susun(
            acak, tingkat,
            f"Sebuah mobil melaju {v} km/jam selama {jam} jam. Jarak yang ditempuh ...",
            jarak, [jarak + v, jarak - v, jarak + 10, v + jam],
            f"Jarak = kecepatan x waktu = {v} x {jam} = {jarak} km.",
            fmt=lambda x: f"{x} km",
        )
    menit = acak.choice([30, 90, 150]) if tingkat == "sulit" else 60 * jam
    jarak = v * menit // 60
    if v * menit % 60:
        return None
    return _susun(
        acak, tingkat,
        f"Jarak dua kota {jarak} km. Bila ditempuh dengan kecepatan {v} km/jam, "
        "waktu tempuhnya adalah ...",
        menit, [menit + 30, menit - 30 if menit > 30 else menit + 60, menit + 60,
                menit * 2],
        f"Waktu = jarak / kecepatan = {jarak} / {v} = {_desimal(menit / 60)} jam "
        f"= {menit} menit.",
        fmt=lambda x: f"{x} menit",
    )


# ── Logika ───────────────────────────────────────────────────────────
def _deret_aritmetika(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    a, b = acak.randint(1, 30), acak.randint(2, 9)
    deret = [a + b * i for i in range(5)]
    benar = a + b * 5
    return _susun(
        acak, tingkat, f"Lanjutkan deret: {', '.join(map(str, deret))}, ...",
        benar, [benar + 1, benar - 1, benar + b],
        f"Setiap suku bertambah {b}, maka {deret[-1]} + {b} = {benar}.",
    )


def _deret_selisih_naik(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    a, d, k = acak.randint(1, 10), acak.randint(1, 4), acak.randint(1, 3)
    deret, selisih = [a], d
    for _ in range(5):
        deret.append(deret[-1] + selisih)
        selisih += k
    benar, tampil = deret[-1], deret[:-1]
    return _susun(
        acak, tingkat, f"Lanjutkan deret: {', '.join(map(str, tampil))}, ...",
        benar, [benar + k, benar - k, benar + 2 * k + 1, benar - 1],
        f"Selisih antarsuku bertambah {k} setiap langkah "
        f"({', '.join(str(tampil[i + 1] - tampil[i]) for i in range(len(tampil) - 1))}"
        f", ...). Suku berikutnya {benar}.",
    )


def _deret_kali(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    a, r = acak.randint(1, 5), acak.choice([2, 3])
    deret = [a * r**i for i in range(5)]
    benar = a * r**5
    return _susun(
        acak, tingkat, f"Lanjutkan deret: {', '.join(map(str, deret))}, ...",
        benar, [benar + deret[-1], benar - r, deret[-1] + r, benar + 1],
        f"Setiap suku dikali {r}, maka {deret[-1]} x {r} = {benar}.",
    )


def _urutan_umur(acak: random.Random, tingkat: str) -> dict[str, Any] | None:
    nama = acak.sample(["Andi", "Budi", "Citra", "Dina", "Eka", "Fajar"], 4)
    # nama[0] > nama[1] > nama[2] > nama[3] (urutan sebenarnya, lalu diacak pernyataannya)
    pernyataan = [
        f"{nama[0]} lebih tua dari {nama[1]}.",
        f"{nama[2]} lebih tua dari {nama[3]}.",
        f"{nama[1]} lebih tua dari {nama[2]}.",
    ]
    acak.shuffle(pernyataan)
    return _susun(
        acak, tingkat,
        " ".join(pernyataan) + " Siapakah yang paling muda?",
        nama[3], [nama[0], nama[1], nama[2]],
        f"Urutan dari tertua: {nama[0]} > {nama[1]} > {nama[2]} > {nama[3]}, "
        f"jadi yang paling muda {nama[3]}.",
    )


GENERATOR: dict[str, list[Callable[[random.Random, str], dict[str, Any] | None]]] = {
    "numerik": [_persen, _harga_beli, _rata_rata, _diskon, _kecepatan],
    "logika": [_deret_aritmetika, _deret_selisih_naik, _deret_kali, _urutan_umur],
}


def buat_soal_acak(kategori: str, tingkat: str, acak: random.Random | None = None) -> (
    dict[str, Any] | None
):
    """Satu soal acak untuk kategori numerik/logika; None bila tidak didukung."""
    pembuat = GENERATOR.get(kategori)
    if not pembuat:
        return None
    acak = acak or random.Random()
    for _ in range(20):  # coba lagi bila angka acak tidak menghasilkan soal bulat
        soal = acak.choice(pembuat)(acak, tingkat)
        if soal is not None:
            return soal
    return None
