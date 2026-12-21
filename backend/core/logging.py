"""Konfigurasi logging aplikasi."""

from __future__ import annotations

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%H:%M:%S")
    )

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Library yang terlalu berisik (log tiap request HTTP ke Groq/Tavily).
    # Versi baru memakai nama httpx2/httpcore2; openai mencatat tiap request di DEBUG.
    for nama in ("httpx", "httpcore", "httpx2", "httpcore2", "openai", "uvicorn.access"):
        logging.getLogger(nama).setLevel(logging.WARNING)
