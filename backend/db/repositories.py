"""Repository: satu-satunya tempat yang menulis SQL.

Agent dan route tidak boleh menyentuh SQL langsung, supaya bila nanti pindah
dari SQLite ke PostgreSQL cukup mengganti lapisan ini.
"""

from __future__ import annotations

import json
from datetime import datetime
from contextvars import ContextVar, Token
from typing import Any
from uuid import uuid4

from backend.db.database import connection
from difflib import SequenceMatcher

from shared.utils import kata_pencarian, normalize, slugify
from shared.schemas import (
    CareerProspect,
    Course,
    Experience,
    MatchResult,
    ProfileAnalysis,
    Scholarship,
    Skill,
    StudentProfile,
    StudyProgram,
    University,
)


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _loads(text: str | None, default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


_ACTIVE_STUDENT_ID: ContextVar[str | None] = ContextVar("active_student_id", default=None)


def set_active_student_id(student_id: str) -> Token[str | None]:
    return _ACTIVE_STUDENT_ID.set(student_id)


def reset_active_student_id(token: Token[str | None]) -> None:
    _ACTIVE_STUDENT_ID.reset(token)


def current_student_id() -> str | None:
    return _ACTIVE_STUDENT_ID.get()


def _scoped_student_id(student_id: str | None = None) -> str | None:
    """Authenticated request scope takes precedence over caller supplied ids."""
    active = current_student_id()
    return active if active else student_id


def create_user_account(email: str, salt: str, password_hash: str, name: str) -> dict[str, str] | None:
    account_id = f"usr-{uuid4().hex}"
    created = _now()
    with connection() as conn:
        if conn.execute("SELECT 1 FROM user_accounts WHERE email = ?", (email,)).fetchone():
            return None
        # Profil demo/legacy dengan email yang sama bukan otomatis milik akun baru.
        student_id = f"stu-{uuid4().hex}"
        conn.execute(
            "INSERT INTO students (id,name,email,major,degree,student_status,gpa,"
            "destination_countries,field_interest,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (student_id, name.strip(), email, "", "S1", "mahasiswa", 0, "[]", "[]", created, created),
        )
        conn.execute(
            "INSERT INTO user_accounts (id,email,name,password_salt,password_hash,student_id,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (account_id, email, name.strip(), salt, password_hash, student_id, created),
        )
    return {"id": account_id, "email": email, "student_id": student_id}


def get_user_account(email: str) -> dict[str, str] | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM user_accounts WHERE email = ?", (email,)).fetchone()
    return dict(row) if row else None


def create_auth_session(token_hash: str, account_id: str, expires_at: str) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO auth_sessions (token_hash,account_id,expires_at,created_at) VALUES (?,?,?,?)",
            (token_hash, account_id, expires_at, _now()),
        )


def get_auth_session(token_hash: str) -> dict[str, str] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT a.id AS account_id,a.email,a.name AS account_name,a.student_id,a.created_at AS account_created_at,s.expires_at "
            "FROM auth_sessions s JOIN user_accounts a ON a.id=s.account_id "
            "WHERE s.token_hash=? AND s.expires_at>?",
            (token_hash, _now()),
        ).fetchone()
        # Akun lama yang sempat menempel ke profil demo/legacy otomatis dipisahkan.
        # Profil yang lahir bersama akun (atau setelahnya) tetap dipertahankan.
        if row:
            student = conn.execute("SELECT created_at FROM students WHERE id=?", (row["student_id"],)).fetchone()
            if student and student["created_at"] < row["account_created_at"]:
                student_id = f"stu-{uuid4().hex}"
                now = _now()
                conn.execute(
                    "INSERT INTO students (id,name,email,major,degree,student_status,gpa,"
                    "destination_countries,field_interest,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (student_id, row["account_name"] or "Mahasiswa", row["email"], "", "S1", "mahasiswa", 0, "[]", "[]", now, now),
                )
                conn.execute("UPDATE user_accounts SET student_id=? WHERE id=?", (student_id, row["account_id"]))
                row = dict(row)
                row["student_id"] = student_id
    return dict(row) if row else None


def delete_auth_session(token_hash: str) -> None:
    with connection() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token_hash=?", (token_hash,))


