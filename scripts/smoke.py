"""Uji cepat: inisialisasi DB, route agent, dan rekomendasi (tanpa server)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.core.config import reload_settings  # noqa: E402


def main() -> None:
    tmp = Path(tempfile.mkdtemp()) / "uji.db"
    import os

    os.environ["DATABASE_PATH"] = str(tmp)
    os.environ["LLM_PROVIDER"] = "mock"
    reload_settings()

    from backend.db import init_db
    from backend.db import repositories as repo
    from backend.orchestration.orchestrator import Orchestrator
    from shared.schemas import ChatRequest, Experience, Skill, StudentProfile

    print("=== init_db ===")
    path = init_db()
    print("db:", path)
    print("beasiswa:", repo.count_scholarships(), "| kampus:", repo.count_universities(),
          "| prodi:", repo.count_programs())

    print("\n=== simpan profil ===")
    profil = repo.upsert_student(
        StudentProfile(
            name="Tiara",
            university="Universitas Internasional Batam",
            major="Sistem Informasi",
            degree="S1",
            semester=5,
            gpa=3.72,
            destination_country="Inggris",
            field_interest=["Sistem Informasi", "Data"],
            english_score=550,
            experiences=[
                Experience(kind="organisasi", title="Himpunan Mahasiswa", role="Sekretaris", year=2025),
                Experience(kind="prestasi", title="Juara 2 Hackathon", level="nasional", year=2025),
            ],
            skills=[Skill(name="Python", level=4), Skill(name="SQL", level=4), Skill(name="Public speaking", level=3)],
        )
    )
    print("profil id:", profil.id, "| gpa:", profil.gpa)

    print("\n=== graph: tiga pertanyaan ===")
    orchestrator = Orchestrator()

    async def jalan() -> None:
        for query in (
            "analisis profil saya dan rencana pengembangan",
            "carikan beasiswa yang cocok untuk saya",
            "kurikulum Sistem Informasi di UIB seperti apa?",
            "halo apa kabar",
        ):
            hasil = await orchestrator.handle_chat(ChatRequest(message=query))
            print(f"\n--- {query}")
            print("agents:", [a.value for a in hasil.agents_used])
            print(hasil.answer[:600])

    asyncio.run(jalan())

    print("\n=== graph structure ===")
    skema = orchestrator.graph.graph.get_graph()
    print("nodes:", sorted(skema.nodes))
    print("edges:", len(skema.edges))
    print("\nSELESAI")


if __name__ == "__main__":
    main()
