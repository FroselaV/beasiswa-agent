"""Router struktur graph LangGraph (bukti orkestrasi)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.deps import get_orchestrator
from backend.orchestration.orchestrator import Orchestrator

router = APIRouter(tags=["graph"])


@router.get("/graph", summary="Node, edge, dan checkpointer graph")
async def graph_structure(
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    skema = orchestrator.graph.graph.get_graph()
    return {
        "framework": "langgraph",
        "engine": type(orchestrator.graph.graph).__name__,
        "nodes": sorted(skema.nodes),
        "edges": [{"from": edge.source, "to": edge.target} for edge in skema.edges],
        "recursion_limit": orchestrator.graph.config("contoh")["recursion_limit"],
        "checkpointer": type(orchestrator.graph.checkpointer).__name__,
        "agents": list(orchestrator.graph.agents),
    }


@router.get("/graph/mermaid", summary="Graph dalam format mermaid")
async def graph_mermaid(
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> dict[str, str]:
    """Tempel ke mermaid.live untuk gambar diagram di laporan."""
    return {"mermaid": orchestrator.graph.graph.get_graph().draw_mermaid()}