# ═══════════════════════════════════════════════════════════════════
# Profil mahasiswa
# ═══════════════════════════════════════════════════════════════════
def upsert_student(profile: StudentProfile) -> StudentProfile:
    """Simpan profil beserta pengalaman & keterampilannya (mengganti yang lama)."""
    student_id = _scoped_student_id(profile.id) or f"stu-{uuid4().hex[:8]}"
    now = _now()

    with connection() as conn:
        sudah_ada = conn.execute(
            "SELECT id, created_at FROM students WHERE id = ?", (student_id,)
        ).fetchone()

        if sudah_ada:
            conn.execute(
                "UPDATE students SET name=?, email=?, university=?, major=?, degree=?, "
                "student_status=?, target_degree=?, semester=?, gpa=?, grade_average=?, "
                "destination_country=?, destination_countries=?, field_interest=?, "
                "english_score=?, updated_at=? WHERE id=?",
                (
                    profile.name,
                    profile.email,
                    profile.university,
                    profile.major,
                    profile.degree,
                    profile.student_status,
                    profile.target_degree or None,
                    profile.semester,
                    profile.gpa,
                    profile.grade_average,
                    profile.destination_country,
                    _dumps(profile.destination_countries),
                    _dumps(profile.field_interest),
                    profile.english_score,
                    now,
                    student_id,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO students (id, name, email, university, major, degree, "
                "student_status, target_degree, semester, gpa, grade_average, "
                "destination_country, destination_countries, field_interest, english_score, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    student_id,
                    profile.name,
                    profile.email,
                    profile.university,
                    profile.major,
                    profile.degree,
                    profile.student_status,
                    profile.target_degree or None,
                    profile.semester,
                    profile.gpa,
                    profile.grade_average,
                    profile.destination_country,
                    _dumps(profile.destination_countries),
                    _dumps(profile.field_interest),
                    profile.english_score,
                    now,
                    now,
                ),
            )

        conn.execute("DELETE FROM student_experiences WHERE student_id = ?", (student_id,))
        for item in profile.experiences:
            conn.execute(
                "INSERT INTO student_experiences (student_id, kind, title, role, year, level, "
                "description) VALUES (?,?,?,?,?,?,?)",
                (
                    student_id,
                    item.kind,
                    item.title,
                    item.role,
                    item.year,
                    item.level,
                    item.description,
                ),
            )

        conn.execute("DELETE FROM student_skills WHERE student_id = ?", (student_id,))
        for skill in profile.skills:
            conn.execute(
                "INSERT INTO student_skills (student_id, name, level) VALUES (?,?,?)",
                (student_id, skill.name, skill.level),
            )

    return get_student(student_id) or profile


def _build_student(conn, row) -> StudentProfile:
    experiences = [
        Experience(
            kind=item["kind"],
            title=item["title"],
            role=item["role"],
            year=item["year"],
            level=item["level"],
            description=item["description"],
        )
        for item in conn.execute(
            "SELECT kind, title, role, year, level, description FROM student_experiences "
            "WHERE student_id = ? ORDER BY id",
            (row["id"],),
        )
    ]
    skills = [
        Skill(name=item["name"], level=item["level"])
        for item in conn.execute(
            "SELECT name, level FROM student_skills WHERE student_id = ? ORDER BY name",
            (row["id"],),
        )
    ]
    return StudentProfile(
        id=row["id"],
        name=row["name"],
        email=row["email"],
        university=row["university"],
        major=row["major"],
        degree=row["degree"],
        student_status=row["student_status"] or "mahasiswa",
        target_degree=row["target_degree"] or "",
        semester=row["semester"],
        gpa=row["gpa"],
        grade_average=row["grade_average"],
        destination_country=row["destination_country"],
        destination_countries=_loads(row["destination_countries"], []),
        field_interest=_loads(row["field_interest"], []),
        english_score=row["english_score"],
        experiences=experiences,
        skills=skills,
        locked_at=row["locked_at"] if "locked_at" in row.keys() else None,
    )


def is_student_locked(student_id: str | None) -> bool:
    """True bila profil dengan id ini sudah dikunci."""
    student_id = _scoped_student_id(student_id)
    if not student_id:
        return False
    with connection() as conn:
        row = conn.execute(
            "SELECT locked_at FROM students WHERE id = ?", (student_id,)
        ).fetchone()
        return bool(row and row["locked_at"])


def lock_student(student_id: str) -> None:
    """Kunci profil: setelah ini profil tidak bisa diubah lewat aplikasi."""
    student_id = _scoped_student_id(student_id) or student_id
    with connection() as conn:
        conn.execute(
            "UPDATE students SET locked_at = COALESCE(locked_at, ?) WHERE id = ?",
            (_now(), student_id),
        )


def get_student(student_id: str | None = None) -> StudentProfile | None:
    """Ambil profil berdasarkan id, atau profil yang terakhir diperbarui."""
    student_id = _scoped_student_id(student_id)
    with connection() as conn:
        if student_id:
            row = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM students ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return _build_student(conn, row) if row else None


def list_students() -> list[StudentProfile]:
    active = current_student_id()
    with connection() as conn:
        if active:
            rows = conn.execute("SELECT * FROM students WHERE id=?", (active,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM students ORDER BY updated_at DESC, rowid DESC").fetchall()
        return [_build_student(conn, row) for row in rows]


def delete_student(student_id: str) -> bool:
    student_id = _scoped_student_id(student_id)
    with connection() as conn:
        hasil = conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        return hasil.rowcount > 0


# ═══════════════════════════════════════════════════════════════════
# Analisis profil
# ═══════════════════════════════════════════════════════════════════
def save_analysis(analysis: ProfileAnalysis) -> str:
    analysis.student_id = _scoped_student_id(analysis.student_id)
    analysis_id = f"an-{uuid4().hex[:8]}"
    with connection() as conn:
        conn.execute(
            "INSERT INTO profile_analyses (id, student_id, strengths, weaknesses, skill_gaps, "
            "development, readiness_score, summary, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                analysis_id,
                analysis.student_id or "",
                _dumps(analysis.strengths),
                _dumps(analysis.weaknesses),
                _dumps(analysis.skill_gaps),
                _dumps([item.model_dump() for item in analysis.development]),
                analysis.readiness_score,
                analysis.summary,
                _now(),
            ),
        )
    return analysis_id


def list_analyses(student_id: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
    student_id = _scoped_student_id(student_id)
    query = "SELECT * FROM profile_analyses"
    params: list[Any] = []
    if student_id:
        query += " WHERE student_id = ?"
        params.append(student_id)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    with connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return [
        {
            "id": row["id"],
            "student_id": row["student_id"],
            "strengths": _loads(row["strengths"], []),
            "weaknesses": _loads(row["weaknesses"], []),
            "skill_gaps": _loads(row["skill_gaps"], []),
            "development": _loads(row["development"], []),
            "readiness_score": row["readiness_score"],
            "summary": row["summary"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def latest_analysis(student_id: str | None = None) -> dict[str, Any] | None:
    hasil = list_analyses(student_id, limit=1)
    return hasil[0] if hasil else None


# ═══════════════════════════════════════════════════════════════════
# Katalog beasiswa
# ═══════════════════════════════════════════════════════════════════
def replace_scholarships(items: list[Scholarship]) -> int:
    with connection() as conn:
        conn.execute("DELETE FROM scholarships")
        conn.executemany(
            "INSERT INTO scholarships (id, name, provider, country, degree_levels, fields, "
            "min_gpa, funding, funding_amount, deadline, requirements, benefits, "
            "language_requirement, source_url, apply_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    item.id,
                    item.name,
                    item.provider,
                    item.country,
                    _dumps(item.degree_levels),
                    _dumps(item.fields),
                    item.min_gpa,
                    item.funding,
                    item.funding_amount,
                    item.deadline,
                    _dumps(item.requirements),
                    _dumps(item.benefits),
                    item.language_requirement,
                    item.source_url,
                    item.apply_url,
                )
                for item in items
            ],
        )
    return len(items)


def _build_scholarship(row) -> Scholarship:
    return Scholarship(
        id=row["id"],
        name=row["name"],
        provider=row["provider"],
        country=row["country"],
        degree_levels=_loads(row["degree_levels"], []),
        fields=_loads(row["fields"], []),
        min_gpa=row["min_gpa"],
        funding=row["funding"],
        funding_amount=row["funding_amount"],
        deadline=row["deadline"],
        requirements=_loads(row["requirements"], []),
        benefits=_loads(row["benefits"], []),
        language_requirement=row["language_requirement"],
        source_url=row["source_url"],
        apply_url=row["apply_url"],
    )


def list_scholarships(
    *,
    degree: str | None = None,
    country: str | None = None,
    limit: int | None = None,
) -> list[Scholarship]:
    """Ambil katalog. Penyaringan detail dilakukan di agent (butuh logika skor)."""
    query = "SELECT * FROM scholarships ORDER BY name"
    with connection() as conn:
        rows = conn.execute(query).fetchall()

    hasil = [_build_scholarship(row) for row in rows]
    if degree:
        hasil = [item for item in hasil if degree in item.degree_levels]
    if country:
        hasil = [item for item in hasil if country.lower() in item.country.lower()]
    return hasil[:limit] if limit else hasil


def get_scholarship(scholarship_id: str) -> Scholarship | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM scholarships WHERE id = ?", (scholarship_id,)).fetchone()
    return _build_scholarship(row) if row else None


def count_scholarships() -> int:
    with connection() as conn:
        return conn.execute("SELECT COUNT(*) AS c FROM scholarships").fetchone()["c"]


# ═══════════════════════════════════════════════════════════════════
# Katalog kampus & program studi
# ═══════════════════════════════════════════════════════════════════
def replace_universities(items: list[University]) -> int:
    with connection() as conn:
        conn.execute("DELETE FROM career_prospects")
        conn.execute("DELETE FROM program_courses")
        conn.execute("DELETE FROM study_programs")
        conn.execute("DELETE FROM universities")

        for kampus in items:
            conn.execute(
                "INSERT INTO universities (id, name, country, city, ranking, profile, "
                "admission_requirements, website) VALUES (?,?,?,?,?,?,?,?)",
                (
                    kampus.id,
                    kampus.name,
                    kampus.country,
                    kampus.city,
                    kampus.ranking,
                    kampus.profile,
                    _dumps(kampus.admission_requirements),
                    kampus.website,
                ),
            )
            for prodi in kampus.programs:
                conn.execute(
                    "INSERT INTO study_programs (id, university_id, name, degree, faculty, "
                    "accreditation, description, competencies) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        prodi.id,
                        kampus.id,
                        prodi.name,
                        prodi.degree,
                        prodi.faculty,
                        prodi.accreditation,
                        prodi.description,
                        _dumps(prodi.competencies),
                    ),
                )
                for mata_kuliah in prodi.courses:
                    conn.execute(
                        "INSERT INTO program_courses (program_id, semester, name, credits, "
                        "competencies) VALUES (?,?,?,?,?)",
                        (
                            prodi.id,
                            mata_kuliah.semester,
                            mata_kuliah.name,
                            mata_kuliah.credits,
                            _dumps(mata_kuliah.competencies),
                        ),
                    )
                for karier in prodi.careers:
                    conn.execute(
                        "INSERT INTO career_prospects (program_id, position, industry, "
                        "salary_range) VALUES (?,?,?,?)",
                        (prodi.id, karier.position, karier.industry, karier.salary_range),
                    )
    return len(items)


def upsert_university(kampus: University) -> None:
    """Sisipkan/perbarui SATU kampus beserta prodinya.

    Berbeda dari replace_universities() yang menimpa seluruh katalog -- fungsi
    itu tidak boleh dipakai untuk menambah satu kampus karena akan menghapus
    prodi kampus lain.
    """
    with connection() as conn:
        lama = conn.execute(
            "SELECT id FROM study_programs WHERE university_id = ?", (kampus.id,)
        ).fetchall()
        for baris in lama:
            conn.execute("DELETE FROM program_courses WHERE program_id = ?", (baris["id"],))
            conn.execute("DELETE FROM career_prospects WHERE program_id = ?", (baris["id"],))
        conn.execute("DELETE FROM study_programs WHERE university_id = ?", (kampus.id,))
        conn.execute("DELETE FROM universities WHERE id = ?", (kampus.id,))

        conn.execute(
            "INSERT INTO universities (id, name, country, city, ranking, profile, "
            "admission_requirements, website) VALUES (?,?,?,?,?,?,?,?)",
            (
                kampus.id,
                kampus.name,
                kampus.country,
                kampus.city,
                kampus.ranking,
                kampus.profile,
                _dumps(kampus.admission_requirements),
                kampus.website,
            ),
        )
        for prodi in kampus.programs:
            conn.execute(
                "INSERT INTO study_programs (id, university_id, name, degree, faculty, "
                "accreditation, description, competencies) VALUES (?,?,?,?,?,?,?,?)",
                (
                    prodi.id,
                    kampus.id,
                    prodi.name,
                    prodi.degree,
                    prodi.faculty,
                    prodi.accreditation,
                    prodi.description,
                    _dumps(prodi.competencies),
                ),
            )
            for mata_kuliah in prodi.courses:
                conn.execute(
                    "INSERT INTO program_courses (program_id, semester, name, credits, "
                    "competencies) VALUES (?,?,?,?,?)",
                    (
                        prodi.id,
                        mata_kuliah.semester,
                        mata_kuliah.name,
                        mata_kuliah.credits,
                        _dumps(mata_kuliah.competencies),
                    ),
                )
            for karier in prodi.careers:
                conn.execute(
                    "INSERT INTO career_prospects (program_id, position, industry, "
                    "salary_range) VALUES (?,?,?,?)",
                    (prodi.id, karier.position, karier.industry, karier.salary_range),
                )


def list_universities(country: str | None = None) -> list[University]:
    """Daftar kampus TANPA detail kurikulum (ringan untuk daftar/tab)."""
    with connection() as conn:
        rows = conn.execute("SELECT * FROM universities ORDER BY ranking NULLS LAST, name").fetchall()
        hasil = [
            University(
                id=row["id"],
                name=row["name"],
                country=row["country"],
                city=row["city"],
                ranking=row["ranking"],
                profile=row["profile"],
                admission_requirements=_loads(row["admission_requirements"], []),
                website=row["website"],
                programs=[],
            )
            for row in rows
        ]
    if country:
        hasil = [item for item in hasil if country.lower() in item.country.lower()]
    return hasil


def get_university(university_id: str) -> University | None:
    """Detail kampus lengkap dengan prodi, kurikulum, dan prospek karier."""
    with connection() as conn:
        row = conn.execute("SELECT * FROM universities WHERE id = ?", (university_id,)).fetchone()
        if not row:
            return None
        programs = [
            _build_program(conn, prodi_row)
            for prodi_row in conn.execute(
                "SELECT * FROM study_programs WHERE university_id = ? ORDER BY name",
                (university_id,),
            )
        ]
    return University(
        id=row["id"],
        name=row["name"],
        country=row["country"],
        city=row["city"],
        ranking=row["ranking"],
        profile=row["profile"],
        admission_requirements=_loads(row["admission_requirements"], []),
        website=row["website"],
        programs=programs,
    )


def _build_program(conn, row) -> StudyProgram:
    courses = [
        Course(
            semester=item["semester"],
            name=item["name"],
            credits=item["credits"],
            competencies=_loads(item["competencies"], []),
        )
        for item in conn.execute(
            "SELECT semester, name, credits, competencies FROM program_courses "
            "WHERE program_id = ? ORDER BY semester, id",
            (row["id"],),
        )
    ]
    careers = [
        CareerProspect(
            position=item["position"],
            industry=item["industry"],
            salary_range=item["salary_range"],
        )
        for item in conn.execute(
            "SELECT position, industry, salary_range FROM career_prospects WHERE program_id = ?",
            (row["id"],),
        )
    ]
    return StudyProgram(
        id=row["id"],
        university_id=row["university_id"],
        name=row["name"],
        degree=row["degree"],
        faculty=row["faculty"],
        accreditation=row["accreditation"],
        description=row["description"],
        courses=courses,
        careers=careers,
        competencies=_loads(row["competencies"], []),
    )


def list_programs(university_id: str | None = None) -> list[StudyProgram]:
    query = "SELECT * FROM study_programs"
    params: list[Any] = []
    if university_id:
        query += " WHERE university_id = ?"
        params.append(university_id)
    query += " ORDER BY name"

    with connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [_build_program(conn, row) for row in rows]


def get_program(program_id: str) -> StudyProgram | None:
    with connection() as conn:
        row = conn.execute("SELECT * FROM study_programs WHERE id = ?", (program_id,)).fetchone()
        return _build_program(conn, row) if row else None


def count_universities() -> int:
    with connection() as conn:
        return conn.execute("SELECT COUNT(*) AS c FROM universities").fetchone()["c"]


def count_programs() -> int:
    with connection() as conn:
        return conn.execute("SELECT COUNT(*) AS c FROM study_programs").fetchone()["c"]


# ═══════════════════════════════════════════════════════════════════
# Riwayat rekomendasi
# ═══════════════════════════════════════════════════════════════════
def save_recommendation_run(
    student_id: str | None,
    matches: list[MatchResult],
    *,
    min_score: float = 0.0,
    profile: Any | None = None,
) -> str:
    """Simpan hasil rekomendasi beserta snapshot profil saat itu.

    `profile` boleh StudentProfile; disimpan sebagai JSON agar datanya tetap
    bermakna walau profil mahasiswa diubah kemudian.
    """
    run_id = f"run-{uuid4().hex[:8]}"
    student_id = _scoped_student_id(student_id)
    snapshot = None
    if profile is not None:
        snapshot = _dumps(
            profile.model_dump() if hasattr(profile, "model_dump") else profile
        )

    with connection() as conn:
        conn.execute(
            "INSERT INTO recommendation_runs (id, student_id, min_score, "
            "profile_snapshot, created_at) VALUES (?,?,?,?,?)",
            (run_id, student_id, min_score, snapshot, _now()),
        )
        conn.executemany(
            "INSERT INTO recommendation_items (run_id, scholarship_id, score, breakdown, "
            "reasons, gaps, rank) VALUES (?,?,?,?,?,?,?)",
            [
                (
                    run_id,
                    match.scholarship.id,
                    match.score,
                    _dumps(match.breakdown),
                    _dumps(match.reasons),
                    _dumps(match.gaps),
                    index,
                )
                for index, match in enumerate(matches, start=1)
            ],
        )
    return run_id


def list_recommendation_runs(student_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    student_id = _scoped_student_id(student_id)
    query = "SELECT * FROM recommendation_runs"
    params: list[Any] = []
    if student_id:
        query += " WHERE student_id = ?"
        params.append(student_id)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    with connection() as conn:
        rows = conn.execute(query, params).fetchall()
        hasil = []
        for row in rows:
            items = conn.execute(
                "SELECT ri.*, s.name FROM recommendation_items ri "
                "LEFT JOIN scholarships s ON s.id = ri.scholarship_id "
                "WHERE ri.run_id = ? ORDER BY ri.rank",
                (row["id"],),
            ).fetchall()
            hasil.append(
                {
                    "id": row["id"],
                    "student_id": row["student_id"],
                    "created_at": row["created_at"],
                    "min_score": row["min_score"],
                    "profile_snapshot": _loads(row["profile_snapshot"], {}),
                    "items": [
                        {
                            "scholarship_id": item["scholarship_id"],
                            "name": item["name"],
                            "score": item["score"],
                            "breakdown": _loads(item["breakdown"], {}),
                            "reasons": _loads(item["reasons"], []),
                            "gaps": _loads(item["gaps"], []),
                            "rank": item["rank"],
                        }
                        for item in items
                    ],
                }
            )
    return hasil


# ═══════════════════════════════════════════════════════════════════
# Sinkronisasi katalog beasiswa
# ═══════════════════════════════════════════════════════════════════
def set_meta(key: str, value: str) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_meta(key: str) -> str | None:
    with connection() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def replace_sources(items: list[dict[str, Any]]) -> int:
    with connection() as conn:
        for item in items:
            conn.execute(
                "INSERT INTO scholarship_sources (id, name, url, country, kind, active) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, url=excluded.url, country=excluded.country, "
                "kind=excluded.kind, active=excluded.active",
                (
                    item["id"],
                    item["name"],
                    item["url"],
                    item.get("country"),
                    item.get("kind", "listing"),
                    int(bool(item.get("active", True))),
                ),
            )
    return len(items)


def list_sources(active_only: bool = True) -> list[dict[str, Any]]:
    query = "SELECT * FROM scholarship_sources"
    if active_only:
        query += " WHERE active = 1"
    query += " ORDER BY name"
    with connection() as conn:
        return [dict(row) for row in conn.execute(query).fetchall()]


def mark_source_checked(source_id: str) -> None:
    with connection() as conn:
        conn.execute(
            "UPDATE scholarship_sources SET last_checked = ? WHERE id = ?",
            (_now(), source_id),
        )


def scholarship_exists(name: str, provider: str) -> bool:
    """Dedupe: nama + penyedia sudah ada di katalog resmi?"""
    with connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM scholarships WHERE lower(name) = lower(?) AND "
            "lower(provider) = lower(?) LIMIT 1",
            (name.strip(), provider.strip()),
        ).fetchone()
    return row is not None


def candidate_exists(name: str, provider: str) -> bool:
    with connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM scholarship_candidates WHERE lower(name) = lower(?) AND "
            "lower(provider) = lower(?) LIMIT 1",
            (name.strip(), provider.strip()),
        ).fetchone()
    return row is not None


def insert_candidate(data: dict[str, Any]) -> str | None:
    """Simpan kandidat beasiswa (status pending). None bila duplikat."""
    if candidate_exists(data["name"], data["provider"]):
        return None
    if scholarship_exists(data["name"], data["provider"]):
        return None

    candidate_id = data.get("id") or f"cand-{uuid4().hex[:8]}"
    with connection() as conn:
        conn.execute(
            "INSERT INTO scholarship_candidates (id, name, provider, country, degree_levels, "
            "fields, min_gpa, funding, funding_amount, deadline, requirements, benefits, "
            "language_requirement, source_url, found_at, status, confidence, notes, raw) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                candidate_id,
                data["name"],
                data["provider"],
                data.get("country"),
                _dumps(data.get("degree_levels") or []),
                _dumps(data.get("fields") or []),
                float(data.get("min_gpa") or 0),
                data.get("funding") or "",
                data.get("funding_amount"),
                data.get("deadline"),
                _dumps(data.get("requirements") or []),
                _dumps(data.get("benefits") or []),
                data.get("language_requirement"),
                data.get("source_url"),
                _now(),
                "pending",
                float(data.get("confidence") or 0),
                data.get("notes"),
                _dumps(data.get("raw") or {}),
            ),
        )
    return candidate_id


def list_candidates(status: str | None = "pending", limit: int = 50) -> list[dict[str, Any]]:
    query = "SELECT * FROM scholarship_candidates"
    params: list[Any] = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY found_at DESC LIMIT ?"
    params.append(limit)

    with connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [
        {
            **dict(row),
            "degree_levels": _loads(row["degree_levels"], []),
            "fields": _loads(row["fields"], []),
            "requirements": _loads(row["requirements"], []),
            "benefits": _loads(row["benefits"], []),
            "raw": _loads(row["raw"], {}),
        }
        for row in rows
    ]


def get_candidate(candidate_id: str) -> dict[str, Any] | None:
    hasil = [item for item in list_candidates(status=None, limit=500) if item["id"] == candidate_id]
    return hasil[0] if hasil else None


def count_candidates(status: str | None = "pending") -> int:
    query = "SELECT COUNT(*) AS c FROM scholarship_candidates"
    params: list[Any] = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    with connection() as conn:
        return conn.execute(query, params).fetchone()["c"]


def approve_candidate(candidate_id: str) -> Scholarship | None:
    """Pindahkan kandidat ke katalog resmi."""
    kandidat = get_candidate(candidate_id)
    if kandidat is None or kandidat["status"] != "pending":
        return None

    scholarship = Scholarship(
        id=kandidat["id"] if kandidat["id"].startswith("cand-") else kandidat["id"],
        name=kandidat["name"],
        provider=kandidat["provider"],
        country=kandidat["country"] or "Lainnya",
        degree_levels=kandidat["degree_levels"] or ["S1"],
        fields=kandidat["fields"] or ["semua"],
        min_gpa=kandidat["min_gpa"],
        funding=kandidat["funding"],
        funding_amount=kandidat["funding_amount"],
        deadline=kandidat["deadline"],
        requirements=kandidat["requirements"],
        benefits=kandidat["benefits"],
        language_requirement=kandidat["language_requirement"],
        source_url=kandidat["source_url"],
        apply_url=kandidat.get("apply_url"),
    )
    with connection() as conn:
        conn.execute(
            "INSERT INTO scholarships (id, name, provider, country, degree_levels, fields, "
            "min_gpa, funding, funding_amount, deadline, requirements, benefits, "
            "language_requirement, source_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, provider=excluded.provider, "
            "country=excluded.country, degree_levels=excluded.degree_levels, "
            "fields=excluded.fields, min_gpa=excluded.min_gpa, funding=excluded.funding, "
            "funding_amount=excluded.funding_amount, deadline=excluded.deadline, "
            "requirements=excluded.requirements, benefits=excluded.benefits, "
            "language_requirement=excluded.language_requirement, source_url=excluded.source_url",
            (
                scholarship.id,
                scholarship.name,
                scholarship.provider,
                scholarship.country,
                _dumps(scholarship.degree_levels),
                _dumps(scholarship.fields),
                scholarship.min_gpa,
                scholarship.funding,
                scholarship.funding_amount,
                scholarship.deadline,
                _dumps(scholarship.requirements),
                _dumps(scholarship.benefits),
                scholarship.language_requirement,
                scholarship.source_url,
            ),
        )
        conn.execute(
            "UPDATE scholarship_candidates SET status = 'approved' WHERE id = ?",
            (candidate_id,),
        )
    return scholarship


def reject_candidate(candidate_id: str) -> bool:
    with connection() as conn:
        hasil = conn.execute(
            "UPDATE scholarship_candidates SET status = 'rejected' "
            "WHERE id = ? AND status = 'pending'",
            (candidate_id,),
        )
        return hasil.rowcount > 0


def create_sync_run(trigger: str) -> str:
    run_id = f"sync-{uuid4().hex[:8]}"
    with connection() as conn:
        conn.execute(
            "INSERT INTO sync_runs (id, started_at, trigger, status) VALUES (?,?,?,?)",
            (run_id, _now(), trigger, "running"),
        )
    return run_id


def finish_sync_run(run_id: str, **fields: Any) -> None:
    diizinkan = {
        "status",
        "sources_checked",
        "pages_fetched",
        "candidates_found",
        "candidates_new",
        "error",
    }
    kolom = {kunci: nilai for kunci, nilai in fields.items() if kunci in diizinkan}
    kolom["finished_at"] = _now()
    set_clause = ", ".join(f"{kunci} = ?" for kunci in kolom)
    with connection() as conn:
        conn.execute(
            f"UPDATE sync_runs SET {set_clause} WHERE id = ?",
            (*kolom.values(), run_id),
        )


def list_sync_runs(limit: int = 10) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM sync_runs ORDER BY started_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


# ═══════════════════════════════════════════════════════════════════
# Sumber belajar (kursus/pelatihan/sertifikasi) hasil pencarian web
# ═══════════════════════════════════════════════════════════════════
def insert_resources(items: list[dict[str, Any]]) -> int:
    """Simpan sumber belajar; URL yang sudah ada dilewati."""
    if not items:
        return 0
    now = _now()
    with connection() as conn:
        sebelum = conn.execute("SELECT COUNT(*) AS c FROM development_resources").fetchone()["c"]
        conn.executemany(
            "INSERT OR IGNORE INTO development_resources (url, title, snippet, kind, "
            "jurusan, minat, asal, found_at) VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    item["url"],
                    item.get("title") or item["url"],
                    item.get("snippet"),
                    item.get("kind"),
                    item.get("jurusan"),
                    item.get("minat"),
                    item.get("asal") or "jurusan",
                    now,
                )
                for item in items
            ],
        )
        sesudah = conn.execute("SELECT COUNT(*) AS c FROM development_resources").fetchone()["c"]
    return sesudah - sebelum


