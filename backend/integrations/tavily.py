"""Klien Tavily: hanya untuk MENEMUKAN halaman beasiswa (discovery).

Tavily tidak mengekstrak data terstruktur; tugas itu dilakukan LLM pada teks
halaman yang sudah diunduh. Dengan pembagian ini, biaya pencarian tetap kecil
dan hasilnya bisa diverifikasi ke URL aslinya.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from shared.exceptions import AppError

logger = logging.getLogger(__name__)

ENDPOINT = "https://api.tavily.com/search"


class TavilyError(AppError):
    code = "tavily_error"
    status_code = 502


class TavilyClient:
    def __init__(self, api_key: str, *, timeout: float = 30.0) -> None:
        self.api_key = api_key
        self.timeout = timeout

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        depth: str = "basic",
    ) -> list[dict[str, Any]]:
        """Kembalikan daftar {url, title, content, score}."""
        payload = {
            "api_key": self.api_key,
            "query": query,
            "search_depth": depth,
            "max_results": max(1, min(int(max_results), 10)),
            "include_answer": False,
            "include_raw_content": False,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(ENDPOINT, json=payload)
        except httpx.HTTPError as exc:
            raise TavilyError(f"Tidak bisa menghubungi Tavily: {exc}") from exc

        if response.status_code == 401:
            raise TavilyError("Kunci Tavily ditolak (401). Periksa TAVILY_API_KEY.")
        if response.status_code == 429:
            raise TavilyError("Kuota Tavily habis (429). Coba lagi besok.")
        if response.status_code >= 400:
            raise TavilyError(f"Tavily membalas HTTP {response.status_code}.")

        try:
            data = response.json()
        except ValueError as exc:
            raise TavilyError("Balasan Tavily bukan JSON.") from exc

        hasil = []
        for item in data.get("results") or []:
            url = (item.get("url") or "").strip()
            if not url:
                continue
            hasil.append(
                {
                    "url": url,
                    "title": (item.get("title") or "").strip(),
                    "content": (item.get("content") or "").strip(),
                    "score": float(item.get("score") or 0),
                }
            )
        return hasil
