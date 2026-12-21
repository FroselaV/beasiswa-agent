"""Isi katalog beasiswa & kampus dari data/*.json ke SQLite.

Seed bersifat idempotent dan otomatis: bila isi file JSON berubah, katalog
diganti pada startup berikutnya (versi dihitung dari hash isi file).
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backend.db.database import connection
from backend.db.repositories import (
    count_scholarships,
    count_universities,
    replace_scholarships,
    replace_sources,
    replace_universities,
)
from shared.schemas import Scholarship, University

logger = logging.getLogger(__name__)

SCHOLARSHIP_FILE = "scholarships.json"
UNIVERSITY_FILE = "universities.json"
SOURCE_FILE = "scholarship_sources.json"


def _baca(path: Path, key: str) -> list[dict[str, Any]]:
    if not path.exists():
        logger.warning("Berkas katalog tidak ditemukan: %s", path)
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        logger.error("JSON katalog rusak (%s): %s", path.name, exc)
        return []
    return list(data.get(key) or [])


def _versi(berkas: list[Path]) -> str:
    h = hashlib.sha256()
    for path in berkas:
        h.update(path.read_bytes() if path.exists() else b"")
    return h.hexdigest()[:16]


def seed_sources(db: Path | str | None = None) -> dict[str, Any]:
    """Isi daftar halaman resmi yang diperiksa saat pengecekan beasiswa."""
    from backend.core.config import get_settings

    path = get_settings().data_dir / SOURCE_FILE
    sumber = _baca(path, "sources")
    if not sumber:
        return {"sources": 0}
    return {"sources": replace_sources(sumber)}


def seed_catalog(db: Path | str | None = None) -> dict[str, Any]:
    """Pastikan katalog di database sesuai dengan isi data/*.json."""
    from backend.core.config import get_settings

    data_dir = get_settings().data_dir
    sch_path = data_dir / SCHOLARSHIP_FILE
    uni_path = data_dir / UNIVERSITY_FILE

    versi_baru = _versi([sch_path, uni_path])

    with connection(db) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'catalog_version'").fetchone()

    versi_lama = row["value"] if row else None
    if versi_lama == versi_baru and count_scholarships() > 0 and count_universities() > 0:
        return {
            "seeded": False,
            "reason": "katalog sudah sesuai",
            "scholarships": count_scholarships(),
            "universities": count_universities(),
        }

    scholarships: list[Scholarship] = []
    for item in _baca(sch_path, "scholarships"):
        try:
            scholarships.append(Scholarship(**item))
        except ValidationError as exc:
            logger.error("Beasiswa dilewati (data tidak sah): %s", exc)

    universities: list[University] = []
    for item in _baca(uni_path, "universities"):
        try:
            universities.append(University(**item))
        except ValidationError as exc:
            logger.error("Kampus dilewati (data tidak sah): %s", exc)

    if scholarships:
        replace_scholarships(scholarships)
    if universities:
        replace_universities(universities)

    with connection(db) as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('catalog_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (versi_baru,),
        )

    return {
        "seeded": True,
        "scholarships": len(scholarships),
        "universities": len(universities),
        "programs": sum(len(kampus.programs) for kampus in universities),
    }
