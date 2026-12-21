"""Sinkronisasi katalog beasiswa: temukan halaman -> ekstrak -> validasi -> staging.

Dipicu dua cara:
  - on_demand : otomatis saat user minta rekomendasi dan cache sudah kedaluwarsa
  - manual    : tombol "Cek beasiswa baru" di UI
  - daily     : task harian opsional (butuh backend hidup terus)

Hasil tidak langsung masuk katalog: disimpan sebagai kandidat `pending` supaya
manusia menyetujui lebih dulu.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any, Awaitable, Callable

from backend.core.config import get_settings
from backend.db import repositories as repo
from backend.integrations.tavily import TavilyClient, TavilyError
from backend.integrations.webpage import FetchError, ambil_teks
from shared.exceptions import LLMError
from shared.llm import LLMClient, get_llm
from shared.utils import normalize

from agents.scholarship_agent.extract import ekstrak_beasiswa

logger = logging.getLogger(__name__)

META_LAST_SYNC = "last_scholarship_sync"

Fetcher = Callable[..., Awaitable[str]]


def _queries() -> list[str]:
    tahun = date.today().year
    return [
        f"beasiswa {tahun} pendaftaran dibuka untuk mahasiswa Indonesia",
        f"beasiswa S1 S2 luar negeri {tahun} persyaratan deadline",
        f"info beasiswa terbaru {tahun} dalam negeri",
    ]


def umur_jam() -> float | None:
    """Berapa jam sejak sinkronisasi terakhir (None bila belum pernah)."""
    nilai = repo.get_meta(META_LAST_SYNC)
    if not nilai:
        return None
    try:
        terakhir = datetime.fromisoformat(nilai)
    except ValueError:
        return None
    return (datetime.now() - terakhir).total_seconds() / 3600.0


def perlu_sinkron(ttl_jam: int | None = None) -> bool:
    settings = get_settings()
    umur = umur_jam()
    batas = ttl_jam if ttl_jam is not None else settings.scholarship_sync_ttl_hours
    return umur is None or umur >= batas


async def sinkronkan(
    *,
    trigger: str = "manual",
    llm: LLMClient | None = None,
    fetcher: Fetcher | None = None,
    searcher: TavilyClient | None = None,
    max_sources: int | None = None,
) -> dict[str, Any]:
    """Jalankan satu putaran pengecekan katalog."""
    settings = get_settings()
    llm = llm or get_llm()
    fetcher = fetcher or ambil_teks
    batas = max_sources or settings.scholarship_sync_max_sources

    run_id = repo.create_sync_run(trigger)

    if not llm.is_configured:
        pesan = (
            "LLM belum dikonfigurasi (LLM_PROVIDER/LLM_API_KEY). Ekstraksi beasiswa "
            "butuh LLM; tanpa itu pengecekan tidak bisa dijalankan."
        )
        repo.finish_sync_run(run_id, status="failed", error=pesan)
        return {"ok": False, "run_id": run_id, "error": pesan}

    # ── 1. kumpulkan halaman yang akan diperiksa ────────────────────
    halaman: list[dict[str, str]] = [
        {"name": item["name"], "url": item["url"], "origin": "source"}
        for item in repo.list_sources(active_only=True)[:batas]
    ]

    if searcher is None and settings.tavily_ready and settings.tavily_api_key:
        searcher = TavilyClient(settings.tavily_api_key.get_secret_value())

    if searcher is not None:
        for query in _queries():
            try:
                temuan = await searcher.search(query, max_results=3)
            except TavilyError as exc:
                logger.warning("Pencarian gagal (%s): %s", query, exc.message)
                continue
            for item in temuan:
                if len(halaman) >= batas + 3:
                    break
                url = item["url"]
                if any(h["url"] == url for h in halaman):
                    continue
                halaman.append(
                    {"name": item.get("title") or url, "url": url, "origin": "search"}
                )

    # ── 2. ambil & ekstrak ─────────────────────────────────────────
    ditemukan: list[dict[str, Any]] = []
    baru: list[dict[str, Any]] = []
    halaman_ok = 0
    error_per_halaman: list[str] = []

    for item in halaman:
        try:
            teks = await asyncio.wait_for(fetcher(item["url"]), timeout=25)
        except (FetchError, asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
            logger.info("Lewati %s: %s", item["url"], exc)
            error_per_halaman.append(f"{item['url']}: {exc}")
            continue

        halaman_ok += 1
        try:
            hasil = await ekstrak_beasiswa(
                llm, teks=teks, url=item["url"], judul=item.get("name")
            )
        except LLMError as exc:
            # Kuota per menit (429) pada paket gratis: tunggu lalu coba sekali lagi.
            if "429" not in str(exc):
                logger.warning("Ekstraksi gagal di %s: %s", item["url"], exc)
                error_per_halaman.append(f"ekstraksi {item['url']}: {exc}")
                continue
            logger.warning("Kena rate limit LLM, menunggu 6 detik lalu mencoba ulang.")
            await asyncio.sleep(6)
            try:
                hasil = await ekstrak_beasiswa(
                    llm, teks=teks, url=item["url"], judul=item.get("name")
                )
            except Exception as exc2:  # noqa: BLE001
                logger.warning("Ekstraksi tetap gagal di %s: %s", item["url"], exc2)
                error_per_halaman.append(f"ekstraksi {item['url']}: {exc2}")
                continue
        except Exception as exc:  # noqa: BLE001 - LLM gagal tidak menggagalkan semua
            logger.warning("Ekstraksi gagal di %s: %s", item["url"], exc)
            error_per_halaman.append(f"ekstraksi {item['url']}: {exc}")
            continue

        ditemukan.extend(hasil)
        for kandidat in hasil:
            kandidat["notes"] = kandidat.get("notes") or f"dari {item['origin']}"
            candidate_id = repo.insert_candidate(kandidat)
            if candidate_id:
                kandidat["id"] = candidate_id
                baru.append(kandidat)

        for sumber in repo.list_sources(active_only=False):
            if sumber["url"] == item["url"]:
                repo.mark_source_checked(sumber["id"])
                break

        # Jeda kecil supaya tidak menabrak batas token per menit.
        await asyncio.sleep(1.5)

    # ── 3. tutup run ───────────────────────────────────────────────
    status = "ok" if halaman_ok else "failed"
    error = None if halaman_ok else ("Semua halaman gagal diambil. " + "; ".join(error_per_halaman[:3]))

    repo.finish_sync_run(
        run_id,
        status=status,
        sources_checked=len(halaman),
        pages_fetched=halaman_ok,
        candidates_found=len(ditemukan),
        candidates_new=len(baru),
        error=error,
    )
    if halaman_ok:
        repo.set_meta(META_LAST_SYNC, datetime.now().replace(microsecond=0).isoformat())

    return {
        "ok": status == "ok",
        "run_id": run_id,
        "trigger": trigger,
        "sources_checked": len(halaman),
        "pages_fetched": halaman_ok,
        "candidates_found": len(ditemukan),
        "candidates_new": len(baru),
        "pending_total": repo.count_candidates("pending"),
        "candidates": [
            {"id": item.get("id"), "name": item["name"], "provider": item["provider"],
             "deadline": item.get("deadline"), "source_url": item.get("source_url")}
            for item in baru
        ],
        "errors": error_per_halaman[:5],
        "error": error,
    }


async def pastikan_segar(
    *, llm: LLMClient | None = None, ttl_jam: int | None = None
) -> dict[str, Any] | None:
    """Cek katalog bila cache sudah kedaluwarsa (dipanggil dari agent).

    Selalu aman dipanggil: kegagalan apa pun hanya dicatat, rekomendasi tetap
    memakai katalog yang ada.
    """
    settings = get_settings()
    if not settings.scholarship_sync_enabled:
        return None
    if not perlu_sinkron(ttl_jam):
        return None

    # Tanpa LLM, tidak ada yang bisa mengekstrak halaman -- jangan buat run kosong.
    llm = llm or get_llm()
    if not llm.is_configured:
        return None

    try:
        return await asyncio.wait_for(
            sinkronkan(trigger="on_demand", llm=llm), timeout=75
        )
    except asyncio.TimeoutError:
        logger.warning("Sinkronisasi on-demand melebihi batas waktu; memakai katalog lama.")
    except Exception:  # noqa: BLE001
        logger.exception("Sinkronisasi on-demand gagal; memakai katalog lama.")
    return None


def ringkas_sinkron(info: dict[str, Any] | None) -> str:
    """Kalimat singkat untuk ditampilkan di jawaban agent."""
    if not info:
        return ""
    if not info.get("ok"):
        return f"Pengecekan katalog gagal: {info.get('error') or 'tidak diketahui'}."

    bagian = [f"{info['pages_fetched']} halaman diperiksa"]
    if info["candidates_new"]:
        bagian.append(
            f"{info['candidates_new']} beasiswa baru ditemukan dan MENUNGGU PERSETUJUAN"
        )
    else:
        bagian.append("tidak ada beasiswa baru")
    if info.get("pending_total"):
        bagian.append(f"total {info['pending_total']} kandidat menunggu ditinjau")
    return "Pengecekan katalog otomatis: " + ", ".join(bagian) + "."
