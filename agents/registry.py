"""Registry agent: satu tempat untuk mendaftarkan keenam agent."""

from __future__ import annotations

from typing import Any

from agents.base import BaseAgent
from agents.campus_agent import CampusAgent
from agents.exam_agent import ExamAgent
from agents.finance_agent import FinanceAgent
from agents.productivity_agent import ProductivityAgent
from agents.profile_agent import ProfileAgent
from agents.scholarship_agent import ScholarshipAgent
from shared.constants import AGENT_DESCRIPTIONS, AGENT_LABELS, AgentName
from shared.exceptions import NotFoundError
from shared.llm import LLMClient
from shared.schemas import AgentRequest

AGENT_CLASSES: dict[str, type[BaseAgent]] = {
    AgentName.PROFILE.value: ProfileAgent,
    AgentName.SCHOLARSHIP.value: ScholarshipAgent,
    AgentName.CAMPUS.value: CampusAgent,
    AgentName.EXAM.value: ExamAgent,
    AgentName.PRODUCTIVITY.value: ProductivityAgent,
    AgentName.FINANCE.value: FinanceAgent,
}


def _agent_key(name: AgentName | str) -> str:
    return name.value if isinstance(name, AgentName) else str(name)


def _label_agent(name: str, agent_obj: BaseAgent | None = None) -> str:
    label = AGENT_LABELS.get(name)
    if label:
        return label
    if agent_obj is not None:
        return agent_obj.label
    return name


def create_agents(llm: LLMClient | None = None) -> dict[str, BaseAgent]:
    """Buat keenam agent (dipakai graph saat inisialisasi)."""
    return {nama: kelas(llm=llm) for nama, kelas in AGENT_CLASSES.items()}


def get_agent(name: AgentName | str, llm: LLMClient | None = None) -> BaseAgent:
    key = _agent_key(name)
    kelas = AGENT_CLASSES.get(key)
    if kelas is None:
        raise NotFoundError(f"Agent '{key}' tidak terdaftar.")
    return kelas(llm=llm)


def available_agents() -> list[str]:
    return list(AGENT_CLASSES)


def suggest_redirect_agent(
    query: str,
    exclude_agent: AgentName | str | None = None,
    agents: dict[str, BaseAgent] | None = None,
    llm: LLMClient | None = None,
    min_score: float = 0.45,
) -> dict[str, Any] | None:
    """Cari agent lain paling cocok untuk mengarahkan pengguna ke tab fitur yang tepat."""
    pool = agents if agents is not None else create_agents(llm=llm)
    exclude_key = _agent_key(exclude_agent) if exclude_agent is not None else None

    best_name: str | None = None
    best_agent: BaseAgent | None = None
    best_score = 0.0

    for nama, agent_obj in pool.items():
        if exclude_key and nama == exclude_key:
            continue
        skor = agent_obj.match_score(query)
        if skor > best_score:
            best_score = skor
            best_name = nama
            best_agent = agent_obj

    if best_name is None or best_score < min_score:
        return None

    return {
        "agent": best_name,
        "label": _label_agent(best_name, best_agent),
        "score": round(best_score, 3),
    }


def check_agent_scope(
    agent_name: AgentName | str,
    query: str,
    student_id: str | None = None,
    agents: dict[str, BaseAgent] | None = None,
    llm: LLMClient | None = None,
    min_score: float = 0.45,
) -> dict[str, Any]:
    """Periksa apakah query berada di dalam cakupan agent aktif (scope lock)."""
    key = _agent_key(agent_name)
    pool = agents if agents is not None else create_agents(llm=llm)
    active = pool.get(key)
    if active is None:
        raise NotFoundError(f"Agent '{key}' tidak terdaftar.")

    active_score = active.match_score(query)
    if active_score > 0.0:
        return {
            "in_scope": True,
            "agent": key,
            "score": round(active_score, 3),
            "redirect_agent": None,
            "redirect_label": None,
            "message": None,
        }

    redirect = suggest_redirect_agent(
        query=query,
        exclude_agent=key,
        agents=pool,
        min_score=min_score,
    )
    if redirect is not None:
        return {
            "in_scope": False,
            "agent": key,
            "score": 0.0,
            "redirect_agent": redirect["agent"],
            "redirect_label": redirect["label"],
            "message": active.scope_rejection_message(redirect["label"]),
        }

    # Bila tidak ada agent lain yang mengklaim query, izinkan perintah singkat
    # yang tetap dikenali fallback deterministik milik tab aktif (mis. "catat makan 25000").
    probe = AgentRequest(query=query, student_id=student_id, active_agent=active.name)
    if active.fallback_tool_call(probe) is not None:
        return {
            "in_scope": True,
            "agent": key,
            "score": 0.0,
            "redirect_agent": None,
            "redirect_label": None,
            "message": None,
        }

    return {
        "in_scope": False,
        "agent": key,
        "score": 0.0,
        "redirect_agent": None,
        "redirect_label": None,
        "message": active.scope_rejection_message(None),
    }


def list_agents_info() -> list[dict[str, Any]]:
    """Metadata agent untuk endpoint /api/agents dan UI."""
    agent = create_agents()
    return [
        {
            "name": nama,
            "label": _label_agent(nama, agent[nama]),
            "description": AGENT_DESCRIPTIONS.get(nama, agent[nama].description),
            "keywords": list(agent[nama].keywords),
            "tools": [tool.name for tool in agent[nama].tools],
        }
        for nama in AGENT_CLASSES
    ]