"""Agent 4 — Persiapan Ujian Beasiswa (Scholarship Exam Preparation)."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.exam_agent import tools as exam_tools
from shared.constants import AgentName
from shared.utils import normalize


class ExamAgent(BaseAgent):
    name = AgentName.EXAM
    description = (
        "Menyiapkan ujian tertulis seleksi beasiswa: latihan soal bahasa Inggris, "
        "numerik, logika, dan kemampuan akademik; kuis berbatas waktu; ganti soal; "
        "penilaian otomatis; pembahasan; serta pengelolaan riwayat latihan."
    )
    keywords = (
        "ujian",
        "exam",
        "latihan soal",
        "latihan ujian",
        "mock test",
        "soal",
        "kuis",
        "quiz",
        "try out",
        "tryout",
        "numerik",
        "logika",
        "pembahasan",
        "skor ujian",
        "latihan",
        "riwayat latihan",
        "riwayat",
        "kunci jawaban",
        "ganti soal",
        "tukar soal",
        "hapus riwayat",
        "reset riwayat",
        "latihan toefl",
        "soal toefl",
        "latihan ielts",
        "soal ielts",
    )
    tools = exam_tools.TOOLS
    pakai_narasi_llm = False

    def match_score(self, query: str) -> float:
        teks = normalize(query)
        # Jangan serobot pertanyaan biaya tes bahasa (milik Finance Agent).
        if any(k in teks for k in ("biaya ielts", "biaya toefl", "tabungan", "nabung", "anggaran")) and "soal" not in teks:
            return 0.0
        # "riwayat perubahan" milik Profile Agent, bukan riwayat latihan ujian.
        if "riwayat perubahan" in teks and "latihan" not in teks and "ujian" not in teks and "exam" not in teks:
            return 0.0
        return super().match_score(query)

    async def plan_tool_call(self, request):  # noqa: ANN001, ANN201
        pasti = (
            exam_tools.deteksi_ganti(request.query)
            or exam_tools.deteksi_pembahasan(request.query)
            or exam_tools.deteksi_riwayat_aksi(request.query)
        )
        if pasti is not None:
            return pasti
        return await super().plan_tool_call(request)

    def fallback_tool_call(self, request):  # noqa: ANN001, ANN201
        return exam_tools.detect_intent(request.query)

    def render_result(self, request, facts):  # noqa: ANN001, ANN201
        return exam_tools.render(facts)