def list_resources(
    limit: int = 20,
    jurusan: str | None = None,
    *,
    minat: str | None = None,
    asal: str | None = None,
) -> list[dict[str, Any]]:
    """Sumber belajar tersimpan, opsional disaring menurut jurusan.

    Cache ini global (satu URL hanya disimpan sekali), jadi tanpa saringan
    jurusan hasil pencarian jurusan lama akan ikut tampil di jurusan baru.
    """
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM development_resources ORDER BY found_at DESC, rowid DESC"
        ).fetchall()

    items = [dict(row) for row in rows]

    if asal:
        items = [item for item in items if (item.get("asal") or "jurusan") == asal]

    if minat:
        kata_minat = set(kata_pencarian(minat))
        cocok_minat = [
            item
            for item in items
            if kata_minat & set(kata_pencarian(item.get("minat") or ""))
        ]
        if not cocok_minat:
            target = normalize(minat)
            cocok_minat = [
                item
                for item in items
                if SequenceMatcher(
                    None, target, normalize(item.get("minat") or "")
                ).ratio() >= 0.8
            ]
        items = cocok_minat

    if jurusan:
        kata = set(kata_pencarian(jurusan))
        cocok = [
            item
            for item in items
            if kata & set(kata_pencarian(item.get("jurusan") or ""))
        ]
        # Toleransi salah ketik: "akutansi" tetap tampil untuk "Akuntansi"
        # (digabung, bukan hanya bila tidak ada yang persis).
        target = normalize(jurusan)
        for item in items:
            if item in cocok:
                continue
            if SequenceMatcher(
                None, target, normalize(item.get("jurusan") or "")
            ).ratio() >= 0.8:
                cocok.append(item)
        items = cocok
    return items[: max(1, int(limit))]


