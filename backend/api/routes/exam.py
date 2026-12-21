"""Router latihan ujian beasiswa (Agent 4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.exam_agent.tools import (
    ganti_soal,
    hapus_riwayat,
    kumpulkan_jawaban,
    mulai_latihan,
    reset_riwayat,
    riwayat_latihan,
)
from shared.constants import EXAM_CATEGORIES, EXAM_DEFAULT_QUESTIONS, EXAM_LEVELS
from shared.exceptions import NotFoundError

router = APIRouter(prefix="/exam", tags=["exam"])


@router.post("/start", summary="Mulai sesi latihan soal")
async def start(
    kategori: str = "campuran",
    tingkat: str = "sedang",
    jumlah: int = EXAM_DEFAULT_QUESTIONS,
) -> dict[str, Any]:
    return await mulai_latihan(kategori=kategori, tingkat=tingkat, jumlah=jumlah)


@router.post("/{session_id}/submit", summary="Kumpulkan jawaban & nilai otomatis")
async def submit(
    session_id: str, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    jawaban = (payload or {}).get("jawaban") or {}
    hasil = await kumpulkan_jawaban(session_id, jawaban)
    if hasil.get("action") == "no_session":
        raise NotFoundError(hasil.get("error") or "Sesi latihan tidak ditemukan.")
    return hasil


@router.get("/history", summary="Riwayat latihan")
async def history(limit: int = 5) -> dict[str, Any]:
    return riwayat_latihan(limit=limit)


@router.delete("/history", summary="Reset (hapus semua) riwayat latihan")
async def reset_history() -> dict[str, Any]:
    return reset_riwayat()


@router.delete("/history/{session_id}", summary="Hapus satu riwayat latihan")
async def delete_history(session_id: str) -> dict[str, Any]:
    hasil = hapus_riwayat(session_id)
    if hasil.get("action") == "no_session":
        raise NotFoundError(hasil.get("error") or "Sesi latihan tidak ditemukan.")
    return hasil


@router.get("/options", summary="Pilihan kategori & tingkat")
async def options() -> dict[str, Any]:
    return {"kategori": EXAM_CATEGORIES, "tingkat": EXAM_LEVELS}


@router.post("/{session_id}/replace", summary="Ganti soal lewat prompt (latihan berjalan)")
async def replace(session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = payload or {}
    return await ganti_soal(
        nomor=data.get("nomor"),
        permintaan=str(data.get("permintaan") or "")[:300],
        session_id=session_id,
    )
