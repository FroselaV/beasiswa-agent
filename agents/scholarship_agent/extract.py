"""Ekstraksi data beasiswa dari teks halaman memakai LLM, lalu validasi ketat.

Pemisahan tugas: LLM hanya mengubah teks menjadi struktur; keputusan "layak
masuk katalog" diambil oleh aturan di `validasi_kandidat` dan oleh manusia.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Any

from shared.constants import DEGREE_LEVELS
from shared.llm import LLMClient
from shared.utils import clamp, normalize

logger = logging.getLogger(__name__)

SISTEM = (
    "Kamu asisten yang mengubah halaman web beasiswa menjadi data terstruktur. "
    "Aturan:\n"
    "1. Hanya ambil beasiswa yang BENAR-BENAR disebut di halaman itu. Jangan mengarang.\n"
    "2. Bila sebuah field tidak ada di halaman, gunakan null (jangan menebak).\n"
    "3. Balas HANYA JSON array, tanpa penjelasan, tanpa blok kode.\n"
    "4. Maksimal 5 beasiswa per halaman.\n"
    "5. Format tiap item:\n"
    '{"name": str, "provider": str, "country": str, "degree_levels": [str], '
    '"fields": [str], "min_gpa": number, "funding": str, "deadline": "YYYY-MM-DD"|null, '
    '"requirements": [str], "benefits": [str], "language_requirement": str|null, '
    '"confidence": number, "notes": str}\n'
    "6. degree_levels hanya boleh dari: D3, D4, S1, S2, S3.\n"
    "7. fields gunakan [\"semua\"] bila beasiswa terbuka untuk semua bidang.\n"
    "8. country: negara pemberi/penyelenggara (mis. Indonesia, Amerika Serikat, "
    "Luar Negeri)."
)

_FENCE = re.compile(r"```(?:json)?|```", re.IGNORECASE)


def _parse_json(teks: str) -> list[dict[str, Any]]:
    bersih = _FENCE.sub(" ", teks or "").strip()
    awal = bersih.find("[")
    akhir = bersih.rfind("]")
    if awal == -1 or akhir == -1 or akhir < awal:
        return []
    try:
        data = json.loads(bersih[awal : akhir + 1])
    except json.JSONDecodeError:
        logger.warning("Balasan LLM bukan JSON yang sah: %s", bersih[:160])
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _teks_atau_none(nilai: Any) -> str | None:
    if nilai is None:
        return None
    teks = str(nilai).strip()
    return teks or None


def _daftar(nilai: Any, *, batas: int = 8) -> list[str]:
    if not isinstance(nilai, list):
        return []
    hasil = [str(item).strip() for item in nilai if str(item).strip()]
    return hasil[:batas]


def validasi_kandidat(item: dict[str, Any], *, sumber_url: str | None = None) -> dict[str, Any] | None:
    """Kembalikan kandidat yang sudah bersih, atau None bila tidak layak.

    Penolakan di sini mencegah sampah masuk staging: nama kosong, deadline
    lewat, IPK mustahil, atau halaman yang ternyata bukan tentang beasiswa.
    """
    if not isinstance(item, dict):
        return None

    nama = _teks_atau_none(item.get("name"))
    penyedia = _teks_atau_none(item.get("provider"))
    if not nama or not penyedia or len(nama) < 4 or len(penyedia) < 3:
        return None

    # Penjaga: harus benar-benar tampak seperti beasiswa.
    gabungan = normalize(f"{nama} {penyedia}")
    if not any(kata in gabungan for kata in ("beasiswa", "scholarship", "fellowship", "bursary", "grant")):
        return None

    jenjang = [
        str(item).strip().upper()
        for item in (item.get("degree_levels") or [])
        if str(item).strip().upper() in DEGREE_LEVELS
    ]

    bidang = _daftar(item.get("fields"), batas=6) or ["semua"]

    try:
        min_gpa = float(item.get("min_gpa") or 0)
    except (TypeError, ValueError):
        min_gpa = 0.0
    if not 0.0 <= min_gpa <= 4.0:
        return None

    deadline = _teks_atau_none(item.get("deadline"))
    if deadline:
        try:
            tanggal = date.fromisoformat(deadline[:10])
        except ValueError:
            return None
        if tanggal < date.today():
            return None  # sudah ditutup, tidak berguna
        deadline = tanggal.isoformat()

    try:
        confidence = clamp(float(item.get("confidence") or 0.5))
    except (TypeError, ValueError):
        confidence = 0.5

    return {
        "name": nama,
        "provider": penyedia,
        "country": _teks_atau_none(item.get("country")) or "Lainnya",
        "degree_levels": jenjang or ["S1"],
        "fields": bidang,
        "min_gpa": min_gpa,
        "funding": _teks_atau_none(item.get("funding")) or "",
        "deadline": deadline,
        "requirements": _daftar(item.get("requirements")),
        "benefits": _daftar(item.get("benefits")),
        "language_requirement": _teks_atau_none(item.get("language_requirement")),
        "source_url": sumber_url,
        "confidence": confidence / 100.0 if confidence > 1 else confidence,
        "notes": _teks_atau_none(item.get("notes")),
        "raw": item,
    }


async def ekstrak_beasiswa(
    llm: LLMClient,
    *,
    teks: str,
    url: str,
    judul: str | None = None,
    max_items: int = 5,
) -> list[dict[str, Any]]:
    """Minta LLM mengekstrak beasiswa dari teks halaman, lalu validasi."""
    if not llm.is_configured or not teks.strip():
        return []

    permintaan = (
        f"URL: {url}\n"
        f"Judul halaman: {judul or '-'}\n\n"
        f"TEKS HALAMAN:\n{teks[:3500]}\n\n"
        f"Ambil maksimal {max_items} beasiswa dari halaman di atas. Balas JSON array saja."
    )

    balasan = await llm.chat(
        [
            {"role": "system", "content": SISTEM},
            {"role": "user", "content": permintaan},
        ],
        temperature=0.1,
    )

    hasil: list[dict[str, Any]] = []
    for item in _parse_json(balasan.content)[:max_items]:
        bersih = validasi_kandidat(item, sumber_url=url)
        if bersih is None:
            logger.info("Kandidat ditolak validasi: %s", str(item)[:120])
            continue
        hasil.append(bersih)
    return hasil
