"""Orchestrator: adaptor tipis antara HTTP dan graph LangGraph.

Tidak ada jalur eksekusi lain di sini. Tugasnya hanya:

    ChatRequest  ->  state graph  ->  ChatResponse
"""

from __future__ import annotations

import logging

from backend.orchestration.graph import OrchestrationGraph
from backend.orchestration.state import SessionStore
from shared.llm import LLMClient
from shared.schemas import AgentResult, ChatRequest, ChatResponse
from shared.utils import agent_label

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(
        self,
        *,
        llm: LLMClient | None = None,
        store: SessionStore | None = None,
        graph: OrchestrationGraph | None = None,
    ) -> None:
        self.llm = llm
        self.store = store or SessionStore()
        self.graph = graph or OrchestrationGraph(llm=llm)

    async def handle_chat(self, payload: ChatRequest) -> ChatResponse:
        session = self.store.get_or_create(payload.session_id)

        # Satu-satunya jalan eksekusi: graph LangGraph.
        final = await self.graph.run(
            query=payload.message,
            session_id=session.session_id,
            student_id=payload.student_id,
        )

        results = [AgentResult(**item) for item in final.get("results", [])]
        session.remember(payload.message)

        logger.info(
            "session=%s plan=%s hasil=%s",
            session.session_id,
            (final.get("steps") or [{}])[0].get("plan"),
            [result.agent.value for result in results],
        )

        return ChatResponse(
            session_id=session.session_id,
            answer=self._compose(results, final.get("help")),
            agents_used=[result.agent for result in results],
            results=results,
        )

    def _compose(self, results: list[AgentResult], help_text: str | None = None) -> str:
        if not results:
            return help_text or "Tidak ada agent yang bisa menangani permintaan ini."
        if len(results) == 1:
            return results[0].answer
        return "\n\n".join(
            f"### {agent_label(result.agent)}\n\n{result.answer}" for result in results
        )