def count_resources(jurusan: str | None = None, minat: str | None = None) -> int:
    if jurusan or minat:
        return len(list_resources(limit=100000, jurusan=jurusan, minat=minat))
    with connection() as conn:
        return conn.execute("SELECT COUNT(*) AS c FROM development_resources").fetchone()["c"]


# ═══════════════════════════════════════════════════════════════════
# Kandidat kampus hasil pencarian web (staging, perlu persetujuan)
# ═══════════════════════════════════════════════════════════════════
def insert_campus_candidate(data: dict[str, Any]) -> bool:
    """Simpan kandidat kampus. Lewati bila nama+kota sudah pernah ada."""
    nama = (data.get("name") or "").strip()
    if len(nama) < 3:
        return False

    with connection() as conn:
        sudah = conn.execute(
            "SELECT id FROM campus_candidates WHERE lower(name) = lower(?) "
            "AND COALESCE(lower(city), '') = COALESCE(lower(?), '')",
            (nama, data.get("city") or ""),
        ).fetchone()
        if sudah:
            return False

        conn.execute(
            "INSERT INTO campus_candidates (id, name, country, city, website, source_url, "
            "admission_requirements, programs, status, confidence, notes, found_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                f"camp-{uuid4().hex[:8]}",
                nama,
                data.get("country"),
                data.get("city"),
                data.get("website"),
                data.get("source_url"),
                _dumps(data.get("admission_requirements") or []),
                _dumps(data.get("programs") or []),
                "pending",
                float(data.get("confidence") or 0),
                data.get("notes"),
                _now(),
            ),
        )
    return True


