"""Mesin penilaian kecocokan beasiswa.

Metode: **content-based filtering** (membandingkan isi profil dengan atribut
beasiswa) yang digabung dengan **weighted scoring** (bobot per komponen).
Semua komponen bernilai 0-100, lalu dijumlahkan sesuai bobot di
`shared/constants.py` sehingga skor akhir juga 0-100.

Rumus:
    skor = 100 x SUM( bobot_i x komponen_i / 100 )
"""

from __future__ import annotations

import re

from shared.constants import ACHIEVEMENT_POINTS, MATCH_WEIGHTS
from shared.schemas import MatchResult, Scholarship, StudentProfile
from shared.utils import (
    clamp,
    days_until,
    estimasi_ielts,
    kata_beririsan,
    normalize,
)

_IELTS_RE = re.compile(r"ielts\s*([0-9](?:[.,][0-9])?)", re.IGNORECASE)


def gpa_component(gpa: float, min_gpa: float) -> float:
    """Kecocokan IPK terhadap syarat minimal."""
    if min_gpa <= 0:
        if gpa >= 3.0:
            return 100.0
        return 80.0 if gpa >= 2.5 else 60.0

    if gpa < min_gpa:
        selisih = min_gpa - gpa
        return clamp(55.0 - selisih * 60.0)

    sisa = max(4.0 - min_gpa, 0.001)
    rasio = (gpa - min_gpa) / sisa
    return clamp(70.0 + rasio * 30.0)


def field_component(profile: StudentProfile, scholarship: Scholarship) -> float:
    """Kesesuaian bidang studi / minat (content-based filtering)."""
    bidang_beasiswa = [item for item in scholarship.fields if normalize(item) != "semua"]
    if not bidang_beasiswa:
        return 70.0

    minat = [*profile.field_interest, profile.major]
    irisan = kata_beririsan(minat, bidang_beasiswa)
    if irisan <= 0:
        return 25.0
    return clamp(40.0 + irisan * 100.0)


def degree_component(profile: StudentProfile, scholarship: Scholarship) -> float:
    """Kecocokan jenjang memakai jenjang TUJUAN, bukan jenjang saat ini.

    Mahasiswa S1 yang mencari S2 tidak dinilai cocok untuk beasiswa S1.
    Siswa SMA otomatis dinilai untuk beasiswa S1.
    """
    if not scholarship.degree_levels:
        return 70.0
    return 100.0 if profile.jenjang_target in scholarship.degree_levels else 0.0


def country_component(profile: StudentProfile, scholarship: Scholarship) -> float:
    """Skor negara: diambil yang TERBAIK dari semua negara tujuan user.

    Dengan begitu memilih "Amerika" dan "Inggris" sekaligus tidak saling
    meniadakan -- beasiswa di salah satu negara tetap mendapat skor penuh.
    """
    tujuan = [normalize(item) for item in profile.negara_tujuan if item]
    if not tujuan:
        return 60.0

    negara = normalize(scholarship.country)
    skor = 40.0  # default: negara berbeda

    for target in tujuan:
        if negara in {"luar negeri", "uni eropa"}:
            nilai = 100.0 if target != "indonesia" else 35.0
        elif negara == target:
            nilai = 100.0
        elif negara == "indonesia" and target == "indonesia":
            nilai = 100.0
        else:
            nilai = 40.0
        skor = max(skor, nilai)

    return skor


def achievement_component(profile: StudentProfile) -> float:
    poin_prestasi = 0
    for item in profile.experiences:
        if item.kind != "prestasi":
            continue
        nilai = ACHIEVEMENT_POINTS.get(normalize(item.level or "lainnya"), 30)
        poin_prestasi = max(poin_prestasi, nilai)

    bonus_skill = min(30.0, sum(max(0, skill.level - 2) for skill in profile.skills) * 5.0)

    if poin_prestasi:
        return clamp(poin_prestasi * 0.7 + bonus_skill)
    return clamp(30.0 + bonus_skill)


def deadline_component(deadline: str | None) -> float:
    sisa = days_until(deadline)
    if sisa is None:
        return 60.0
    if sisa < 0:
        return 0.0
    if sisa <= 14:
        return 60.0
    if sisa <= 45:
        return 90.0
    if sisa <= 120:
        return 100.0
    return 75.0


