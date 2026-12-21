"""Simulasi skenario profil untuk mengisi dataset EDA.

Menjalankan penskoran rekomendasi untuk banyak kombinasi profil (IPK, jenjang,
negara tujuan), lalu menyimpan hasilnya ke `recommendation_runs` +
`recommendation_items` beserta snapshot profil.

PENTING: data ini adalah SIMULASI SKENARIO, bukan data penerima beasiswa nyata.
Tujuannya menghasilkan dataset yang cukup beragam untuk dianalisis (EDA).

Cara pakai:
    python scripts/simulasi_skenario.py
    python scripts/simulasi_skenario.py --db storage/app.db
"""

from __future__ import annotations

import argparse
from datetime import date
from itertools import product
from pathlib import Path
from typing import Any

from backend.db import db_path, init_db
from backend.db import repositories as repo
from shared.schemas import Experience, Skill, StudentProfile

from agents.scholarship_agent.scoring import rank_scholarships

#: Kombinasi yang dijalankan.
DAFTAR_IPK = (2.8, 3.2, 3.6, 3.9)
DAFTAR_JENJANG = ("S1", "S2", "S3")
DAFTAR_NEGARA = (
    ["Indonesia"],
    ["Inggris"],
    ["Amerika Serikat", "Belanda"],
)

SKILL_DASAR = (
    ("Analisis data", 4),
    ("Komunikasi", 3),
    ("Penulisan laporan", 4),
)


def buat_profil(ipk: float, jenjang: str, negara: list[str]) -> StudentProfile:
    """Profil sintetis yang konsisten dengan kombinasi yang diminta."""
    # Skor bahasa mengikuti IPK supaya korelasinya wajar, bukan acak.
    english = int(450 + ipk * 40)
    jumlah_skill = 2 if ipk < 3.0 else 3 if ipk < 3.6 else 4

    return StudentProfile(
        name=f"Simulasi {jenjang} IPK {ipk:.1f} {negara[0]}",
        major="Ilmu Hukum" if jenjang == "S1" else "Sistem Informasi",
        degree=jenjang,
        semester=6,
        gpa=ipk,
        destination_countries=negara,
        field_interest=["Hukum Internasional", "Data"],
        english_score=english,
        experiences=[
            Experience(kind="organisasi", title="BEM", role="Anggota", level="lokal"),
            *(
                [Experience(kind="prestasi", title="Juara Lomba", level="nasional")]
                if ipk >= 3.6
                else []
            ),
        ],
        skills=[Skill(name=nama, level=level) for nama, level in SKILL_DASAR[:jumlah_skill]],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulasi skenario profil")
    parser.add_argument("--db", default=None, help="path database (default dari .env)")
    args = parser.parse_args()

    if args.db:
        target = init_db(Path(args.db))
    else:
        target = init_db()
    print(f"database : {target}")

    katalog = repo.list_scholarships()
    terbuka = [
        item
        for item in katalog
        if not item.deadline or date.fromisoformat(item.deadline[:10]) >= date.today()
    ]
    print(f"katalog  : {len(katalog)} beasiswa ({len(terbuka)} masih terbuka)")

    kombinasi = list(product(DAFTAR_IPK, DAFTAR_JENJANG, DAFTAR_NEGARA))
    print(f"skenario : {len(kombinasi)} kombinasi profil\n")

    total_run = 0
    total_baris = 0
    for ipk, jenjang, negara in kombinasi:
        profil = buat_profil(ipk, jenjang, negara)
        matches = rank_scholarships(profil, terbuka)
        if not matches:
            continue

        label = f"sim-{jenjang}-{str(ipk).replace('.', '')}-{negara[0].split()[0].lower()}"
        repo.save_recommendation_run(label, matches, profile=profil)
        total_run += 1
        total_baris += len(matches)
        print(
            f"  {label:28s} skor tertinggi {matches[0].score:5.1f} "
            f"({matches[0].scholarship.name[:32]})"
        )

    print(f"\nselesai: {total_run} run, {total_baris} baris skor tersimpan")
    print("berikutnya: python scripts/export_dataset.py")


if __name__ == "__main__":
    main()
