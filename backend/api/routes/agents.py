"""Router daftar agent."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from agents.registry import list_agents_info

router = APIRouter(tags=["agents"])


@router.get("/agents", summary="Daftar agent beserta tool-nya")
async def agents() -> list[dict[str, Any]]:
    return list_agents_info()
