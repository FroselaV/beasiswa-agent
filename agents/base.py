"""Base class agent.

PENTING (sesuai konsep: wajib LangGraph):
Agent **tidak** punya `handle()` atau `run()`. Seluruh eksekusi diatur oleh graph
di `backend/orchestration/graph.py`, yang memanggil tiga hook berikut berurutan:

    fallback_tool_call()  -> memilih tool (bila LLM tidak dipakai/gagal)
    execute_tool()        -> menjalankan tool
    render_result()       -> menyusun jawaban

Dengan begitu tidak ada jalur eksekusi kedua yang berjalan paralel.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from shared.constants import AgentName
from shared.exceptions import AgentExecutionError
from shared.llm import LLMClient, get_llm
from shared.schemas import AgentRequest
from shared.tools import Tool, ToolCall
from shared.utils import agent_label, batas_diminta, normalize

logger = logging.getLogger(__name__)

_READ_OR_ERROR_ACTIONS = frozenset(
    {
        "invalid",
        "not_found",
        "error",
        "clarify",
        "out_of_scope",
        "activities",
        "priority",
        "conflicts",
        "schedule",
        "reminders",
        "expenses",
        "summary",
        "simulation",
        "country_cost",
    }
)
_MUTATION_ACTIONS = frozenset(
    {
        "activity_added",
        "activity_updated",
        "finished",
        "deleted",
        "budget_set",
        "expense_added",
        "expense_updated",
        "expenses_reset",
        "profile_updated",
        "profile_locked",
        "skill_added",
        "skill_removed",
        "experience_added",
        "experience_removed",
        "candidate_approved",
        "candidate_rejected",
        "synced",
        "submitted",
        "exam_submitted",
        "exam_reset",
        "history_reset",
        "reset",
        "added",
        "updated",
        "saved",
        "removed",
        "approved",
        "rejected",
    }
)
_MUTATION_SUFFIXES = (
    "_added",
    "_updated",
    "_deleted",
    "_removed",
    "_saved",
    "_set",
    "_reset",
    "_approved",
    "_rejected",
    "_finished",
    "_locked",
    "_synced",
    "_submitted",
)


def _keyword_cocok(keyword: str, text: str) -> bool:
    """Cegah kata pendek (mis. 'uang', 'tes', 'dana') salah cocok di tengah kata lain."""
    kata = normalize(keyword)
    if not kata:
        return False
    if " " not in kata and len(kata) <= 4:
        return re.search(rf"(?<!\w){re.escape(kata)}(?!\w)", text) is not None
    return kata in text


class BaseAgent:
    name: AgentName
    description: str = ""
    keywords: tuple[str, ...] = ()
    tools: tuple[Tool, ...] = ()
    #: Instruksi tambahan untuk LLM saat memilih tool.
    tool_instruction: str = ""

    def __init__(self, llm: LLMClient | None = None, **clients: Any) -> None:
        self.llm = llm or get_llm()
        self.clients = clients

    # ── identitas & scope ────────────────────────────────────────────
    @property
    def label(self) -> str:
        return agent_label(self.name)

    def match_score(self, query: str) -> float:
        """Skor kecocokan kata kunci (0..1) untuk routing & scope guard di graph."""
        text = normalize(query)
        if not text:
            return 0.0

        cocok = sum(1 for kata in self.keywords if _keyword_cocok(kata, text))
        if cocok == 0:
            return 0.0
        return min(1.0, 0.45 * cocok)

    def scope_rejection_message(self, redirect_label: str | None = None) -> str:
        """Pesan penolakan sopan saat permintaan berada di luar cakupan tab aktif."""
        if redirect_label:
            return (
                f"Permintaan ini berada di luar cakupan asisten **{self.label}**. "
                f"Silakan beralih ke fitur **{redirect_label}** untuk melanjutkan."
            )
        ringkas = f" {self.description}" if self.description else ""
        return (
            f"Permintaan ini berada di luar cakupan asisten **{self.label}**.{ringkas}"
        )

    def is_mutation(self, facts: dict[str, Any] | None) -> bool:
        """True bila hasil tool mengubah data di database sehingga UI perlu refresh."""
        if not facts:
            return False
        if isinstance(facts.get("data_changed"), bool):
            return facts["data_changed"]
        action = str(facts.get("action") or "").strip().lower()
        if not action or action in _READ_OR_ERROR_ACTIONS:
            return False
        if action in _MUTATION_ACTIONS:
            return True
        return action.endswith(_MUTATION_SUFFIXES)

    # ── tool ─────────────────────────────────────────────────────────
    def tool_schemas(self) -> list[dict[str, Any]]:
        return [tool.schema() for tool in self.tools]

    def get_tool(self, name: str) -> Tool:
        for tool in self.tools:
            if tool.name == name:
                return tool
        raise AgentExecutionError(f"Tool '{name}' tidak ada di {self.label}.")

    def bind_student_id(
        self, call: ToolCall | None, student_id: str | None
    ) -> ToolCall | None:
        """Isi student_id otomatis jika tool menerimanya dan belum disediakan."""
        if call is None or not student_id:
            return call
        alat = next((t for t in self.tools if t.name == call.name), None)
        if alat is None:
            return call
        props = alat.parameters.get("properties") or {}
        if "student_id" not in props or call.arguments.get("student_id"):
            return call
        argumen = dict(call.arguments)
        argumen["student_id"] = student_id
        return ToolCall(name=call.name, arguments=argumen)

    async def execute_tool(self, call: ToolCall) -> dict[str, Any]:
        hasil = await self.get_tool(call.name).run(call.arguments)
        return hasil

    # ── pemilihan tool ───────────────────────────────────────────────
    def fallback_tool_call(self, request: AgentRequest) -> ToolCall | None:
        """Pemilihan tool berbasis aturan (deterministik, tanpa LLM)."""
        return None

    async def plan_tool_call(self, request: AgentRequest) -> ToolCall | None:
        """Minta LLM memilih tool; None bila LLM tidak tersedia/gagal/di luar cakupan."""
        if not self.llm.is_configured or not self.tools:
            return None

        history_items = [
            item.strip() for item in (request.history or []) if item and item.strip()
        ]
        if history_items:
            ringkas_history = "\n".join(f"- {item}" for item in history_items[-5:])
            user_content = (
                f"Riwayat pertanyaan sebelumnya di tab ini:\n{ringkas_history}\n\n"
                f"Permintaan terbaru: {request.query}"
            )
        else:
            user_content = request.query

        messages = [
            SystemMessage(
                content=(
                    f"Kamu adalah {self.label}. {self.description}\n"
                    f"{self.tool_instruction}\n"
                    "Pilih tepat satu tool yang tersedia bila permintaan masih dalam "
                    "cakupan fitur ini. Jika permintaan di luar cakupan, jangan panggil tool."
                )
            ),
            HumanMessage(content=user_content),
        ]

        try:
            balasan = await self.llm.chat(messages, tools=self.tool_schemas())
        except Exception:  # noqa: BLE001 - LLM tidak boleh menggagalkan permintaan
            logger.exception("LLM gagal memilih tool di %s", self.name)
            return None

        if not balasan.has_tool_call or not balasan.tool_name:
            return None

        alat = next((t for t in self.tools if t.name == balasan.tool_name), None)
        if alat is None:
            logger.warning(
                "LLM memilih tool '%s' yang tidak tersedia di %s",
                balasan.tool_name,
                self.name,
            )
            return None

        argumen = dict(balasan.tool_arguments or {})
        props = alat.parameters.get("properties") or {}

        # Hormati jumlah yang diminta user ("5 beasiswa" -> limit 5), walau LLM
        # lupa mengisinya.
        batas = batas_diminta(request.query)
        if batas is not None and "limit" in props:
            argumen["limit"] = batas

        call = ToolCall(name=balasan.tool_name, arguments=argumen)
        return self.bind_student_id(call, request.student_id)

    # ── penyajian hasil ──────────────────────────────────────────────
    def render_result(self, request: AgentRequest, facts: dict[str, Any]) -> str:
        """Jawaban deterministik dari data tool (dipakai saat LLM tidak ada)."""
        if not facts:
            return f"{self.label} tidak menghasilkan data."
        if facts.get("action") == "out_of_scope":
            return str(facts.get("error") or self.scope_rejection_message())
        baris = [f"Hasil dari {self.label}:"]
        for kunci, nilai in facts.items():
            if isinstance(nilai, (list, dict)):
                continue
            baris.append(f"- {kunci}: {nilai}")
        return "\n".join(baris)

    #: Batas ukuran data yang dikirim ke LLM. Di atas ini jawaban memakai
    #: render_result karena (a) mahal, (b) lambat, (c) berisiko angka berubah.
    BATAS_MUATAN_LLM = 4000

    #: Agent yang jawabannya berupa DAFTAR entitas (beasiswa, kampus, prodi)
    #: memakai render deterministik saja. Percobaan memakai narasi LLM pernah
    #: menambah entitas yang tidak ada di katalog (mis. beasiswa/kampus karangan).
    pakai_narasi_llm: bool = True

    async def narrate(self, request: AgentRequest, facts: dict[str, Any]) -> str:
        """Rapikan jawaban dengan LLM bila tersedia; selain itu pakai render_result."""
        teks = self.render_result(request, facts)
        if (
            not self.pakai_narasi_llm
            or not self.llm.is_configured
            or facts.get("action") == "out_of_scope"
        ):
            return teks

        muatan = json.dumps(facts, ensure_ascii=False, default=str)
        if len(muatan) > self.BATAS_MUATAN_LLM:
            # Mis. rekomendasi 34 beasiswa: kirim ke LLM hanya memperlambat dan
            # membuka peluang salah kutip angka.
            return teks

        try:
            return await self.llm.complete(
                system=(
                    f"Kamu adalah {self.label}. Jawab ringkas dalam bahasa Indonesia, "
                    "berdasarkan data yang diberikan. Jangan mengarang angka.\n"
                    "Format: pakai daftar berpoin atau paragraf pendek. JANGAN memakai "
                    "tabel markdown. Sertakan tautan pendaftaran/sumber bila ada di data."
                ),
                user=f"Permintaan user: {request.query}\n\nData:\n{muatan[: self.BATAS_MUATAN_LLM]}",
            )
        except Exception:  # noqa: BLE001
            logger.exception("LLM gagal menyusun jawaban di %s", self.name)
            return teks