def list_campus_candidates(status: str | None = "pending", limit: int = 50) -> list[dict[str, Any]]:
    with connection() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM campus_candidates WHERE status = ? ORDER BY found_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM campus_candidates ORDER BY found_at DESC LIMIT ?", (limit,)
            ).fetchall()
    hasil = []
    for row in rows:
        item = dict(row)
        item["programs"] = _loads(item.get("programs"), [])
        item["admission_requirements"] = _loads(item.get("admission_requirements"), [])
        hasil.append(item)
    return hasil


def get_campus_candidate(candidate_id: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM campus_candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["programs"] = _loads(item.get("programs"), [])
    item["admission_requirements"] = _loads(item.get("admission_requirements"), [])
    return item


def approve_campus_candidate(candidate_id: str) -> University | None:
    """Masukkan kandidat kampus ke katalog (universitas + prodi + MK + karier)."""
    kandidat = get_campus_candidate(candidate_id)
    if kandidat is None or kandidat.get("status") != "pending":
        return None

    university_id = slugify(kandidat["name"])
    prodi: list[StudyProgram] = []
    for item in kandidat["programs"]:
        nama_prodi = (item.get("name") or "").strip()
        if len(nama_prodi) < 3:
            continue
        prodi.append(
            StudyProgram(
                id=slugify(f"{university_id}-{nama_prodi}-{item.get('degree') or 'S1'}"),
                university_id=university_id,
                name=nama_prodi,
                degree=item.get("degree") or "S1",
                faculty=item.get("faculty") or None,
                accreditation=item.get("accreditation") or None,
                description=item.get("description") or "",
                competencies=list(item.get("competencies") or []),
                courses=[
                    Course(
                        semester=int(mata.get("semester") or 1),
                        name=mata["name"],
                        credits=int(mata.get("credits") or 3),
                    )
                    for mata in (item.get("courses") or [])
                    if mata.get("name")
                ],
                careers=[
                    CareerProspect(
                        position=karir["position"],
                        industry=karir.get("industry") or None,
                        salary_range=karir.get("salary_range") or None,
                    )
                    for karir in (item.get("careers") or [])
                    if karir.get("position")
                ],
            )
        )

    if not prodi:
        return None

    universitas = University(
        id=university_id,
        name=kandidat["name"],
        country=kandidat.get("country") or "Indonesia",
        city=kandidat.get("city") or None,
        ranking=None,
        profile="Ditambahkan dari pencarian web (disetujui pengguna).",
        admission_requirements=list(kandidat.get("admission_requirements") or []),
        website=kandidat.get("website") or kandidat.get("source_url"),
        programs=prodi,
    )

    # Tambahkan HANYA kampus ini; kampus & prodi lain tidak boleh tersentuh.
    upsert_university(universitas)

    with connection() as conn:
        conn.execute(
            "UPDATE campus_candidates SET status = 'approved' WHERE id = ?",
            (candidate_id,),
        )
    return universitas


def reject_campus_candidate(candidate_id: str) -> bool:
    with connection() as conn:
        hasil = conn.execute(
            "UPDATE campus_candidates SET status = 'rejected' WHERE id = ? AND status = 'pending'",
            (candidate_id,),
        )
        return hasil.rowcount > 0


# ═══════════════════════════════════════════════════════════════════
# Sesi latihan ujian beasiswa (Exam Preparation Agent)
# ═══════════════════════════════════════════════════════════════════
def save_exam_session(session: Any) -> str:
    """Simpan sesi latihan (soal lengkap dengan kunci, belum dinilai)."""
    from shared.schemas import ExamSession  # noqa: F401  (dokumentasi tipe)

    sid = session.id or f"exam-{uuid4().hex[:8]}"
    student_id = _scoped_student_id(getattr(session, "student_id", None))
    with connection() as conn:
        conn.execute(
            "INSERT INTO exam_sessions (id, student_id, kategori, tingkat, batas_detik, "
            "soal, rincian, skor, benar, total, mulai_at, selesai_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                sid,
                student_id,
                session.kategori,
                session.tingkat,
                session.batas_detik,
                _dumps([soal.model_dump() for soal in session.soal]),
                _dumps(session.rincian),
                session.skor,
                session.benar,
                session.total,
                _now(),
                session.selesai_at,
            ),
        )
    return sid


