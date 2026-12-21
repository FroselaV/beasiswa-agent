"""Router kesehatan aplikasi."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.registry import available_agents
from backend.core.config import get_settings
from backend.db import repositories as repo

router = APIRouter(tags=["health"])


@router.get("/health", summary="Status aplikasi & jumlah data")
async def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "app_env": settings.app_env,
        "llm_provider": "mock" if not settings.llm_ready else settings.llm_provider,
        "llm_model": settings.llm_model if settings.llm_ready else None,
        "agents": available_agents(),
        "counts": {
            "students": len(repo.list_students()),
            "scholarships": repo.count_scholarships(),
            "universities": repo.count_universities(),
            "programs": repo.count_programs(),
        },
    }
