"""Router kampus & program studi (Agent 3)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.campus_agent.tools import programs_for_profile
from agents.campus_agent.web import cari_kampus_online
from backend.db import repositories as repo
from shared.exceptions import NotFoundError

router = APIRouter(tags=["campus"])


@router.get("/universities", summary="Daftar universitas")
async def universities(country: str | None = None) -> list[dict[str, Any]]:
    items = repo.list_universities(country)
    peta: dict[str, list[dict[str, str]]] = {}
    for prodi in repo.list_programs():
        peta.setdefault(prodi.university_id, []).append(
            {"id": prodi.id, "name": prodi.name, "degree": prodi.degree}
        )

    return [
        {
            **item.model_dump(),
            "programs": peta.get(item.id, []),
        }
        for item in items
    ]


@router.get("/universities/{university_id}", summary="Detail universitas + prodi")
async def university_detail(university_id: str) -> dict[str, Any]:
    kampus = repo.get_university(university_id)
    if kampus is None:
        raise NotFoundError(f"Universitas '{university_id}' tidak ditemukan.")
    return kampus.model_dump()


@router.get("/programs", summary="Daftar program studi")
async def programs(university_id: str | None = None) -> list[dict[str, Any]]:
    items = repo.list_programs(university_id)
    return [
        {
            "id": prodi.id,
            "university_id": prodi.university_id,
            "name": prodi.name,
            "degree": prodi.degree,
            "faculty": prodi.faculty,
            "accreditation": prodi.accreditation,
            "jumlah_mata_kuliah": len(prodi.courses),
            "jumlah_karier": len(prodi.careers),
        }
        for prodi in items
    ]


@router.get("/programs/rekomendasi", summary="Prodi yang sesuai jurusan profil")
async def programs_for_me(limit: int = 10) -> dict[str, Any]:
    """Semua program studi yang cocok dengan jurusan di profil mahasiswa."""
    return await programs_for_profile(limit=limit)


@router.get("/programs/{program_id}", summary="Kurikulum & prospek karier prodi")
async def program_detail(program_id: str) -> dict[str, Any]:
    prodi = repo.get_program(program_id)
    if prodi is None:
        raise NotFoundError(f"Program studi '{program_id}' tidak ditemukan.")
    return prodi.model_dump()


@router.post("/campus/search", summary="Cari kampus & prodi di internet (Tavily)")
async def campus_search(
    nama_kampus: str | None = None,
    prodi: str | None = None,
    jenjang: str | None = None,
    limit: int = 2,
) -> dict[str, Any]:
    """Telusuri internet, ekstrak data kampus, simpan sebagai kandidat."""
    return await cari_kampus_online(
        nama_kampus=nama_kampus, prodi=prodi, jenjang=jenjang, limit=limit
    )


@router.get("/campus/candidates", summary="Kandidat kampus menunggu persetujuan")
async def campus_candidates(status: str | None = "pending") -> list[dict[str, Any]]:
    return repo.list_campus_candidates(status=status)


@router.post("/campus/candidates/{candidate_id}/approve", summary="Setujui kandidat kampus")
async def campus_approve(candidate_id: str) -> dict[str, Any]:
    universitas = repo.approve_campus_candidate(candidate_id)
    if universitas is None:
        raise NotFoundError(
            f"Kandidat '{candidate_id}' tidak ada atau sudah diproses."
        )
    return {
        "ok": True,
        "university": universitas.name,
        "programs": len(universitas.programs),
    }


@router.post("/campus/candidates/{candidate_id}/reject", summary="Tolak kandidat kampus")
async def campus_reject(candidate_id: str) -> dict[str, Any]:
    return {"ok": repo.reject_campus_candidate(candidate_id)}
