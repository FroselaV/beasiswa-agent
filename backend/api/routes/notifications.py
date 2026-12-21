"""Router notifikasi email (deadline beasiswa & pengingat kegiatan)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.notifications.service import (
    AMBANG_BAWAAN,
    kandidat_beasiswa,
    kandidat_kegiatan,
    kirim_notifikasi_beasiswa,
    kirim_pengingat_kegiatan,
    status_notifikasi,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _ambang(nilai: str | None) -> tuple[int, ...]:
    """Terima "7,3" atau "7" dari query string."""
    if not nilai:
        return AMBANG_BAWAAN
    hasil = []
    for bagian in str(nilai).split(","):
        bagian = bagian.strip()
        if bagian.isdigit() and int(bagian) > 0:
            hasil.append(int(bagian))
    return tuple(hasil) or AMBANG_BAWAAN


@router.get("/status", summary="Status konfigurasi & antrean notifikasi")
async def status() -> dict[str, Any]:
    return status_notifikasi()


@router.get("/candidates", summary="Daftar beasiswa/kegiatan yang akan dinotifikasi")
async def candidates(jenis: str = "beasiswa", ambang: str | None = None) -> dict[str, Any]:
    batas = _ambang(ambang)
    items = (
        kandidat_beasiswa(batas)
        if jenis != "kegiatan"
        else kandidat_kegiatan(batas)
    )
    return {"jenis": jenis, "ambang": list(batas), "count": len(items), "items": items}


@router.post("/scholarship", summary="Kirim email pengingat deadline beasiswa")
async def kirim_beasiswa(ambang: str | None = None) -> dict[str, Any]:
    return kirim_notifikasi_beasiswa(_ambang(ambang))


@router.post("/activities", summary="Kirim email pengingat tenggat kegiatan")
async def kirim_kegiatan(ambang: str | None = None) -> dict[str, Any]:
    return kirim_pengingat_kegiatan(_ambang(ambang))


@router.post("/all", summary="Kirim semua pengingat")
async def kirim_semua(ambang: str | None = None) -> dict[str, Any]:
    batas = _ambang(ambang)
    return {
        "beasiswa": kirim_notifikasi_beasiswa(batas),
        "kegiatan": kirim_pengingat_kegiatan(batas),
    }
