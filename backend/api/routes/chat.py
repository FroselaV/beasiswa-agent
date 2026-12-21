"""Router percakapan: satu pintu masuk ke graph LangGraph."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.deps import get_orchestrator
from backend.orchestration.orchestrator import Orchestrator
from backend.orchestration.scoped_chat import get_scoped_chat
from shared.schemas import AgentChatRequest, ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse, summary="Kirim pesan ke multi-agent")
async def chat(
    payload: ChatRequest,
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> ChatResponse:
    return await orchestrator.handle_chat(payload)


@router.post(
    "/chat/agent/{agent_name}",
    summary="Chatbot khusus satu agent (menolak & mengalihkan pertanyaan agent lain)",
)
async def chat_agent(agent_name: str, payload: AgentChatRequest) -> dict[str, Any]:
    return await get_scoped_chat().tanya(
        agent_name, payload.message, payload.student_id, riwayat=payload.history
    )
