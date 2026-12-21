"""Router produktivitas & manajemen waktu (Agent 5)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.productivity_agent.tools import (
    daftar_aktivitas,
    deteksi_bentrok_jadwal,
    hapus_aktivitas,
    jadwal_mingguan,
    pengingat_tenggat,
    prioritas_aktivitas,
    selesaikan_aktivitas,
    tambah_aktivitas,
)
from shared.constants import ACTIVITY_TYPES, REMINDER_DAYS
from shared.exceptions import NotFoundError

router = APIRouter(prefix="/activities", tags=["activities"])


@router.post("", summary="Tambah kegiatan")
async def create(payload: dict[str, Any]) -> dict[str, Any]:
    hasil = await tambah_aktivitas(
        nama=str(payload.get("nama") or ""),
        jenis=str(payload.get("jenis") or "akademik"),
        mulai=payload.get("mulai"),
        selesai=payload.get("selesai"),
        tenggat=payload.get("tenggat"),
        kepentingan=int(payload.get("kepentingan") or 3),
        catatan=payload.get("catatan"),
        student_id=payload.get("student_id"),
    )
    if hasil.get("action") == "invalid":
        raise NotFoundError(hasil.get("error") or "Data kegiatan tidak sah.")
    return hasil


@router.get("", summary="Daftar kegiatan")
async def daftar(limit: int = 20, hanya_belum: bool = True) -> dict[str, Any]:
    return daftar_aktivitas(limit=limit, hanya_belum=hanya_belum)


@router.get("/options", summary="Jenis kegiatan yang tersedia")
async def options() -> dict[str, Any]:
    return {"jenis": ACTIVITY_TYPES, "reminder_days": REMINDER_DAYS}


@router.get("/priority", summary="Daftar prioritas kegiatan")
async def priority(limit: int = 10) -> dict[str, Any]:
    return prioritas_aktivitas(limit=limit)


@router.get("/conflicts", summary="Bentrokan jadwal & usulan ulang")
async def conflicts() -> dict[str, Any]:
    return deteksi_bentrok_jadwal()


@router.get("/schedule", summary="Jadwal per hari")
async def schedule(hari: int = 7) -> dict[str, Any]:
    return jadwal_mingguan(hari=hari)


@router.get("/reminders", summary="Pengingat tenggat")
async def reminders(hari: int = REMINDER_DAYS) -> dict[str, Any]:
    return pengingat_tenggat(hari=hari)


@router.post("/{activity_id}/done", summary="Tandai kegiatan selesai")
async def done(activity_id: str) -> dict[str, Any]:
    hasil = selesaikan_aktivitas(activity_id)
    if hasil.get("action") == "not_found":
        raise NotFoundError(hasil.get("error") or "Kegiatan tidak ditemukan.")
    return hasil


@router.delete("/{activity_id}", summary="Hapus kegiatan")
async def hapus(activity_id: str) -> dict[str, Any]:
    return hapus_aktivitas(activity_id)
