"""Test graph LangGraph: struktur, routing, siklus, dan endpoint graph."""

from __future__ import annotations

import pytest

from backend.orchestration.graph import RECURSION_LIMIT, OrchestrationGraph
from backend.orchestration.orchestrator import Orchestrator
from shared.schemas import ChatRequest


def test_graph_terkompilasi_dengan_checkpointer() -> None:
    graph = OrchestrationGraph()

    assert type(graph.graph).__name__ == "CompiledStateGraph"
    assert type(graph.checkpointer).__name__ == "InMemorySaver"


def test_node_wajib_ada() -> None:
    skema = OrchestrationGraph().graph.get_graph()
    assert {"router", "agent", "tools", "advance", "help"} <= set(skema.nodes)


def test_ada_siklus_agent_ke_tools_dan_kembali() -> None:
    edge = {(item.source, item.target) for item in OrchestrationGraph().graph.get_graph().edges}
    assert ("tools", "advance") in edge
    assert ("agent", "tools") in edge
    assert ("advance", "agent") in edge


def test_router_memilih_agent_beasiswa(profil) -> None:
    graph = OrchestrationGraph()
    state = {"query": "carikan beasiswa yang cocok untuk saya"}
    hasil = graph._router_node(state)

    assert hasil["plan"][0] == "scholarship_agent"


def test_router_memilih_agent_kampus() -> None:
    graph = OrchestrationGraph()
    hasil = graph._router_node({"query": "kurikulum program studi sistem informasi"})

    assert hasil["plan"][0] == "campus_agent"


def test_router_memilih_agent_profil() -> None:
    graph = OrchestrationGraph()
    hasil = graph._router_node({"query": "analisis kekuatan dan kelemahan profil saya"})

    assert hasil["plan"][0] == "profile_agent"


def test_router_tanpa_kecocokan_memberi_plan_kosong() -> None:
    graph = OrchestrationGraph()
    hasil = graph._router_node({"query": "berapa harga cabe hari ini"})

    assert hasil["plan"] == []
    assert graph._after_router(hasil) == "help"


@pytest.mark.asyncio
async def test_satu_agent_satu_hasil(profil) -> None:
    graph = OrchestrationGraph()
    state = await graph.run(query="carikan beasiswa", session_id="t1", student_id=profil.id)

    assert len(state["results"]) == 1
    assert state["results"][0]["agent"] == "scholarship_agent"


@pytest.mark.asyncio
async def test_siklus_menjalankan_dua_agent(profil) -> None:
    """Siklus advance -> agent membuktikan orkestrasi berulang (bukan if/for)."""
    graph = OrchestrationGraph()
    state = await graph.run(
        query="analisis profil saya dan carikan beasiswa",
        session_id="t2",
        student_id=profil.id,
    )

    assert len(state["results"]) >= 2
    agents = [item["agent"] for item in state["results"]]
    assert "profile_agent" in agents
    assert "scholarship_agent" in agents
    assert state["index"] >= 2


@pytest.mark.asyncio
async def test_pertanyaan_tidak_jelas_masuk_help() -> None:
    graph = OrchestrationGraph()
    state = await graph.run(query="berapa harga cabe hari ini", session_id="t3")

    assert state["results"] == []
    assert "tiga agent" in (state.get("help") or "")


@pytest.mark.asyncio
async def test_tool_menghasilkan_data_terstruktur(profil) -> None:
    graph = OrchestrationGraph()
    state = await graph.run(query="carikan beasiswa", session_id="t4", student_id=profil.id)

    data = state["results"][0]["data"]
    assert data["action"] == "recommended"
    assert data["matches"]


@pytest.mark.asyncio
async def test_state_antar_thread_tidak_tercampur(profil) -> None:
    graph = OrchestrationGraph()
    satu = await graph.run(query="carikan beasiswa", session_id="thread-a", student_id=profil.id)
    dua = await graph.run(query="kurikulum sistem informasi", session_id="thread-b")

    assert len(satu["results"]) == 1
    assert len(dua["results"]) == 1
    assert satu["results"][0]["agent"] != dua["results"][0]["agent"]


def test_config_memakai_recursion_limit() -> None:
    config = OrchestrationGraph().config("abc")
    assert config["recursion_limit"] == RECURSION_LIMIT
    assert config["configurable"]["thread_id"] == "chat-abc"


# ── orchestrator & endpoint ─────────────────────────────────────────
@pytest.mark.asyncio
async def test_orchestrator_memakai_graph(monkeypatch, profil) -> None:
    orchestrator = Orchestrator()
    panggilan = {"n": 0}
    asli = orchestrator.graph.graph.ainvoke

    async def hitung(*args, **kwargs):
        panggilan["n"] += 1
        return await asli(*args, **kwargs)

    monkeypatch.setattr(orchestrator.graph.graph, "ainvoke", hitung)
    await orchestrator.handle_chat(ChatRequest(message="carikan beasiswa"))

    assert panggilan["n"] == 1


def test_tidak_ada_handle_di_agent() -> None:
    from agents.base import BaseAgent
    from agents.registry import AGENT_CLASSES

    assert not hasattr(BaseAgent, "handle")
    for kelas in AGENT_CLASSES.values():
        assert "handle" not in vars(kelas)


def test_endpoint_graph(client) -> None:
    data = client.get("/api/graph").json()

    assert data["framework"] == "langgraph"
    assert data["engine"] == "CompiledStateGraph"
    assert {"router", "agent", "tools", "advance", "help"} <= set(data["nodes"])
    assert data["checkpointer"] == "InMemorySaver"
    assert data["recursion_limit"] == RECURSION_LIMIT


def test_endpoint_graph_mermaid(client) -> None:
    mermaid = client.get("/api/graph/mermaid").json()["mermaid"]
    assert "agent" in mermaid
    assert "-->" in mermaid


def test_endpoint_chat(client, profil) -> None:
    response = client.post("/api/chat", json={"message": "carikan beasiswa"})
    data = response.json()

    assert response.status_code == 200
    assert data["agents_used"] == ["scholarship_agent"]
    assert data["answer"]
    assert data["results"][0]["data"]["matches"]
