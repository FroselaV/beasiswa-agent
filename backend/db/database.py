"""Lapisan database (SQLite): skema, koneksi, dan inisialisasi.

Kenapa SQLite?
  - tanpa server, cukup satu file -> mudah didemokan dan dilampirkan
  - tipe data JSON disimpan sebagai TEXT (json.dumps) di dalam kolom
  - semua akses lewat `backend/db/repositories.py` supaya agent tidak menulis SQL
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ── profil mahasiswa ──────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS students (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    email               TEXT,
    university          TEXT,
    major               TEXT NOT NULL DEFAULT '',
    degree              TEXT NOT NULL DEFAULT 'S1',
    student_status      TEXT NOT NULL DEFAULT 'mahasiswa',
    target_degree       TEXT,
    semester            INTEGER,
    gpa                 REAL NOT NULL DEFAULT 0,
    grade_average       REAL,
    destination_country TEXT,
    destination_countries TEXT NOT NULL DEFAULT '[]',
    field_interest      TEXT NOT NULL DEFAULT '[]',
    english_score       INTEGER,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_accounts (
    id              TEXT PRIMARY KEY,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name            TEXT NOT NULL DEFAULT '',
    password_salt   TEXT NOT NULL,
    password_hash   TEXT NOT NULL,
    student_id      TEXT NOT NULL UNIQUE REFERENCES students(id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash  TEXT PRIMARY KEY,
    account_id  TEXT NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
    expires_at  TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS student_experiences (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    role        TEXT,
    year        INTEGER,
    level       TEXT,
    description TEXT
);

CREATE TABLE IF NOT EXISTS student_skills (
    student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    level      INTEGER NOT NULL DEFAULT 3,
    PRIMARY KEY (student_id, name)
);

CREATE TABLE IF NOT EXISTS profile_analyses (
    id              TEXT PRIMARY KEY,
    student_id      TEXT NOT NULL,
    strengths       TEXT NOT NULL DEFAULT '[]',
    weaknesses      TEXT NOT NULL DEFAULT '[]',
    skill_gaps      TEXT NOT NULL DEFAULT '[]',
    development     TEXT NOT NULL DEFAULT '[]',
    readiness_score REAL NOT NULL DEFAULT 0,
    summary         TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL
);

-- ── katalog beasiswa ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS scholarships (
    id                   TEXT PRIMARY KEY,
    name                 TEXT NOT NULL,
    provider             TEXT NOT NULL,
    country              TEXT NOT NULL,
    degree_levels        TEXT NOT NULL DEFAULT '[]',
    fields               TEXT NOT NULL DEFAULT '[]',
    min_gpa              REAL NOT NULL DEFAULT 0,
    funding              TEXT NOT NULL DEFAULT '',
    funding_amount       INTEGER,
    deadline             TEXT,
    requirements         TEXT NOT NULL DEFAULT '[]',
    benefits             TEXT NOT NULL DEFAULT '[]',
    language_requirement TEXT,
    source_url           TEXT,
    apply_url            TEXT
);

-- ── katalog kampus & program studi ───────────────────────────────
CREATE TABLE IF NOT EXISTS universities (
    id                    TEXT PRIMARY KEY,
    name                  TEXT NOT NULL,
    country               TEXT NOT NULL,
    city                  TEXT,
    ranking               INTEGER,
    profile               TEXT NOT NULL DEFAULT '',
    admission_requirements TEXT NOT NULL DEFAULT '[]',
    website               TEXT
);

CREATE TABLE IF NOT EXISTS study_programs (
    id           TEXT PRIMARY KEY,
    university_id TEXT NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    degree       TEXT NOT NULL DEFAULT 'S1',
    faculty      TEXT,
    accreditation TEXT,
    description  TEXT NOT NULL DEFAULT '',
    competencies TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS program_courses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    program_id  TEXT NOT NULL REFERENCES study_programs(id) ON DELETE CASCADE,
    semester    INTEGER NOT NULL,
    name        TEXT NOT NULL,
    credits     INTEGER NOT NULL DEFAULT 3,
    competencies TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS career_prospects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    program_id  TEXT NOT NULL REFERENCES study_programs(id) ON DELETE CASCADE,
    position    TEXT NOT NULL,
    industry    TEXT,
    salary_range TEXT
);

-- ── hasil rekomendasi (agar bisa direproduksi) ───────────────────
CREATE TABLE IF NOT EXISTS recommendation_runs (
    id               TEXT PRIMARY KEY,
    student_id       TEXT,
    min_score        REAL NOT NULL DEFAULT 0,
    profile_snapshot TEXT,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recommendation_items (
    run_id         TEXT NOT NULL REFERENCES recommendation_runs(id) ON DELETE CASCADE,
    scholarship_id TEXT NOT NULL,
    score          REAL NOT NULL,
    breakdown      TEXT NOT NULL DEFAULT '{}',
    reasons        TEXT NOT NULL DEFAULT '[]',
    gaps           TEXT NOT NULL DEFAULT '[]',
    rank           INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, scholarship_id)
);

-- ── kandidat kampus hasil pencarian web (menunggu persetujuan) ──
CREATE TABLE IF NOT EXISTS campus_candidates (
    id                     TEXT PRIMARY KEY,
    name                   TEXT NOT NULL,
    country                TEXT,
    city                   TEXT,
    website                TEXT,
    source_url             TEXT,
    admission_requirements TEXT NOT NULL DEFAULT '[]',
    programs               TEXT NOT NULL DEFAULT '[]',
    status                 TEXT NOT NULL DEFAULT 'pending',
    confidence             REAL NOT NULL DEFAULT 0,
    notes                  TEXT,
    found_at               TEXT NOT NULL
);

-- ── catatan notifikasi email (mencegah kirim dobel) ──────────────
CREATE TABLE IF NOT EXISTS notification_log (
    id          TEXT PRIMARY KEY,
    student_id  TEXT,
    jenis       TEXT NOT NULL,          -- beasiswa | kegiatan
    ref_id      TEXT NOT NULL,          -- id beasiswa / kegiatan
    ambang_hari INTEGER NOT NULL,       -- 7 atau 3
    penerima    TEXT,
    status      TEXT NOT NULL,          -- terkirim | gagal | simulasi
    keterangan  TEXT,
    dibuat_at   TEXT NOT NULL,
    UNIQUE (jenis, ref_id, ambang_hari)
);

-- ── kegiatan mahasiswa (Productivity Agent) ──────────────────────
CREATE TABLE IF NOT EXISTS activities (
    id                 TEXT PRIMARY KEY,
    student_id         TEXT,
    nama               TEXT NOT NULL,
    jenis              TEXT NOT NULL DEFAULT 'akademik',
    mulai              TEXT,
    selesai            TEXT,
    tenggat            TEXT,
    kepentingan        INTEGER NOT NULL DEFAULT 3,
    catatan            TEXT,
    selesai_dikerjakan INTEGER NOT NULL DEFAULT 0,
    dibuat_at          TEXT NOT NULL
);

-- ── latihan soal ujian beasiswa (Exam Preparation Agent) ────────
CREATE TABLE IF NOT EXISTS exam_sessions (
    id          TEXT PRIMARY KEY,
    student_id  TEXT,
    kategori    TEXT NOT NULL DEFAULT 'campuran',
    tingkat     TEXT NOT NULL DEFAULT 'sedang',
    batas_detik INTEGER NOT NULL DEFAULT 450,
    soal        TEXT NOT NULL DEFAULT '[]',
    rincian     TEXT NOT NULL DEFAULT '[]',
    skor        REAL,
    benar       INTEGER NOT NULL DEFAULT 0,
    total       INTEGER NOT NULL DEFAULT 0,
    mulai_at    TEXT NOT NULL,
    selesai_at  TEXT
);

-- ── sumber belajar hasil pencarian web (kursus/sertifikasi/lomba) ──
CREATE TABLE IF NOT EXISTS development_resources (
    url      TEXT PRIMARY KEY,
    title    TEXT NOT NULL,
    snippet  TEXT,
    kind     TEXT,
    jurusan  TEXT,
    -- asal = 'jurusan' (dari jurusan kuliah) atau 'minat' (dari bidang minat)
    minat    TEXT,
    asal     TEXT NOT NULL DEFAULT 'jurusan',
    found_at TEXT NOT NULL
);

-- ── sinkronisasi katalog beasiswa ───────────────────────────────
-- Sumber yang diperiksa saat pengecekan otomatis.
CREATE TABLE IF NOT EXISTS scholarship_sources (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    url          TEXT NOT NULL,
    country      TEXT,
    kind         TEXT NOT NULL DEFAULT 'listing',
    active       INTEGER NOT NULL DEFAULT 1,
    last_checked TEXT
);

-- Kandidat hasil ekstraksi: BELUM masuk katalog, menunggu persetujuan.
CREATE TABLE IF NOT EXISTS scholarship_candidates (
    id                   TEXT PRIMARY KEY,
    name                 TEXT NOT NULL,
    provider             TEXT NOT NULL,
    country              TEXT,
    degree_levels        TEXT NOT NULL DEFAULT '[]',
    fields               TEXT NOT NULL DEFAULT '[]',
    min_gpa              REAL NOT NULL DEFAULT 0,
    funding              TEXT NOT NULL DEFAULT '',
    funding_amount       INTEGER,
    deadline             TEXT,
    requirements         TEXT NOT NULL DEFAULT '[]',
    benefits             TEXT NOT NULL DEFAULT '[]',
    language_requirement TEXT,
    source_url           TEXT,
    found_at             TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'pending',
    confidence           REAL NOT NULL DEFAULT 0,
    notes                TEXT,
    raw                  TEXT
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id               TEXT PRIMARY KEY,
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    trigger          TEXT NOT NULL,
    status           TEXT NOT NULL,
    sources_checked  INTEGER NOT NULL DEFAULT 0,
    pages_fetched    INTEGER NOT NULL DEFAULT 0,
    candidates_found INTEGER NOT NULL DEFAULT 0,
    candidates_new   INTEGER NOT NULL DEFAULT 0,
    error            TEXT
);

-- ── metadata (versi seed katalog) ────────────────────────────────
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ── perencanaan keuangan mahasiswa (Finance Agent) ──────────────
CREATE TABLE IF NOT EXISTS financial_budgets (
    id                TEXT PRIMARY KEY,
    student_id        TEXT,
    anggaran_bulanan  REAL NOT NULL DEFAULT 0,
    mata_uang         TEXT NOT NULL DEFAULT 'IDR',
    persen_pokok      REAL NOT NULL DEFAULT 50,
    persen_akademik   REAL NOT NULL DEFAULT 20,
    persen_tabungan   REAL NOT NULL DEFAULT 20,
    persen_pribadi    REAL NOT NULL DEFAULT 10,
    updated_at        TEXT
);

CREATE TABLE IF NOT EXISTS financial_expenses (
    id          TEXT PRIMARY KEY,
    student_id  TEXT,
    deskripsi   TEXT NOT NULL,
    kategori    TEXT NOT NULL,
    jumlah      REAL NOT NULL,
    tanggal     TEXT NOT NULL,
    dibuat_at   TEXT
);

-- Perubahan profil yang diajukan lewat chatbot setelah profil dikunci.
-- status: menunggu -> diterapkan | dibatalkan (setiap perubahan tercatat).
CREATE TABLE IF NOT EXISTS profile_changes (
    id          TEXT PRIMARY KEY,
    student_id  TEXT NOT NULL,
    bagian      TEXT NOT NULL,
    pesan       TEXT NOT NULL,
    sebelum     TEXT NOT NULL,
    sesudah     TEXT NOT NULL,
    ringkas     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'menunggu',
    dibuat_at   TEXT NOT NULL,
    diterapkan_at TEXT
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connection(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    from backend.core.config import get_settings

    target = Path(path) if path else get_settings().db_file
    conn = connect(target)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


#: Kolom yang ditambahkan setelah rilis pertama. `CREATE TABLE IF NOT EXISTS`
#: tidak menambah kolom pada tabel yang sudah ada, jadi perlu ALTER TABLE.
MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    ("user_accounts", "name", "TEXT NOT NULL DEFAULT ''"),
    ("students", "destination_countries", "TEXT NOT NULL DEFAULT '[]'"),
    ("scholarships", "apply_url", "TEXT"),
    ("recommendation_runs", "profile_snapshot", "TEXT"),
    ("students", "student_status", "TEXT NOT NULL DEFAULT 'mahasiswa'"),
    ("students", "target_degree", "TEXT"),
    ("students", "grade_average", "REAL"),
    ("development_resources", "minat", "TEXT"),
    ("development_resources", "asal", "TEXT NOT NULL DEFAULT 'jurusan'"),
    # Waktu profil dikunci; terisi = profil tidak boleh diubah lagi.
    ("students", "locked_at", "TEXT"),
    ("notification_log", "student_id", "TEXT"),
    # Catatan soal yang diganti lewat prompt saat latihan berjalan.
    ("exam_sessions", "ganti_log", "TEXT NOT NULL DEFAULT '[]'"),
)


def _apply_migrations(conn) -> None:
    for tabel, kolom, deklarasi in MIGRATIONS:
        ada = {row["name"] for row in conn.execute(f"PRAGMA table_info({tabel})")}
        if kolom not in ada:
            conn.execute(f"ALTER TABLE {tabel} ADD COLUMN {kolom} {deklarasi}")


def init_db(path: Path | str | None = None) -> Path:
    """Buat tabel bila belum ada, lalu isi katalog dari data/*.json."""
    from backend.core.config import get_settings

    target = Path(path) if path else get_settings().db_file
    with connection(target) as conn:
        conn.executescript(SCHEMA)
        _apply_migrations(conn)

    from backend.db.seed import seed_catalog, seed_sources

    seed_catalog(target)
    seed_sources(target)
    return target


def db_path() -> Path:
    from backend.core.config import get_settings

    return get_settings().db_file
