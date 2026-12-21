"""Graph orkestrasi multi-agent berbasis LangGraph.

Struktur (sama untuk semua permintaan):

        START
          │
       router ──(tidak ada agent cocok / out of scope)──> help ──> END
          │
        agent ──(tidak ada tool)──┐
          │                       │
        tools ──────────────────> advance ──(masih ada agent)──> agent
                                    │
                                  END

Node `agent` memilih tool (lewat LLM bila dikonfigurasi, selain itu lewat
aturan deterministik), node `tools` mengeksekusinya, lalu `advance` memutuskan
apakah siklus berlanjut ke agent berikutnya. Siklus inilah yang membuktikan
orkestrasi benar-benar memakai LangGraph.
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agents.registry import AGENT_CLASSES, check_agent_scope, create_agents
from shared.constants import AgentName
from shared.exceptions import AppError
from shared.llm import LLMClient, get_llm
from shared.schemas import AgentRequest, AgentResult
from shared.tools import ToolCall
from shared.utils import agent_label

logger = logging.getLogger(__name__)

#: Batas siklus. 3 agent x (agent + tools) + router + akhir, dengan margin.
RECURSION_LIMIT = 25

#: Ambang skor kata kunci agar sebuah agent dianggap relevan.
ROUTER_THRESHOLD = 0.45


class ChatState(TypedDict, total=False):
    query: str
    student_id: str | None
    session_id: str
    active_agent: str | None
    history: list[str]
    plan: list[str]
    index: int
    steps: list[dict[str, Any]]
    tool_call: dict[str, Any] | None
    results: list[dict[str, Any]]
    help: str | None
    out_of_scope: bool
    redirect_agent: str | None
    redirect_label: str | None
    data_changed: bool
    error: str | None


class OrchestrationGraph:
    def __init__(
        self,
        *,
        llm: LLMClient | None = None,
        checkpointer: Any | None = None,
        agents: dict[str, Any] | None = None,
    ) -> None:
        self.llm = llm or get_llm()
        self.agents = agents if agents is not None else create_agents(llm=self.llm)
        self.checkpointer = checkpointer if checkpointer is not None else InMemorySaver()
        self.graph = self._build().compile(checkpointer=self.checkpointer)

    # ── struktur ─────────────────────────────────────────────────────
    def _build(self) -> StateGraph:
        graph = StateGraph(ChatState)
        graph.add_node("router", self._router_node)
        graph.add_node("agent", self._agent_node)
        graph.add_node("tools", self._tools_node)
        graph.add_node("advance", self._advance_node)
        graph.add_node("help", self._help_node)

        graph.add_edge(START, "router")
        graph.add_conditional_edges(
            "router", self._after_router, {"agent": "agent", "help": "help"}
        )
        graph.add_conditional_edges(
            "agent", self._after_agent, {"tools": "tools", "advance": "advance"}
        )
        graph.add_edge("tools", "advance")
        graph.add_conditional_edges(
            "advance", self._after_advance, {"agent": "agent", "end": END}
        )
        graph.add_edge("help", END)
        return graph

    # ── node: routing ────────────────────────────────────────────────
    def _router_node(self, state: ChatState) -> dict[str, Any]:
        query = state.get("query", "")
        active_agent = state.get("active_agent")

        # Mode scope lock: kunci eksekusi ke satu agent aktif (per tab dashboard).
        if active_agent:
            scope = check_agent_scope(
                active_agent,
                query,
                student_id=state.get("student_id"),
                agents=self.agents,
                min_score=ROUTER_THRESHOLD,
            )
            if scope["in_scope"]:
                plan = [scope["agent"]]
                return {
                    "plan": plan,
                    "index": 0,
                    "out_of_scope": False,
                    "redirect_agent": None,
                    "redirect_label": None,
                    "steps": [
                        *state.get("steps", []),
                        {
                            "node": "router",
                            "mode": "scoped",
                            "plan": plan,
                            "score": scope["score"],
                        },
                    ],
                }
            return {
                "plan": [],
                "index": 0,
                "out_of_scope": True,
                "redirect_agent": scope["redirect_agent"],
                "redirect_label": scope["redirect_label"],
                "help": scope["message"],
                "steps": [
                    *state.get("steps", []),
                    {
                        "node": "router",
                        "mode": "scoped_rejected",
                        "active_agent": scope["agent"],
                        "redirect_agent": scope["redirect_agent"],
                    },
                ],
            }

        skor = {
            name: round(agent.match_score(query), 3)
            for name, agent in self.agents.items()
        }
        plan = [
            name
            for name, nilai in sorted(skor.items(), key=lambda item: -item[1])
            if nilai >= ROUTER_THRESHOLD
        ][:3]

        return {
            "plan": plan,
            "index": 0,
            "out_of_scope": False,
            "redirect_agent": None,
            "redirect_label": None,
            "steps": [
                *state.get("steps", []),
                {"node": "router", "plan": plan, "scores": skor},
            ],
        }

    def _after_router(self, state: ChatState) -> str:
        return "agent" if state.get("plan") else "help"

    # ── node: pemilihan tool ────────────────────────────────────────
    async def _agent_node(self, state: ChatState) -> dict[str, Any]:
        plan = state.get("plan") or []
        index = state.get("index", 0)

        if index >= len(plan):
            return {"tool_call": None}

        name = plan[index]
        agent = self.agents[name]
        request = AgentRequest(
            query=state.get("query", ""),
            student_id=state.get("student_id"),
            history=list(state.get("history") or []),
            active_agent=AgentName(name),
        )

        call: ToolCall | None = None
        try:
            call = await agent.plan_tool_call(request)
        except Exception:  # noqa: BLE001 - LLM tidak boleh menggagalkan graph
            logger.exception("Gagal meminta tool ke LLM di %s", name)
            call = None

        if call is None:
            call = agent.fallback_tool_call(request)

        call = agent.bind_student_id(call, request.student_id)

        return {
            "tool_call": (
                {"name": call.name, "arguments": call.arguments} if call else None
            ),
            "steps": [
                *state.get("steps", []),
                {"node": "agent", "agent": name, "tool": call.name if call else None},
            ],
        }

    def _after_agent(self, state: ChatState) -> str:
        return "tools" if state.get("tool_call") else "advance"

    # ── node: eksekusi tool ─────────────────────────────────────────
    async def _tools_node(self, state: ChatState) -> dict[str, Any]:
        plan = state.get("plan") or []
        index = state.get("index", 0)
        if index >= len(plan):
            return {}

        nama = plan[index]
        agent = self.agents[nama]
        call_raw = state.get("tool_call") or {}
        request = AgentRequest(
            query=state.get("query", ""),
            student_id=state.get("student_id"),
            history=list(state.get("history") or []),
            active_agent=AgentName(nama),
        )

        try:
            facts = await agent.execute_tool(
                ToolCall(
                    name=call_raw.get("name", ""),
                    arguments=call_raw.get("arguments") or {},
                )
            )
            answer = await agent.narrate(request, facts)
            changed = agent.is_mutation(facts)
            result = AgentResult(
                agent=AgentName(nama),
                answer=answer,
                confidence=0.9,
                data=facts,
                data_changed=changed,
            )
        except AppError as exc:
            result = AgentResult(
                agent=AgentName(nama),
                answer=exc.message,
                confidence=0.2,
                data={"action": "error", "error": exc.message},
                error=exc.message,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Tool %s gagal", call_raw.get("name"))
            result = AgentResult(
                agent=AgentName(nama),
                answer=f"Maaf, {agent_label(nama)} mengalami kendala teknis.",
                confidence=0.1,
                data={"action": "error", "error": str(exc)},
                error=str(exc),
            )

        return {
            "results": [*state.get("results", []), result.model_dump(mode="json")],
            "data_changed": bool(state.get("data_changed")) or result.data_changed,
            "error": result.error,
            "steps": [
                *state.get("steps", []),
                {
                    "node": "tools",
                    "agent": nama,
                    "ok": result.error is None,
                    "data_changed": result.data_changed,
                },
            ],
        }

    # ── node: maju ke agent berikutnya ──────────────────────────────
    def _advance_node(self, state: ChatState) -> dict[str, Any]:
        return {
            "index": state.get("index", 0) + 1,
            "tool_call": None,
            "steps": [
                *state.get("steps", []),
                {"node": "advance", "index": state.get("index", 0) + 1},
            ],
        }

    def _after_advance(self, state: ChatState) -> str:
        plan = state.get("plan") or []
        return "agent" if state.get("index", 0) < len(plan) else "end"

    # ── node: bantuan / penolakan scope ─────────────────────────────
    def _help_node(self, state: ChatState) -> dict[str, Any]:
        pesan = state.get("help")
        if pesan:
            return {
                "help": pesan,
                "steps": [*state.get("steps", []), {"node": "help", "out_of_scope": True}],
            }

        daftar = "\n".join(
            f"- {agent_label(name)}: {agent.description}"
            for name, agent in self.agents.items()
        )
        jawaban = (
            "Saya belum yakin permintaan itu masuk ke fitur yang mana. "
            f"Saat ini tersedia {len(self.agents)} fitur asisten:\n"
            f"{daftar}\n\n"
            "Contoh pertanyaan: 'analisis profil saya', 'carikan beasiswa S2 di Inggris', "
            "'kurikulum Sistem Informasi di UIB', 'minta latihan soal numerik', "
            "'tambah tugas Statistika tenggat 2026-12-25', atau 'atur anggaran 2.500.000 IDR'."
        )
        return {
            "help": jawaban,
            "steps": [*state.get("steps", []), {"node": "help"}],
        }

    # ── pemakaian ───────────────────────────────────────────────────
    def config(self, session_id: str) -> dict[str, Any]:
        return {
            "configurable": {"thread_id": f"chat-{session_id}"},
            "recursion_limit": RECURSION_LIMIT,
        }

    async def run(
        self,
        *,
        query: str,
        session_id: str,
        student_id: str | None = None,
        active_agent: str | None = None,
        history: list[str] | None = None,
    ) -> ChatState:
        awal: ChatState = {
            "query": query,
            "student_id": student_id,
            "session_id": session_id,
            "active_agent": active_agent,
            "history": list(history or []),
            "plan": [],
            "index": 0,
            "steps": [],
            "tool_call": None,
            "results": [],
            "out_of_scope": False,
            "redirect_agent": None,
            "redirect_label": None,
            "data_changed": False,
            "error": None,
        }
        return await self.graph.ainvoke(awal, config=self.config(session_id))


def build_graph(**kwargs: Any) -> OrchestrationGraph:
    return OrchestrationGraph(**kwargs)


__all__ = [
    "AGENT_CLASSES",
    "ChatState",
    "OrchestrationGraph",
    "RECURSION_LIMIT",
    "build_graph",
]