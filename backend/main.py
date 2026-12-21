"""Titik masuk aplikasi FastAPI.

Jalankan dengan:
    uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from hashlib import sha256
import re

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import (
    auth,
    agents,
    campus,
    chat,
    exam,
    finance,
    graph,
    health,
    notifications,
    productivity,
    scholarships,
    students,
)
from backend.core.config import get_settings
from backend.core.logging import configure_logging
from backend.db import init_db, repositories as repo
from backend.notifications import scheduler
from shared.exceptions import AppError

logger = logging.getLogger(__name__)

API_PREFIX = "/api"

_PUBLIC_GETS = {
    "/api/health",
    "/api/agents",
    "/api/graph",
    "/api/graph/mermaid",
    "/api/scholarships",
    "/api/scholarships/summary",
    "/api/universities",
    "/api/programs",
    "/api/students/minat-options",
    "/api/students/keterampilan-options",
    "/api/students/negara-options",
}


def _public_request(request: Request) -> bool:
    path = request.url.path
    if request.method == "OPTIONS":
        return True
    if path in {"/api/auth/register", "/api/auth/login"}:
        return True
    if request.method == "GET" and path in _PUBLIC_GETS:
        return True
    if request.method == "GET" and re.fullmatch(r"/api/(scholarships|universities|programs)/[^/]+", path):
        return True
    return not path.startswith("/api/")


class AuthContextMiddleware:
    """Validasi token dan pasang konteks mahasiswa pada request yang sama."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive=receive)
        if _public_request(request):
            await self.app(scope, receive, send)
            return
        header = request.headers.get("Authorization", "")
        scheme, _, credential = header.partition(" ")
        if scheme.casefold() != "bearer" or not credential:
            response = JSONResponse(status_code=401, content={"detail": "Masuk terlebih dahulu untuk melanjutkan."})
            await response(scope, receive, send)
            return
        token_hash = sha256(credential.encode()).hexdigest()
        session = repo.get_auth_session(token_hash)
        if not session:
            response = JSONResponse(status_code=401, content={"detail": "Sesi tidak valid atau kedaluwarsa. Silakan masuk kembali."})
            await response(scope, receive, send)
            return
        session["token_hash"] = token_hash
        scope.setdefault("state", {})
        scope["state"]["auth_session"] = session
        context_token = repo.set_active_student_id(session["student_id"])
        try:
            await self.app(scope, receive, send)
        finally:
            repo.reset_active_student_id(context_token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging("INFO" if settings.app_env == "production" else "DEBUG")

    path = init_db()
    logger.info(
        "Aplikasi siap | db=%s | llm=%s | cors=%s",
        path,
        settings.llm_provider if settings.llm_ready else "mock",
        settings.cors_list,
    )
    tugas_notifikasi: asyncio.Task | None = None
    if settings.notifikasi_otomatis and settings.notifikasi_email_aktif:
        tugas_notifikasi = asyncio.create_task(scheduler.loop_otomatis())
        logger.info(
            "Penjadwal notifikasi otomatis aktif | interval=%s menit | harian kegiatan=%s hari",
            settings.notifikasi_interval_menit,
            settings.notifikasi_harian_kegiatan,
        )

    yield

    if tugas_notifikasi is not None:
        tugas_notifikasi.cancel()
        try:
            await tugas_notifikasi
        except asyncio.CancelledError:
            pass
    logger.info("Aplikasi berhenti")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Multi-agent berbasis LangGraph: profil & pengembangan mahasiswa, "
            "rekomendasi beasiswa, serta informasi kampus & program studi."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(AuthContextMiddleware)

    for module in (auth, health, chat, agents, students, scholarships, campus, exam, productivity, finance, notifications, graph):
        app.include_router(module.router, prefix=API_PREFIX)

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        logger.warning("Error aplikasi: %s", exc.message)
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.get("/", tags=["health"], summary="Info singkat")
    async def root() -> dict[str, str]:
        return {
            "app": settings.app_name,
            "docs": "/docs",
            "health": f"{API_PREFIX}/health",
            "framework": "langgraph",
        }

    return app


app = create_app()
