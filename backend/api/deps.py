"""Dependency FastAPI: objek yang dipakai bersama antar route."""

from __future__ import annotations

from functools import lru_cache

from backend.orchestration.orchestrator import Orchestrator


@lru_cache(maxsize=1)
def get_orchestrator() -> Orchestrator:
    """Satu Orchestrator (dan satu graph) untuk seluruh aplikasi."""
    return Orchestrator()