def get_exam_session(session_id: str) -> Any | None:
    from shared.schemas import ExamQuestion, ExamSession

    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT * FROM exam_sessions WHERE id=? AND student_id=?", (session_id, student_id)).fetchone()
        else:
            row = conn.execute("SELECT * FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        return None

    soal = [
        ExamQuestion(**item)
        for item in _loads(row["soal"], [])
        if isinstance(item, dict)
    ]
    return ExamSession(
        id=row["id"],
        student_id=row["student_id"],
        kategori=row["kategori"],
        tingkat=row["tingkat"],
        batas_detik=row["batas_detik"],
        soal=soal,
        rincian=_loads(row["rincian"], []),
        skor=row["skor"],
        benar=row["benar"],
        total=row["total"],
        mulai_at=row["mulai_at"],
        selesai_at=row["selesai_at"],
    )


def finish_exam_session(
    session_id: str,
    *,
    skor: float,
    benar: int,
    total: int,
    rincian: list[dict[str, Any]],
) -> bool:
    student_id = current_student_id()
    with connection() as conn:
        if student_id:
            hasil = conn.execute("UPDATE exam_sessions SET skor=?,benar=?,total=?,rincian=?,selesai_at=? WHERE id=? AND student_id=? AND selesai_at IS NULL", (skor, benar, total, _dumps(rincian), _now(), session_id, student_id))
        else:
            hasil = conn.execute("UPDATE exam_sessions SET skor=?,benar=?,total=?,rincian=?,selesai_at=? WHERE id=? AND selesai_at IS NULL", (skor, benar, total, _dumps(rincian), _now(), session_id))
        return hasil.rowcount > 0


def list_exam_sessions(limit: int = 10) -> list[dict[str, Any]]:
    student_id = current_student_id()
    with connection() as conn:
        if student_id:
            rows = conn.execute("SELECT id,kategori,tingkat,skor,benar,total,mulai_at,selesai_at FROM exam_sessions WHERE student_id=? ORDER BY mulai_at DESC,rowid DESC LIMIT ?", (student_id, limit)).fetchall()
        else:
            rows = conn.execute("SELECT id,kategori,tingkat,skor,benar,total,mulai_at,selesai_at FROM exam_sessions ORDER BY mulai_at DESC,rowid DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def delete_exam_session(session_id: str) -> bool:
    """Hapus satu sesi latihan dari riwayat."""
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("DELETE FROM exam_sessions WHERE id=? AND student_id=?", (session_id, student_id))
        else:
            hasil = conn.execute("DELETE FROM exam_sessions WHERE id = ?", (session_id,))
        return hasil.rowcount > 0


def delete_all_exam_sessions() -> int:
    """Kosongkan seluruh riwayat latihan; kembalikan jumlah sesi yang dihapus."""
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("DELETE FROM exam_sessions WHERE student_id=?", (student_id,))
        else:
            hasil = conn.execute("DELETE FROM exam_sessions")
        return hasil.rowcount


# ═══════════════════════════════════════════════════════════════════
# Kegiatan mahasiswa (Productivity Agent)
# ═══════════════════════════════════════════════════════════════════
def save_activity(activity: Any) -> str:
    """Simpan kegiatan baru; kembalikan id-nya."""
    aid = activity.id or f"act-{uuid4().hex[:8]}"
    student_id = _scoped_student_id(getattr(activity, "student_id", None))
    with connection() as conn:
        conn.execute(
            "INSERT INTO activities (id, student_id, nama, jenis, mulai, selesai, tenggat, "
            "kepentingan, catatan, selesai_dikerjakan, dibuat_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                aid,
                student_id,
                activity.nama,
                activity.jenis,
                activity.mulai,
                activity.selesai,
                activity.tenggat,
                activity.kepentingan,
                activity.catatan,
                1 if activity.selesai_dikerjakan else 0,
                _now(),
            ),
        )
    return aid


def _build_activity(row: Any) -> Any:
    from shared.schemas import Activity

    return Activity(
        id=row["id"],
        student_id=row["student_id"],
        nama=row["nama"],
        jenis=row["jenis"],
        mulai=row["mulai"],
        selesai=row["selesai"],
        tenggat=row["tenggat"],
        kepentingan=row["kepentingan"],
        catatan=row["catatan"],
        selesai_dikerjakan=bool(row["selesai_dikerjakan"]),
        dibuat_at=row["dibuat_at"],
    )


def list_activities(
    student_id: str | None = None,
    *,
    hanya_belum: bool = False,
    limit: int = 50,
) -> list[Any]:
    student_id = _scoped_student_id(student_id)
    query = "SELECT * FROM activities"
    syarat: list[str] = []
    nilai: list[Any] = []

    if student_id:
        syarat.append("student_id = ?")
        nilai.append(student_id)
    if hanya_belum:
        syarat.append("selesai_dikerjakan = 0")
    if syarat:
        query += " WHERE " + " AND ".join(syarat)

    query += " ORDER BY COALESCE(mulai, tenggat) ASC, dibuat_at DESC LIMIT ?"
    nilai.append(limit)

    with connection() as conn:
        rows = conn.execute(query, tuple(nilai)).fetchall()
    return [_build_activity(row) for row in rows]


def get_activity(activity_id: str) -> Any | None:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT * FROM activities WHERE id=? AND student_id=?", (activity_id, student_id)).fetchone()
        else:
            row = conn.execute("SELECT * FROM activities WHERE id = ?", (activity_id,)).fetchone()
    return _build_activity(row) if row else None


def finish_activity(activity_id: str) -> bool:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("UPDATE activities SET selesai_dikerjakan=1 WHERE id=? AND student_id=? AND selesai_dikerjakan=0", (activity_id, student_id))
        else:
            hasil = conn.execute("UPDATE activities SET selesai_dikerjakan=1 WHERE id=? AND selesai_dikerjakan=0", (activity_id,))
        return hasil.rowcount > 0


def delete_activity(activity_id: str) -> bool:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("DELETE FROM activities WHERE id=? AND student_id=?", (activity_id, student_id))
        else:
            hasil = conn.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
        return hasil.rowcount > 0


# ═══════════════════════════════════════════════════════════════════
# Catatan notifikasi email (mencegah pengiriman ganda)
# ═══════════════════════════════════════════════════════════════════
def notifikasi_catat(
    *,
    jenis: str,
    ref_id: str,
    ambang: int,
    penerima: str | None,
    status: str,
    keterangan: str | None = None,
) -> bool:
    """Catat satu notifikasi. False bila kombinasi itu sudah pernah dicatat."""
    student_id = current_student_id()
    with connection() as conn:
        hasil = conn.execute(
            "INSERT OR IGNORE INTO notification_log (id, student_id, jenis, ref_id, ambang_hari, "
            "penerima, status, keterangan, dibuat_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                f"ntf-{uuid4().hex[:8]}",
                student_id,
                jenis,
                ref_id,
                int(ambang),
                penerima,
                status,
                keterangan,
                _now(),
            ),
        )
        return hasil.rowcount > 0