def _cek_bahasa(profile: StudentProfile, scholarship: Scholarship) -> tuple[bool, str]:
    """True bila syarat bahasa terpenuhi/tidak disebut."""
    syarat = scholarship.language_requirement or ""
    match = _IELTS_RE.search(syarat)
    if not match:
        return True, ""

    target = float(match.group(1).replace(",", "."))
    dimiliki = estimasi_ielts(profile.english_score)
    if dimiliki is None:
        return False, f"Butuh IELTS {target:g}; skor bahasa Inggris belum ada"
    if dimiliki + 0.01 < target:
        return False, f"Butuh IELTS {target:g}; perkiraanmu setara {dimiliki:g}"
    return True, ""


def score_scholarship(profile: StudentProfile, scholarship: Scholarship) -> MatchResult:
    """Hitung skor kecocokan satu beasiswa terhadap profil."""
    komponen = {
        "gpa": gpa_component(profile.gpa, scholarship.min_gpa),
        "field": field_component(profile, scholarship),
        "degree": degree_component(profile, scholarship),
        "country": country_component(profile, scholarship),
        "achievement": achievement_component(profile),
        "deadline": deadline_component(scholarship.deadline),
    }

    total = sum(komponen[kunci] * MATCH_WEIGHTS[kunci] for kunci in MATCH_WEIGHTS)
    skor = round(clamp(total), 1)

    alasan: list[str] = []
    celah: list[str] = []

    if komponen["gpa"] >= 85:
        alasan.append(f"IPK {profile.gpa:.2f} memenuhi syarat minimal {scholarship.min_gpa:g}")
    elif profile.gpa < scholarship.min_gpa:
        celah.append(f"IPK {profile.gpa:.2f} di bawah syarat minimal {scholarship.min_gpa:g}")

    if komponen["field"] >= 80:
        alasan.append(f"Bidang sesuai: {', '.join(scholarship.fields)}")
    elif normalize("semua") not in [normalize(item) for item in scholarship.fields]:
        celah.append("Bidang studimu belum termasuk bidang prioritas beasiswa ini")

    if komponen["degree"] >= 100:
        alasan.append(f"Jenjang {profile.degree} diterima")
    elif scholarship.degree_levels:
        celah.append(
            f"Jenjang {profile.degree} tidak termasuk ({', '.join(scholarship.degree_levels)})"
        )

    tujuan = normalize(profile.destination_country)
    negara = normalize(scholarship.country)
    if komponen["country"] >= 90:
        alasan.append(f"Negara tujuan sesuai ({scholarship.country})")
    elif tujuan and negara not in {"luar negeri", "uni eropa"}:
        celah.append(f"Negara tujuanmu {profile.destination_country}, beasiswa ini di {scholarship.country}")

    if komponen["achievement"] >= 70:
        alasan.append("Prestasi/keterampilan menambah nilai seleksi")

    sisa_hari = days_until(scholarship.deadline)
    if sisa_hari is not None:
        if sisa_hari < 0:
            celah.append(f"Pendaftaran sudah ditutup ({scholarship.deadline})")
        elif sisa_hari <= 30:
            alasan.append(f"Deadline {scholarship.deadline} ({sisa_hari} hari lagi) — segera siapkan")

    bahasa_ok, pesan_bahasa = _cek_bahasa(profile, scholarship)
    if not bahasa_ok:
        celah.append(pesan_bahasa)
    elif scholarship.language_requirement:
        alasan.append(f"Syarat bahasa terpenuhi ({scholarship.language_requirement})")

    return MatchResult(
        scholarship=scholarship,
        score=skor,
        breakdown={kunci: round(nilai, 1) for kunci, nilai in komponen.items()},
        reasons=alasan,
        gaps=celah,
    )


def rank_scholarships(
    profile: StudentProfile,
    scholarships: list[Scholarship],
    *,
    limit: int | None = None,
    min_score: float | None = None,
) -> list[MatchResult]:
    """Urutkan beasiswa dari yang paling cocok. Skor tertinggi di atas."""
    hasil = [score_scholarship(profile, item) for item in scholarships]

    if min_score is not None:
        hasil = [item for item in hasil if item.score >= min_score]

    hasil.sort(key=lambda item: (-item.score, item.scholarship.name))
    return hasil[:limit] if limit else hasil
