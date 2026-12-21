"""Router katalog beasiswa & rekomendasi (Agent 2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from agents.scholarship_agent.sync import sinkronkan, umur_jam
from agents.scholarship_agent.tools import (
    catalog_summary,
    recommend_scholarships,
    scholarship_deadlines,
)
from backend.core.config import get_settings
from backend.db import repositories as repo
from shared.exceptions import NotFoundError

router = APIRouter(prefix="/scholarships", tags=["scholarships"])


class RecommendRequest(BaseModel):
    #: None (atau 0) = tampilkan semua beasiswa yang cocok.
    limit: int | None = Field(default=None, ge=0, le=50)
    country: str | None = None
    degree: str | None = None
    student_id: str | None = None


@router.get("", summary="Katalog beasiswa")
async def scholarships(
    country: str | None = None,
    degree: str | None = None,
) -> list[dict[str, Any]]:
    items = repo.list_scholarships(degree=degree, country=country)
    return [item.model_dump() for item in items]


@router.get("/summary", summary="Klasifikasi katalog beasiswa")
async def summary() -> dict[str, Any]:
    return await catalog_summary()


@router.get("/deadlines", summary="Deadline terdekat")
async def deadlines(limit: int = 5) -> dict[str, Any]:
    return await scholarship_deadlines(limit=limit)


@router.post("/recommend", summary="Rekomendasi berdasarkan kecocokan profil")
async def recommend(payload: RecommendRequest) -> dict[str, Any]:
    return await recommend_scholarships(
        limit=payload.limit,
        country=payload.country,
        degree=payload.degree,
        student_id=payload.student_id,
    )


@router.post("/sync", summary="Cek beasiswa baru sekarang")
async def sync_now() -> dict[str, Any]:
    """Jalankan pengecekan katalog: cari halaman, ekstrak, simpan kandidat."""
    return await sinkronkan(trigger="manual")


@router.get("/sync-status", summary="Status pengecekan katalog")
async def sync_status() -> dict[str, Any]:
    settings = get_settings()
    return {
        "enabled": settings.scholarship_sync_enabled,
        "llm_ready": settings.llm_ready,
        "tavily_ready": settings.tavily_ready,
        "ttl_hours": settings.scholarship_sync_ttl_hours,
        "last_sync": repo.get_meta("last_scholarship_sync"),
        "hours_since": umur_jam(),
        "pending": repo.count_candidates("pending"),
        "sources": len(repo.list_sources()),
        "runs": repo.list_sync_runs(5),
    }


@router.get("/candidates", summary="Kandidat beasiswa menunggu persetujuan")
async def candidates(status: str | None = "pending") -> list[dict[str, Any]]:
    return repo.list_candidates(status)


@router.post("/candidates/{candidate_id}/approve", summary="Setujui kandidat")
async def approve(candidate_id: str) -> dict[str, Any]:
    hasil = repo.approve_candidate(candidate_id)
    if hasil is None:
        raise NotFoundError(f"Kandidat '{candidate_id}' tidak ditemukan atau sudah ditinjau.")
    return {"approved": True, "scholarship": hasil.model_dump()}


@router.post("/candidates/{candidate_id}/reject", summary="Tolak kandidat")
async def reject(candidate_id: str) -> dict[str, Any]:
    if not repo.reject_candidate(candidate_id):
        raise NotFoundError(f"Kandidat '{candidate_id}' tidak ditemukan atau sudah ditinjau.")
    return {"rejected": True, "candidate_id": candidate_id}


@router.get("/{scholarship_id}", summary="Detail satu beasiswa")
async def detail(scholarship_id: str) -> dict[str, Any]:
    item = repo.get_scholarship(scholarship_id)
    if item is None:
        raise NotFoundError(f"Beasiswa '{scholarship_id}' tidak ditemukan.")
    return item.model_dump()
