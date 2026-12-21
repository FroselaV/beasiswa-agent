"""Test kualitas jawaban chat: tautan, jumlah rekomendasi, anti-karangan."""

from __future__ import annotations

import asyncio
import re

import pytest

from agents.campus_agent.agent import CampusAgent
from agents.profile_agent.agent import ProfileAgent
from agents.scholarship_agent import tools as scholarship_tools
from agents.scholarship_agent.agent import ScholarshipAgent
from backend.db import repositories as repo
from shared.llm import LLMReply
from shared.schemas import AgentRequest, Skill, StudentProfile
from shared.utils import batas_diminta


def _jalankan(coro):
    return asyncio.run(coro)


def _profil(**overrides) -> StudentProfile:
    data = {
        "name": "Siti",
        "major": "Cybersecurity",
        "degree": "S1",
        "semester": 6,
        "gpa": 4.0,
        "destination_countries": ["Amerika Serikat"],
        "english_score": 600,
        "skills": [Skill(name="Analisis data", level=4)],
    }
    data.update(overrides)
    return repo.upsert_student(StudentProfile(**data))


# ── 1. jumlah yang diminta dihormati ──────────────────────────────
@pytest.mark.parametrize(
    ("kalimat", "harapan"),
    [
        ("rekomendasi 5 beasiswa", 5),
        ("beri 3 beasiswa dong", 3),
        ("lima beasiswa terbaik", 5),
        ("kasih 10 dong", 10),
        ("rekomendasi beasiswa", None),
        ("prospek karier saya", None),
    ],
)
def test_batas_diminta(kalimat: str, harapan: int | None) -> None:
    assert batas_diminta(kalimat) == harapan


class LLMpalsu:
    """LLM palsu: mengaku configured, tapi bisa dipantau pemanggilannya."""

    def __init__(self, tool_name: str, arguments: dict, teks: str = "") -> None:
        self.tool_name = tool_name
        self.arguments = arguments
        self.teks = teks
        self.dipanggil = 0

    @property
    def is_configured(self) -> bool:
        return True

    async def chat(self, messages, *, tools=None, temperature=0.2):  # noqa: ANN001
        self.dipanggil += 1
        return LLMReply(tool_name=self.tool_name, tool_arguments=self.arguments)

    async def complete(self, *, system, user, temperature=0.3):  # noqa: ANN001
        self.dipanggil += 1
        return self.teks


def test_limit_diisi_dari_pertanyaan(siapkan_database) -> None:
    _profil()
    llm = LLMpalsu("recommend_scholarships", {"limit": None})
    agent = ScholarshipAgent(llm=llm)

    call = _jalankan(agent.plan_tool_call(AgentRequest(query="rekomendasi 5 beasiswa")))

    assert call is not None
    assert call.name == "recommend_scholarships"
    assert call.arguments["limit"] == 5


# ── 2. narasi LLM dimatikan untuk agent berdaftar ─────────────────
def test_beasiswa_tidak_memakai_narasi_llm(siapkan_database) -> None:
    profil = _profil()
    llm = LLMpalsu(
        "recommend_scholarships",
        {},
        teks="5 Beasiswa yang Cocok:\n1. Beasiswa Karangan Saya\n",
    )
    agent = ScholarshipAgent(llm=llm)

    faktanya = _jalankan(scholarship_tools.recommend_scholarships(limit=3, student_id=profil.id))
    jawaban = _jalankan(
        agent.narrate(AgentRequest(query="rekomendasi 3 beasiswa", student_id=profil.id), faktanya)
    )

    assert llm.dipanggil == 0, "narasi LLM tidak boleh dipakai untuk daftar beasiswa"
    assert "Beasiswa Karangan Saya" not in jawaban
    assert jawaban == agent.render_result(
        AgentRequest(query="rekomendasi 3 beasiswa", student_id=profil.id), faktanya
    )


def test_kampus_tidak_memakai_narasi_llm() -> None:
    assert CampusAgent.pakai_narasi_llm is False
    assert ScholarshipAgent.pakai_narasi_llm is False
    assert ProfileAgent.pakai_narasi_llm is False


# ── 3. tautan pendaftaran ─────────────────────────────────────────
def test_tautan_pendaftaran_memakai_google_dan_markdown(siapkan_database) -> None:
    profil = _profil()
    faktanya = _jalankan(scholarship_tools.recommend_scholarships(limit=5, student_id=profil.id))
    teks = scholarship_tools.render(faktanya)

    assert "duckduckgo" not in teks.lower(), "DuckDuckGo tidak dipakai lagi"
    assert "[buka halaman](" in teks, "tautan harus markdown agar bisa diklik"
    assert "google.com/search" in teks

    # Semua tautan yang muncul harus URL http(s) yang sah.
    for tautan in re.findall(r"\[buka halaman\]\(([^)]+)\)", teks):
        assert tautan.startswith("http")


def test_jumlah_di_render_sesuai_permintaan(siapkan_database) -> None:
    profil = _profil()
    faktanya = _jalankan(scholarship_tools.recommend_scholarships(limit=5, student_id=profil.id))

    assert len(faktanya["matches"]) <= 5
    teks = scholarship_tools.render(faktanya)
    nomor = re.findall(r"^(\d+)\. ", teks, flags=re.MULTILINE)
    assert nomor == [str(i) for i in range(1, len(faktanya["matches"]) + 1)]
