"""Ekspor dataset aplikasi ke CSV siap analisis (pandas / Excel / Colab).

Sumber: storage/app.db (SQLite). Hasil ditulis ke folder datasets/.

Cara pakai:
    python scripts/export_dataset.py
    python scripts/export_dataset.py --db lain.db --out datasets_lain
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

AKAR = Path(__file__).resolve().parents[1]
DB_DEFAULT = AKAR / "storage" / "app.db"
OUT_DEFAULT = AKAR / "datasets"


def _json(nilai: str | None, default: Any) -> Any:
    if not nilai:
        return default
    try:
        return json.loads(nilai)
    except json.JSONDecodeError:
        return default


def _bersih(nilai: Any) -> Any:
    """Ubah list/dict menjadi teks CSV yang ramah Excel."""
    if isinstance(nilai, (list, tuple)):
        return " | ".join(str(item) for item in nilai)
    if isinstance(nilai, dict):
        return json.dumps(nilai, ensure_ascii=False)
    return nilai


def pastikan_skema(conn: sqlite3.Connection) -> None:
    """Tambahkan kolom baru pada database lama tanpa menghapus data.

    Exporter harus bisa jalan walau aplikasi belum pernah dijalankan setelah
    pembaruan skema.
    """
    tambahan = {"recommendation_runs": {"profile_snapshot": "TEXT"}}
    for tabel, kolom in tambahan.items():
        ada = {row["name"] for row in conn.execute(f"PRAGMA table_info({tabel})")}
        for nama, tipe in kolom.items():
            if nama not in ada:
                conn.execute(f"ALTER TABLE {tabel} ADD COLUMN {nama} {tipe}")
        conn.commit()


def tulis(path: Path, baris: list[dict[str, Any]], kolom: list[str]) -> int:
    with path.open("w", newline="", encoding="utf-8-sig") as berkas:
        penulis = csv.DictWriter(berkas, fieldnames=kolom, extrasaction="ignore")
        penulis.writeheader()
        for item in baris:
            penulis.writerow({k: _bersih(item.get(k)) for k in kolom})
    return len(baris)


def ekspor(db: Path, out: Path) -> dict[str, int]:
    if not db.exists():
        raise SystemExit(f"Database tidak ditemukan: {db}")

    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    pastikan_skema(conn)

    hasil: dict[str, int] = {}

    # ── 1. katalog beasiswa ─────────────────────────────────────────
    katalog = [dict(row) for row in conn.execute("SELECT * FROM scholarships")]
    for item in katalog:
        item.pop("benefits", None)
        item["degree_levels_text"] = item.pop("degree_levels", "[]")
        item["fields_text"] = item.pop("fields", "[]")
        item["requirements_text"] = item.pop("requirements", "[]")
        item["degree_count"] = len(_json(item["degree_levels_text"], []))
    hasil["scholarships.csv"] = tulis(
        out / "scholarships.csv",
        katalog,
        [
            "id", "name", "provider", "country", "degree_levels_text", "degree_count",
            "fields_text", "min_gpa", "funding", "funding_amount", "deadline",
            "language_requirement", "requirements_text", "source_url", "apply_url",
        ],
    )

    # ── 2. dataset utama: skor rekomendasi ──────────────────────────
    baris: list[dict[str, Any]] = []
    query = """
        SELECT ri.run_id, ri.scholarship_id, ri.score, ri.breakdown, ri.reasons,
               ri.gaps, ri.rank,
               rr.created_at, rr.student_id, rr.profile_snapshot,
               s.name AS scholarship_name, s.country, s.provider, s.min_gpa,
               s.funding_amount, s.deadline, s.degree_levels
        FROM recommendation_items ri
        LEFT JOIN recommendation_runs rr ON rr.id = ri.run_id
        LEFT JOIN scholarships s ON s.id = ri.scholarship_id
        ORDER BY rr.created_at, ri.rank
    """
    for row in conn.execute(query):
        breakdown = _json(row["breakdown"], {})
        profil = _json(row["profile_snapshot"], {}) or {}
        negara = profil.get("destination_countries") or []
        if not negara and profil.get("destination_country"):
            negara = [profil["destination_country"]]

        baris.append(
            {
                "run_id": row["run_id"],
                "created_at": row["created_at"],
                "student_id": row["student_id"],
                "scholarship_id": row["scholarship_id"],
                "scholarship_name": row["scholarship_name"],
                "country": row["country"],
                "provider": row["provider"],
                "deadline": row["deadline"],
                "min_gpa": row["min_gpa"],
                "funding_amount": row["funding_amount"],
                "degree_levels_text": _bersih(_json(row["degree_levels"], [])),
                "rank": row["rank"],
                "score": row["score"],
                "comp_gpa": breakdown.get("gpa"),
                "comp_field": breakdown.get("field"),
                "comp_degree": breakdown.get("degree"),
                "comp_country": breakdown.get("country"),
                "comp_achievement": breakdown.get("achievement"),
                "comp_deadline": breakdown.get("deadline"),
                "n_reasons": len(_json(row["reasons"], [])),
                "n_gaps": len(_json(row["gaps"], [])),
                # snapshot profil saat rekomendasi dihitung
                "profile_name": profil.get("name"),
                "profile_major": profil.get("major"),
                "profile_degree": profil.get("degree"),
                "profile_semester": profil.get("semester"),
                "profile_gpa": profil.get("gpa"),
                "profile_english_itp": profil.get("english_score"),
                "profile_countries": _bersih(negara),
                "profile_n_skills": len(profil.get("skills") or []),
                "profile_n_experiences": len(profil.get("experiences") or []),
                "profile_field_interest": _bersih(profil.get("field_interest") or []),
            }
        )
    hasil["recommendation_items.csv"] = tulis(
        out / "recommendation_items.csv",
        baris,
        [
            "run_id", "created_at", "student_id", "scholarship_id", "scholarship_name",
            "country", "provider", "deadline", "min_gpa", "funding_amount",
            "degree_levels_text", "rank", "score",
            "comp_gpa", "comp_field", "comp_degree", "comp_country",
            "comp_achievement", "comp_deadline", "n_reasons", "n_gaps",
            "profile_name", "profile_major", "profile_degree", "profile_semester",
            "profile_gpa", "profile_english_itp", "profile_countries",
            "profile_n_skills", "profile_n_experiences", "profile_field_interest",
        ],
    )

    # ── 3. katalog kampus & prodi ───────────────────────────────────
    prodi = [
        dict(row)
        for row in conn.execute(
            """
            SELECT sp.id, u.name AS university, u.country, u.city, u.ranking,
                   sp.name AS program, sp.degree, sp.faculty, sp.accreditation,
                   COUNT(DISTINCT pc.id) AS n_courses,
                   COALESCE(SUM(pc.credits), 0) AS total_credits,
                   COUNT(DISTINCT cp.id) AS n_careers
            FROM study_programs sp
            LEFT JOIN universities u ON u.id = sp.university_id
            LEFT JOIN program_courses pc ON pc.program_id = sp.id
            LEFT JOIN career_prospects cp ON cp.program_id = sp.id
            GROUP BY sp.id
            ORDER BY u.name, sp.name
            """
        )
    ]
    hasil["programs.csv"] = tulis(
        out / "programs.csv",
        prodi,
        [
            "id", "university", "country", "city", "ranking", "program", "degree",
            "faculty", "accreditation", "n_courses", "total_credits", "n_careers",
        ],
    )

    kursus = [
        dict(row)
        for row in conn.execute(
            """
            SELECT sp.name AS program, u.name AS university, pc.semester, pc.name,
                   pc.credits
            FROM program_courses pc
            LEFT JOIN study_programs sp ON sp.id = pc.program_id
            LEFT JOIN universities u ON u.id = sp.university_id
            ORDER BY sp.name, pc.semester, pc.id
            """
        )
    ]
    hasil["courses.csv"] = tulis(
        out / "courses.csv", kursus, ["university", "program", "semester", "name", "credits"]
    )

    karier = [
        dict(row)
        for row in conn.execute(
            """
            SELECT sp.name AS program, u.name AS university, cp.position,
                   cp.industry, cp.salary_range
            FROM career_prospects cp
            LEFT JOIN study_programs sp ON sp.id = cp.program_id
            LEFT JOIN universities u ON u.id = sp.university_id
            ORDER BY sp.name
            """
        )
    ]
    hasil["careers.csv"] = tulis(
        out / "careers.csv",
        karier,
        ["university", "program", "position", "industry", "salary_range"],
    )

    # ── 4. operasional sistem ───────────────────────────────────────
    sinkron = [dict(row) for row in conn.execute("SELECT * FROM sync_runs ORDER BY started_at")]
    hasil["sync_runs.csv"] = tulis(
        out / "sync_runs.csv",
        sinkron,
        [
            "id", "started_at", "finished_at", "trigger", "status",
            "sources_checked", "pages_fetched", "candidates_found", "candidates_new",
            "error",
        ],
    )

    kandidat = []
    for row in conn.execute("SELECT * FROM scholarship_candidates ORDER BY found_at"):
        item = dict(row)
        item["degree_levels_text"] = item.pop("degree_levels", "[]")
        item["fields_text"] = item.pop("fields", "[]")
        item.pop("requirements", None)
        item.pop("benefits", None)
        item.pop("raw", None)
        kandidat.append(item)
    hasil["scholarship_candidates.csv"] = tulis(
        out / "scholarship_candidates.csv",
        kandidat,
        [
            "id", "name", "provider", "country", "min_gpa", "deadline", "status",
            "confidence", "found_at", "source_url", "degree_levels_text", "fields_text",
        ],
    )

    sumber = [dict(row) for row in conn.execute("SELECT * FROM development_resources ORDER BY found_at")]
    hasil["development_resources.csv"] = tulis(
        out / "development_resources.csv",
        sumber,
        ["url", "title", "kind", "jurusan", "found_at", "snippet"],
    )

    analisis = []
    for row in conn.execute("SELECT * FROM profile_analyses ORDER BY created_at"):
        item = dict(row)
        item["n_strengths"] = len(_json(item.pop("strengths", "[]"), []))
        item["n_weaknesses"] = len(_json(item.pop("weaknesses", "[]"), []))
        item["n_gaps"] = len(_json(item.pop("skill_gaps", "[]"), []))
        item["n_development"] = len(_json(item.pop("development", "[]"), []))
        analisis.append(item)
    hasil["profile_analyses.csv"] = tulis(
        out / "profile_analyses.csv",
        analisis,
        [
            "id", "student_id", "readiness_score", "n_strengths", "n_weaknesses",
            "n_gaps", "n_development", "created_at",
        ],
    )

    conn.close()
    return hasil


def tulis_readme(out: Path, jumlah: dict[str, int]) -> None:
    baris = [
        "# Dataset untuk EDA",
        "",
        "Dihasilkan otomatis oleh `scripts/export_dataset.py` dari `storage/app.db`.",
        "Semua angka adalah keluaran nyata sistem (bukan data karangan), tetapi",
        "**bersifat simulasi skenario**: profil mahasiswa dibuat untuk menguji",
        "algoritma rekomendasi, bukan data penerima beasiswa sesungguhnya.",
        "",
        "## Berkas",
        "",
        "| Berkas | Baris | Isi |",
        "|---|---|---|",
        f"| `scholarships.csv` | {jumlah.get('scholarships.csv', 0)} | katalog beasiswa: negara, jenjang, min IPK, dana, deadline, tautan |",
        f"| `recommendation_items.csv` | {jumlah.get('recommendation_items.csv', 0)} | **dataset utama**: skor tiap beasiswa per run + 6 komponen + snapshot profil |",
        f"| `programs.csv` | {jumlah.get('programs.csv', 0)} | prodi per kampus: akreditasi, jumlah mata kuliah, SKS, jumlah prospek karier |",
        f"| `courses.csv` | {jumlah.get('courses.csv', 0)} | mata kuliah per prodi (semester, SKS) |",
        f"| `careers.csv` | {jumlah.get('careers.csv', 0)} | prospek karier per prodi |",
        f"| `sync_runs.csv` | {jumlah.get('sync_runs.csv', 0)} | log pengecekan katalog: halaman diperiksa, kandidat ditemukan |",
        f"| `scholarship_candidates.csv` | {jumlah.get('scholarship_candidates.csv', 0)} | hasil ekstraksi web: status approved/rejected/pending |",
        f"| `development_resources.csv` | {jumlah.get('development_resources.csv', 0)} | kursus/sertifikasi hasil pencarian Tavily |",
        f"| `profile_analyses.csv` | {jumlah.get('profile_analyses.csv', 0)} | skor kesiapan + jumlah kekuatan/kelemahan/celah |",
        "",
        "## Kolom penting di `recommendation_items.csv`",
        "",
        "| Kolom | Arti |",
        "|---|---|",
        "| `score` | skor akhir 0-100 |",
        "| `comp_gpa` .. `comp_deadline` | nilai 6 komponen (0-100) sebelum dibobot |",
        "| `rank` | urutan dalam satu run (1 = paling cocok) |",
        "| `profile_*` | snapshot profil saat skor dihitung (IPK, jurusan, negara tujuan, jumlah skill) |",
        "| `n_reasons` / `n_gaps` | berapa alasan cocok & syarat yang belum terpenuhi |",
        "",
        "## Cara membaca di Python",
        "",
        "```python",
        "import pandas as pd",
        'df = pd.read_csv("datasets/recommendation_items.csv")',
        "df[['comp_gpa','comp_field','comp_degree','comp_country',",
        "    'comp_achievement','comp_deadline','score']].corr()['score']",
        "```",
        "",
        "## Cara membaca di Excel",
        "",
        "Buka langsung file CSV-nya (UTF-8 dengan BOM, jadi terbaca di Excel Indonesia).",
        "",
    ]
    (out / "README.md").write_text("\n".join(baris), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ekspor dataset aplikasi ke CSV")
    parser.add_argument("--db", default=str(DB_DEFAULT), help="path database SQLite")
    parser.add_argument("--out", default=str(OUT_DEFAULT), help="folder tujuan")
    args = parser.parse_args()

    out = Path(args.out)
    jumlah = ekspor(Path(args.db), out)
    tulis_readme(out, jumlah)

    print(f"Database : {args.db}")
    print(f"Output   : {out}")
    print()
    total = 0
    for nama, baris in jumlah.items():
        total += baris
        print(f"  {nama:32s} {baris:6d} baris")
    print(f"\n  TOTAL {total} baris data")


if __name__ == "__main__":
    main()