def notifikasi_sudah(jenis: str, ref_id: str, ambang: int) -> bool:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT 1 FROM notification_log WHERE student_id=? AND jenis=? AND ref_id=? AND ambang_hari=? LIMIT 1", (student_id, jenis, ref_id, int(ambang))).fetchone()
        else:
            row = conn.execute("SELECT 1 FROM notification_log WHERE jenis=? AND ref_id=? AND ambang_hari=? LIMIT 1", (jenis, ref_id, int(ambang))).fetchone()
    return row is not None


def notifikasi_terakhir(limit: int = 10) -> list[dict[str, Any]]:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            rows = conn.execute("SELECT * FROM notification_log WHERE student_id=? ORDER BY dibuat_at DESC LIMIT ?", (student_id, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM notification_log ORDER BY dibuat_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]

# ═══════════════════════════════════════════════════════════════════
# Perencanaan keuangan mahasiswa (Finance Agent)
# ═══════════════════════════════════════════════════════════════════
def upsert_financial_budget(
    *,
    anggaran_bulanan: float,
    mata_uang: str = "IDR",
    student_id: str | None = None,
    persen_pokok: float = 50.0,
    persen_akademik: float = 20.0,
    persen_tabungan: float = 20.0,
    persen_pribadi: float = 10.0,
) -> dict[str, Any]:
    """Simpan atau perbarui anggaran bulanan mahasiswa."""
    now = _now()
    student_id = _scoped_student_id(student_id)
    nominal = max(0.0, float(anggaran_bulanan))
    currency = (mata_uang or "IDR").upper().strip()

    with connection() as conn:
        if student_id:
            existing = conn.execute(
                "SELECT id FROM financial_budgets WHERE student_id = ? LIMIT 1",
                (student_id,),
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT id FROM financial_budgets ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()

        if existing:
            budget_id = existing["id"]
            conn.execute(
                "UPDATE financial_budgets SET student_id=?, anggaran_bulanan=?, mata_uang=?, "
                "persen_pokok=?, persen_akademik=?, persen_tabungan=?, persen_pribadi=?, "
                "updated_at=? WHERE id=?",
                (
                    student_id,
                    nominal,
                    currency,
                    float(persen_pokok),
                    float(persen_akademik),
                    float(persen_tabungan),
                    float(persen_pribadi),
                    now,
                    budget_id,
                ),
            )
        else:
            budget_id = f"bdg-{uuid4().hex[:8]}"
            conn.execute(
                "INSERT INTO financial_budgets (id, student_id, anggaran_bulanan, mata_uang, "
                "persen_pokok, persen_akademik, persen_tabungan, persen_pribadi, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    budget_id,
                    student_id,
                    nominal,
                    currency,
                    float(persen_pokok),
                    float(persen_akademik),
                    float(persen_tabungan),
                    float(persen_pribadi),
                    now,
                ),
            )

    return get_financial_budget(student_id)


def get_financial_budget(student_id: str | None = None) -> dict[str, Any]:
    """Ambil pengaturan anggaran bulanan aktif."""
    active_scope = current_student_id()
    student_id = _scoped_student_id(student_id)
    with connection() as conn:
        row = None
        if student_id:
            row = conn.execute(
                "SELECT * FROM financial_budgets WHERE student_id = ? "
                "ORDER BY updated_at DESC, rowid DESC LIMIT 1",
                (student_id,),
            ).fetchone()
        if row is None and not active_scope:
            row = conn.execute(
                "SELECT * FROM financial_budgets ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()

    if row:
        return dict(row)

    return {
        "id": None,
        "student_id": student_id,
        "anggaran_bulanan": 0.0,
        "mata_uang": "IDR",
        "persen_pokok": 50.0,
        "persen_akademik": 20.0,
        "persen_tabungan": 20.0,
        "persen_pribadi": 10.0,
        "updated_at": None,
    }


def save_financial_expense(
    *,
    deskripsi: str,
    kategori: str,
    jumlah: float,
    tanggal: str,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Catat satu transaksi pengeluaran baru."""
    expense_id = f"exp-{uuid4().hex[:8]}"
    student_id = _scoped_student_id(student_id)
    now = _now()
    with connection() as conn:
        conn.execute(
            "INSERT INTO financial_expenses (id, student_id, deskripsi, kategori, jumlah, "
            "tanggal, dibuat_at) VALUES (?,?,?,?,?,?,?)",
            (
                expense_id,
                student_id,
                deskripsi.strip(),
                kategori.strip(),
                float(jumlah),
                tanggal,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM financial_expenses WHERE id = ?", (expense_id,)
        ).fetchone()
    return dict(row)


def list_financial_expenses(
    student_id: str | None = None,
    *,
    bulan_prefix: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Daftar pengeluaran mahasiswa, bisa disaring per profil atau bulan (YYYY-MM)."""
    student_id = _scoped_student_id(student_id)
    query = "SELECT * FROM financial_expenses"
    syarat: list[str] = []
    nilai: list[Any] = []

    if student_id:
        syarat.append("student_id = ?")
        nilai.append(student_id)
    if bulan_prefix:
        syarat.append("tanggal LIKE ?")
        nilai.append(f"{bulan_prefix}%")
    if syarat:
        query += " WHERE " + " AND ".join(syarat)

    query += " ORDER BY tanggal DESC, dibuat_at DESC, rowid DESC LIMIT ?"
    nilai.append(limit)

    with connection() as conn:
        rows = conn.execute(query, tuple(nilai)).fetchall()
    return [dict(row) for row in rows]


def delete_financial_expense(expense_id: str) -> bool:
    """Hapus satu catatan pengeluaran berdasarkan id (exp-...)."""
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("DELETE FROM financial_expenses WHERE id=? AND student_id=?", (expense_id, student_id))
        else:
            hasil = conn.execute("DELETE FROM financial_expenses WHERE id = ?", (expense_id,))
        return hasil.rowcount > 0


# ═══════════════════════════════════════════════════════════════════
# Perubahan profil lewat chatbot (setelah profil dikunci)
# ═══════════════════════════════════════════════════════════════════
def _baris_perubahan(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "student_id": row["student_id"],
        "bagian": row["bagian"],
        "pesan": row["pesan"],
        "sebelum": _loads(row["sebelum"], None),
        "sesudah": _loads(row["sesudah"], None),
        "ringkas": row["ringkas"],
        "status": row["status"],
        "dibuat_at": row["dibuat_at"],
        "diterapkan_at": row["diterapkan_at"],
    }


def save_profile_change(
    student_id: str, bagian: str, pesan: str, sebelum: Any, sesudah: Any, ringkas: str
) -> dict[str, Any]:
    student_id = _scoped_student_id(student_id) or student_id
    cid = f"chg-{uuid4().hex[:8]}"
    with connection() as conn:
        # Usulan lama yang belum dijawab otomatis batal (hanya satu yang aktif).
        conn.execute(
            "UPDATE profile_changes SET status = 'dibatalkan' "
            "WHERE student_id = ? AND status = 'menunggu'",
            (student_id,),
        )
        conn.execute(
            "INSERT INTO profile_changes (id, student_id, bagian, pesan, sebelum, sesudah, "
            "ringkas, status, dibuat_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (cid, student_id, bagian, pesan[:500], _dumps(sebelum), _dumps(sesudah),
             ringkas, "menunggu", _now()),
        )
    return get_profile_change(cid) or {}


def get_profile_change(change_id: str) -> dict[str, Any] | None:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT * FROM profile_changes WHERE id=? AND student_id=?", (change_id, student_id)).fetchone()
        else:
            row = conn.execute("SELECT * FROM profile_changes WHERE id = ?", (change_id,)).fetchone()
    return _baris_perubahan(row) if row else None


def set_profile_change_status(change_id: str, status: str) -> bool:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("UPDATE profile_changes SET status=?,diterapkan_at=CASE WHEN ?='diterapkan' THEN ? ELSE diterapkan_at END WHERE id=? AND student_id=? AND status='menunggu'", (status, status, _now(), change_id, student_id))
        else:
            hasil = conn.execute("UPDATE profile_changes SET status=?,diterapkan_at=CASE WHEN ?='diterapkan' THEN ? ELSE diterapkan_at END WHERE id=? AND status='menunggu'", (status, status, _now(), change_id))
        return hasil.rowcount > 0


def list_profile_changes(student_id: str, limit: int = 10) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM profile_changes WHERE student_id = ? AND status = 'diterapkan' "
            "ORDER BY diterapkan_at DESC, rowid DESC LIMIT ?",
            (student_id, limit),
        ).fetchall()
    return [_baris_perubahan(row) for row in rows]


def count_profile_changes_since(student_id: str, sejak_iso: str) -> int:
    with connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM profile_changes WHERE student_id = ? "
            "AND status = 'diterapkan' AND diterapkan_at >= ?",
            (student_id, sejak_iso),
        ).fetchone()
    return int(row["n"] if row else 0)


