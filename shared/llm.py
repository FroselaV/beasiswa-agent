"""Klien LLM berbasis **LangChain** (`ChatOpenAI`).

Groq, OpenAI, OpenRouter, dan Ollama semuanya berbicara protokol chat
completions yang kompatibel OpenAI, sehingga satu `ChatOpenAI` cukup — hanya
`LLM_BASE_URL` yang berbeda.

Yang ditangani LangChain di sini (bukan lagi kode manual):
  - penyusunan request & header autentikasi
  - konversi tipe pesan (`SystemMessage`, `HumanMessage`, `AIMessage`)
  - binding tool (`bind_tools`) dan pembacaan `AIMessage.tool_calls`
  - retry bawaan klien

Bila `LLM_PROVIDER=mock` (atau API key kosong), agent tetap berjalan memakai
aturan deterministik tanpa jaringan — itu yang membuat test stabil.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

try:  # pragma: no cover - bergantung instalasi
    from langchain_openai import ChatOpenAI
except ModuleNotFoundError:  # pragma: no cover
    ChatOpenAI = None  # type: ignore[assignment]

from shared.exceptions import LLMError

logger = logging.getLogger(__name__)

#: Pesan boleh berupa dict gaya OpenAI atau objek pesan LangChain.
Message = dict[str, Any] | BaseMessage


@dataclass(slots=True)
class LLMReply:
    content: str = ""
    tool_name: str | None = None
    tool_arguments: dict[str, Any] = field(default_factory=dict)

    @property
    def has_tool_call(self) -> bool:
        return bool(self.tool_name)


def ke_pesan_langchain(messages: list[Message]) -> list[BaseMessage]:
    """Ubah dict {"role", "content"} menjadi tipe pesan LangChain."""
    hasil: list[BaseMessage] = []
    for item in messages:
        if isinstance(item, BaseMessage):
            hasil.append(item)
            continue

        peran = str(item.get("role") or "user").lower()
        isi = str(item.get("content") or "")
        if peran == "system":
            hasil.append(SystemMessage(content=isi))
        elif peran == "assistant":
            hasil.append(AIMessage(content=isi))
        else:
            hasil.append(HumanMessage(content=isi))
    return hasil


#: Bila penyedia meminta menunggu (HTTP 429) paling lama sekian detik, tunggu lalu
#: coba lagi; bila lebih lama, langsung menyerah (pindah ke model cadangan/bank).
BATAS_TUNGGU_429: float = 6.0

_RE_TUNGGU = re.compile(r"try again in\s+([0-9.]+)\s*(ms|s)\b", re.IGNORECASE)


def waktu_tunggu_429(exc: BaseException) -> float | None:
    """Baca saran waktu tunggu (detik) dari pesan error 429; None bila bukan 429."""
    teks = str(exc)
    if "429" not in teks:
        return None
    cocok = _RE_TUNGGU.search(teks)
    if not cocok:
        return BATAS_TUNGGU_429 + 1  # 429 tanpa saran waktu: anggap terlalu lama
    nilai = float(cocok.group(1))
    return nilai / 1000 if cocok.group(2).lower() == "ms" else nilai


class LLMClient:
    def __init__(
        self,
        *,
        provider: str = "mock",
        model: str = "",
        base_url: str = "",
        api_key: str = "",
        timeout: float = 30.0,
    ) -> None:
        self.provider = (provider or "mock").strip().lower()
        self.model = model
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._models: dict[str, Any] = {}

    # ── status ───────────────────────────────────────────────────────
    @property
    def name(self) -> str:
        return "mock" if not self.is_configured else self.provider

    @property
    def is_configured(self) -> bool:
        return self.provider != "mock" and bool(self.api_key) and bool(self.base_url)

    @property
    def _dukung_reasoning(self) -> bool:
        """Model gpt-oss di Groq menerima parameter reasoning_effort."""
        return "groq.com" in self.base_url and "gpt-oss" in self.model

    # ── penyiapan model ──────────────────────────────────────────────
    @property
    def model_cadangan(self) -> str | None:
        """Model pengganti saat model utama kena batas kuota (HTTP 429).

        Di Groq, batas token per menit berlaku PER MODEL, jadi gpt-oss-20b punya
        kuota sendiri yang terpisah dari gpt-oss-120b.
        """
        if "groq.com" in self.base_url and self.model == "openai/gpt-oss-120b":
            return "openai/gpt-oss-20b"
        return None

    def _buat_model(self, nama_model: str | None = None) -> Any:
        if ChatOpenAI is None:
            raise LLMError(
                "Paket 'langchain-openai' belum terpasang. Jalankan: "
                "pip install langchain-openai"
            )
        nama_model = nama_model or self.model
        if nama_model not in self._models:
            tambahan: dict[str, Any] = {}
            # Model gpt-oss "berpikir" dulu sebelum menjawab. Di Groq, tingkat
            # penalaran bisa diturunkan agar jawaban jauh lebih cepat.
            if self._dukung_reasoning:
                tambahan["reasoning_effort"] = "low"
            self._models[nama_model] = ChatOpenAI(
                model=nama_model,
                base_url=self.base_url,  # type: ignore[call-arg]
                api_key=self.api_key,  # type: ignore[arg-type]
                temperature=0.2,
                timeout=self.timeout,
                max_retries=0,
                **tambahan,
            )
        return self._models[nama_model]

    # ── pemanggilan ──────────────────────────────────────────────────
    async def chat(
        self,
        messages: list[Message],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        reasoning_effort: str | None = None,
    ) -> LLMReply:
        if not self.is_configured:
            return LLMReply()

        ikat: dict[str, Any] = {"temperature": temperature}
        if reasoning_effort and self._dukung_reasoning:
            ikat["reasoning_effort"] = reasoning_effort

        def _siapkan(nama_model: str | None = None) -> Any:
            model = self._buat_model(nama_model).bind(**ikat)
            return model.bind_tools(tools) if tools else model

        pesan = ke_pesan_langchain(messages)

        async def _panggil(nama_model: str | None) -> Any:
            """Panggil satu model; bila kena 429 dengan waktu tunggu singkat, tunggu lalu ulang sekali."""
            try:
                # Dijalankan di thread terpisah supaya pemanggilan LLM (yang bisa
                # lama atau tersendat) tidak membekukan seluruh server FastAPI.
                return await asyncio.to_thread(_siapkan(nama_model).invoke, pesan)
            except Exception as exc:  # noqa: BLE001 - pesan penyedia tidak seragam
                tunggu = waktu_tunggu_429(exc)
                if tunggu is None or tunggu > BATAS_TUNGGU_429:
                    raise
                logger.info("Kena batas kuota; menunggu %.1f detik lalu mencoba lagi.", tunggu)
                await asyncio.sleep(tunggu + 0.3)
                return await asyncio.to_thread(_siapkan(nama_model).invoke, pesan)

        try:
            balasan = await _panggil(None)
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001
            cadangan = self.model_cadangan
            if cadangan and "429" in str(exc):
                logger.warning(
                    "Model %s kena batas kuota; mencoba model cadangan %s.",
                    self.model,
                    cadangan,
                )
                try:
                    balasan = await _panggil(cadangan)
                except Exception as exc2:  # noqa: BLE001
                    raise LLMError(f"LLM gagal dipanggil: {exc2}") from exc2
            else:
                raise LLMError(f"LLM gagal dipanggil: {exc}") from exc

        isi = balasan.content
        teks = isi if isinstance(isi, str) else str(isi or "")

        panggilan = getattr(balasan, "tool_calls", None) or []
        if panggilan:
            pertama = panggilan[0]
            if isinstance(pertama, dict):
                nama = pertama.get("name")
                argumen = pertama.get("args") or {}
            else:  # pragma: no cover - bentuk objek
                nama = getattr(pertama, "name", None)
                argumen = getattr(pertama, "args", {}) or {}
            return LLMReply(
                content=teks.strip(),
                tool_name=nama,
                tool_arguments=dict(argumen) if isinstance(argumen, dict) else {},
            )

        return LLMReply(content=teks.strip())

    async def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.3,
        reasoning_effort: str | None = None,
    ) -> str:
        balasan = await self.chat(
            [
                SystemMessage(content=system),
                HumanMessage(content=user),
            ],
            temperature=temperature,
            reasoning_effort=reasoning_effort,
        )
        return balasan.content


_cache: dict[tuple[str, str, str, str], LLMClient] = {}


def build_llm(
    *,
    provider: str,
    model: str = "",
    base_url: str = "",
    api_key: str = "",
) -> LLMClient:
    kunci = (provider, model, base_url, api_key[-4:] if api_key else "")
    if kunci not in _cache:
        _cache[kunci] = LLMClient(
            provider=provider, model=model, base_url=base_url, api_key=api_key
        )
    return _cache[kunci]


def get_llm() -> LLMClient:
    """LLM dari pengaturan aplikasi (di-cache)."""
    from backend.core.config import get_settings

    settings = get_settings()
    return build_llm(
        provider=settings.llm_provider,
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else "",
    )
