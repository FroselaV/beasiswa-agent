"""Test bahwa LangChain & LangGraph benar-benar dipakai (bukan import hiasan).

File ini juga menjadi penjaga syarat mata kuliah: dosen meminta kode agent
memuat `from langchain` dan `from langgraph`, dan keduanya harus dipakai.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from shared.exceptions import AgentExecutionError
from shared.llm import LLMClient, ke_pesan_langchain
from shared.tools import Tool, object_schema

AKAR = Path(__file__).resolve().parents[1]


def _jalankan(coro):
    return asyncio.run(coro)


async def _tool_contoh(student_id: str | None = None, limit: int = 3) -> dict:
    return {"action": "contoh", "student_id": student_id, "limit": limit}


def _buat_tool() -> Tool:
    return Tool(
        name="tool_contoh",
        description="Tool untuk pengujian.",
        parameters=object_schema(
            {
                "student_id": {"type": "string"},
                "limit": {"type": "integer"},
            }
        ),
        handler=_tool_contoh,
    )


# ── 1. LangChain dipakai di kode agent ─────────────────────────────
def _kode(relatif: str) -> str:
    return (AKAR / relatif).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("berkas", "pola"),
    [
        ("agents/base.py", "from langchain_core.messages import"),
        ("shared/llm.py", "from langchain_core.messages import"),
        ("shared/llm.py", "from langchain_openai import ChatOpenAI"),
        ("shared/tools.py", "from langchain_core.tools import StructuredTool"),
        ("shared/tools.py", "from langchain_core.utils.function_calling import"),
        ("backend/orchestration/graph.py", "from langgraph.graph import"),
        ("backend/orchestration/graph.py", "from langgraph.checkpoint.memory import"),
    ],
)
def test_import_langchain_langgraph_ada(berkas: str, pola: str) -> None:
    assert pola in _kode(berkas), f"{berkas} tidak memuat {pola}"


def test_agent_tidak_lagi_menyusun_dict_pesan() -> None:
    """agents/base.py memakai HumanMessage/SystemMessage, bukan dict role."""
    kode = _kode("agents/base.py")
    assert "HumanMessage(content=request.query)" in kode
    assert '"role": "user"' not in kode


# ── 2. Tool memakai StructuredTool ─────────────────────────────────
def test_tool_dibungkus_langchain() -> None:
    from langchain_core.tools import StructuredTool

    alat = _buat_tool().as_langchain_tool()

    assert isinstance(alat, StructuredTool)
    assert alat.name == "tool_contoh"


def test_skema_dihasilkan_langchain() -> None:
    skema = _buat_tool().schema()

    assert skema["type"] == "function"
    assert skema["function"]["name"] == "tool_contoh"
    assert "parameters" in skema["function"]


def test_tool_dieksekusi_lewat_langchain() -> None:
    hasil = _jalankan(_buat_tool().run({"student_id": "stu-1", "limit": 5}))

    assert hasil == {"action": "contoh", "student_id": "stu-1", "limit": 5}


def test_argumen_salah_ditolak() -> None:
    with pytest.raises(AgentExecutionError):
        _jalankan(_buat_tool().run({"tidak_ada_field": 1}))


# ── 3. Konversi pesan ──────────────────────────────────────────────
def test_dict_diubah_menjadi_pesan_langchain() -> None:
    hasil = ke_pesan_langchain(
        [
            {"role": "system", "content": "kamu asisten"},
            {"role": "user", "content": "halo"},
            {"role": "assistant", "content": "hai"},
        ]
    )

    assert isinstance(hasil[0], SystemMessage)
    assert isinstance(hasil[1], HumanMessage)
    assert isinstance(hasil[2], AIMessage)
    assert hasil[0].content == "kamu asisten"


def test_pesan_langchain_tidak_diubah_ulang() -> None:
    asli = HumanMessage(content="sudah pesan")
    hasil = ke_pesan_langchain([asli])

    assert hasil[0] is asli


# ── 4. Mode mock tetap tanpa jaringan ──────────────────────────────
def test_mock_tidak_memanggil_jaringan() -> None:
    llm = LLMClient(provider="mock")

    assert llm.is_configured is False
    assert llm.name == "mock"

    balasan = _jalankan(llm.chat([{"role": "user", "content": "halo"}]))
    assert balasan.content == ""
    assert balasan.has_tool_call is False


def test_llm_tanpa_api_key_dianggap_mock() -> None:
    llm = LLMClient(provider="groq", model="x", base_url="https://contoh.test", api_key="")

    assert llm.is_configured is False
    assert llm.name == "mock"