# ═══════════════════════════════════════════════════════════════════
# Ganti satu soal di sesi latihan yang masih berjalan
# ═══════════════════════════════════════════════════════════════════
def get_exam_replacements(session_id: str) -> list[dict[str, Any]]:
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT ganti_log FROM exam_sessions WHERE id=? AND student_id=?", (session_id, student_id)).fetchone()
        else:
            row = conn.execute("SELECT ganti_log FROM exam_sessions WHERE id = ?", (session_id,)).fetchone()
    return _loads(row["ganti_log"], []) if row else []


def replace_exam_question(session_id: str, soal: list[Any], catatan: dict[str, Any]) -> bool:
    """Simpan daftar soal baru + catatan penggantian (hanya bila sesi belum dinilai)."""
    log = get_exam_replacements(session_id)
    log.append(catatan)
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            hasil = conn.execute("UPDATE exam_sessions SET soal=?,ganti_log=? WHERE id=? AND student_id=? AND selesai_at IS NULL", (_dumps([s.model_dump() for s in soal]), _dumps(log), session_id, student_id))
        else:
            hasil = conn.execute("UPDATE exam_sessions SET soal=?,ganti_log=? WHERE id=? AND selesai_at IS NULL", (_dumps([s.model_dump() for s in soal]), _dumps(log), session_id))
        return hasil.rowcount > 0


def latest_active_exam_session() -> str | None:
    """Id sesi latihan terbaru yang belum dikumpulkan."""
    with connection() as conn:
        student_id = current_student_id()
        if student_id:
            row = conn.execute("SELECT id FROM exam_sessions WHERE student_id=? AND selesai_at IS NULL ORDER BY mulai_at DESC,rowid DESC LIMIT 1", (student_id,)).fetchone()
        else:
            row = conn.execute("SELECT id FROM exam_sessions WHERE selesai_at IS NULL ORDER BY mulai_at DESC,rowid DESC LIMIT 1").fetchone()
    return row["id"] if row else None
