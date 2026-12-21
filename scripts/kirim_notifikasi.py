"""Kirim notifikasi email (deadline beasiswa & tenggat kegiatan).

Dipakai oleh penjadwal (Windows Task Scheduler / cron) sekali sehari:

    python scripts/kirim_notifikasi.py
    python scripts/kirim_notifikasi.py --ambang 7,3 --jenis beasiswa

Keluar dengan kode 1 bila ada pengiriman yang gagal, supaya penjadwal tahu.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AKAR))

from backend.db import init_db  # noqa: E402
from backend.notifications.service import (  # noqa: E402
    AMBANG_BAWAAN,
    kirim_notifikasi_beasiswa,
    kirim_pengingat_kegiatan,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Kirim notifikasi email")
    parser.add_argument("--ambang", default=",".join(str(n) for n in AMBANG_BAWAAN))
    parser.add_argument(
        "--jenis", default="semua", choices=["semua", "beasiswa", "kegiatan"]
    )
    args = parser.parse_args()

    batas = tuple(
        int(bagian) for bagian in str(args.ambang).split(",") if bagian.strip().isdigit()
    ) or AMBANG_BAWAAN

    init_db()
    print(f"ambang pengingat: {batas} hari")

    gagal = 0
    if args.jenis in {"semua", "beasiswa"}:
        hasil = kirim_notifikasi_beasiswa(batas)
        print(f"beasiswa : {hasil['action']} ({hasil.get('jumlah', 0)} item)")
        if hasil.get("pesan"):
            print(f"           {hasil['pesan']}")
        if hasil.get("error"):
            print(f"           error: {hasil['error']}")
        gagal += int(hasil.get("gagal", 0))

    if args.jenis in {"semua", "kegiatan"}:
        hasil = kirim_pengingat_kegiatan(batas)
        print(f"kegiatan : {hasil['action']} ({hasil.get('jumlah', 0)} item)")
        if hasil.get("pesan"):
            print(f"           {hasil['pesan']}")
        if hasil.get("error"):
            print(f"           error: {hasil['error']}")
        gagal += int(hasil.get("gagal", 0))

    return 1 if gagal else 0


if __name__ == "__main__":
    raise SystemExit(main())
