"""Mengunduh halaman web lalu mengambil teksnya (tanpa JavaScript rendering)."""

from __future__ import annotations

import logging
import re
from html import unescape
from typing import Any

import httpx

from shared.exceptions import AppError

try:  # pragma: no cover - bergantung lingkungan
    from bs4 import BeautifulSoup
except ModuleNotFoundError:  # pragma: no cover
    BeautifulSoup = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "id,en;q=0.8",
}

_SPASI = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]+>")
_BLOK = re.compile(
    r"(?is)<(script|style|noscript|header|footer|nav|form)[^>]*>.*?</\1>"
)


def _teks_tanpa_bs4(html: str) -> str:
    """Cadangan bila beautifulsoup4 tidak tersedia (regex sederhana)."""
    bersih = _BLOK.sub(" ", html)
    return _SPASI.sub(" ", unescape(_TAG.sub(" ", bersih))).strip()


class FetchError(AppError):
    code = "fetch_error"
    status_code = 502


async def ambil_teks(
    url: str,
    *,
    timeout: float = 20.0,
    max_chars: int = 12000,
) -> str:
    """Ambil teks halaman yang sudah dibersihkan dari script/style/navigasi."""
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        ) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise FetchError(f"Gagal membuka {url}: {exc}") from exc

    if response.status_code >= 400:
        raise FetchError(f"{url} membalas HTTP {response.status_code}.")

    if BeautifulSoup is None:
        return _teks_tanpa_bs4(response.text)[:max_chars]

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "form"]):
        tag.decompose()

    teks = _SPASI.sub(" ", soup.get_text(" ", strip=True))
    return teks[:max_chars]


async def ambil_halaman(url: str, *, timeout: float = 20.0, max_chars: int = 12000) -> dict[str, Any]:
    """Ambil teks sekaligus judul halaman."""
    teks = await ambil_teks(url, timeout=timeout, max_chars=max_chars)
    return {"url": url, "text": teks}
