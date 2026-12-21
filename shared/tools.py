"""Abstraksi tool di atas LangChain (`StructuredTool`).

Tool tetap didefinisikan sebagai dataclass sederhana, tetapi:
  - skema JSON untuk LLM dihasilkan oleh LangChain (`convert_to_openai_tool`)
  - eksekusi & validasi argumen dilakukan oleh `StructuredTool.ainvoke`

Dengan begitu `from langchain_core...` di berkas ini benar-benar dipakai,
bukan hiasan.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ValidationError

from shared.exceptions import AgentExecutionError

logger = logging.getLogger(__name__)

ToolHandler = Callable[..., Awaitable[dict[str, Any]]] | Callable[..., dict[str, Any]]


@dataclass(slots=True)
class ToolCall:
    """Permintaan memanggil satu tool beserta argumennya."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler

    # ── jembatan ke LangChain ───────────────────────────────────────
    def as_langchain_tool(self) -> StructuredTool:
        """Bungkus handler menjadi `StructuredTool` milik LangChain."""
        if inspect.iscoroutinefunction(self.handler):
            return StructuredTool.from_function(
                coroutine=self.handler,  # type: ignore[arg-type]
                name=self.name,
                description=self.description,
            )
        return StructuredTool.from_function(
            func=self.handler,  # type: ignore[arg-type]
            name=self.name,
            description=self.description,
        )

    def schema(self) -> dict[str, Any]:
        """Skema function calling yang dihasilkan LangChain.

        Bila LangChain tidak bisa menurunkan skema (mis. handler dengan tipe
        yang tidak dikenali), dipakai `parameters` manual agar deskripsi
        parameter untuk LLM tidak hilang.
        """
        try:
            skema = convert_to_openai_tool(self.as_langchain_tool())
            if skema.get("function", {}).get("name") == self.name:
                return skema
        except Exception:  # noqa: BLE001 - jangan gagalkan pemilihan tool
            logger.debug("convert_to_openai_tool gagal untuk %s", self.name, exc_info=True)

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    async def run(self, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Jalankan tool lewat LangChain (validasi argumen ikut diurus)."""
        args = arguments or {}

        # StructuredTool membuang argumen yang tidak dikenal; di sini kita
        # menolaknya supaya salah nama field (mis. "seminar" vs "seminar_url")
        # tidak diam-diam memakai nilai default.
        diizinkan = set(inspect.signature(self.handler).parameters)
        tak_dikenal = sorted(set(args) - diizinkan)
        if tak_dikenal:
            raise AgentExecutionError(
                f"Tool '{self.name}' tidak mengenal argumen: {', '.join(tak_dikenal)}"
            )

        alat = self.as_langchain_tool()

        try:
            hasil = await alat.ainvoke(args)
        except (ValidationError, TypeError) as exc:
            raise AgentExecutionError(
                f"Argumen untuk tool '{self.name}' tidak sesuai: {exc}"
            ) from exc

        if not isinstance(hasil, dict):
            raise AgentExecutionError(f"Tool '{self.name}' tidak mengembalikan dict.")
        return hasil


def object_schema(
    properties: dict[str, Any],
    required: list[str] | None = None,
    *,
    title: str | None = None,
) -> dict[str, Any]:
    """Helper untuk membuat skema parameter bertipe object (cadangan)."""
    skema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        skema["required"] = required
    if title:
        skema["title"] = title
    return skema
