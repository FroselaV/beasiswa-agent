"""Penjadwal notifikasi otomatis di dalam aplikasi.

Dijalankan sebagai background task saat aplikasi start (lihat backend/main.py).
Tugasnya: setiap `notifikasi_interval_menit`, periksa apakah ada beasiswa/kegiatan
yang perlu diingatkan, lalu kirim email.

Aman dijalankan berulang karena pengiriman dijaga tabel notification_log:
  - beasiswa : sekali per (beasiswa, ambang H-7/H-3)
  - kegiatan : sekali per (kegiatan, sisa hari) -> efektif harian sampai hari-H
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from backend.core.config import get_settings
from backend.notifications.service import (
    kirim_notifikasi_beasiswa,
    kirim_pengingat_kegiatan,
)

logger = logging.getLogger(__name__)

#: Jeda sebelum pemeriksaan pertama, memberi waktu aplikasi siap.
TUNDA_AWAL_DETIK = 20


def jalankan_sekali() -> dict[str, Any]:
    """Periksa & kirim semua pengingat sekarang. Mengembalikan ringkasan."""
    settings = get_settings()
    ringkasan: dict[str, Any] = {
        "waktu": datetime.now().isoformat(timespec="seconds"),
        "aktif": bool(settings.notifikasi_otomatis),
        "smtp_ready": bool(settings.smtp_ready),
    }

    if not settings.notifikasi_email_aktif:
        ringkasan["pesan"] = "notifikasi email dimatikan"
        return ringkasan

    try:
        beasiswa = kirim_notifikasi_beasiswa()
        ringkasan["beasiswa"] = {
            "action": beasiswa.get("action"),
            "jumlah": beasiswa.get("jumlah", 0),
            "terkirim": beasiswa.get("terkirim", 0),
            "simulasi": beasiswa.get("simulasi", 0),
        }
    except Exception as exc:  # noqa: BLE001 - penjadwal tidak boleh mati
        logger.exception("Notifikasi beasiswa gagal")
        ringkasan["beasiswa"] = {"action": "error", "error": str(exc)}

    try:
        kegiatan = kirim_pengingat_kegiatan()
        ringkasan["kegiatan"] = {
            "action": kegiatan.get("action"),
            "jumlah": kegiatan.get("jumlah", 0),
            "terkirim": kegiatan.get("terkirim", 0),
            "simulasi": kegiatan.get("simulasi", 0),
            "harian": True,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pengingat kegiatan gagal")
        ringkasan["kegiatan"] = {"action": "error", "error": str(exc)}

    logger.info("Pemeriksaan notifikasi otomatis: %s", ringkasan)
    return ringkasan


async def loop_otomatis() -> None:
    """Loop tak terbatas: cek & kirim setiap interval."""
    settings = get_settings()
    interval = max(5, int(settings.notifikasi_interval_menit))

    await asyncio.sleep(TUNDA_AWAL_DETIK)
    logger.info("Penjadwal notifikasi aktif (interval %s menit)", interval)

    while True:
        try:
            jalankan_sekali()
        except asyncio.CancelledError:  # pragma: no cover - saat shutdown
            raise
        except Exception:  # noqa: BLE001
            logger.exception("Penjadwal notifikasi gagal satu putaran")

        await asyncio.sleep(interval * 60)
