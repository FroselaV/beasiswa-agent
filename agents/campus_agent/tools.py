"""Tool Agent 3 — University & Study Program Insight.

Menyediakan informasi universitas, persyaratan masuk, kurikulum program studi,
kompetensi lulusan, prospek karier, pencarian kampus online, serta peninjauan
kandidat kampus berbasis prompt.
"""

from __future__ import annotations

import re
from difflib import get_close_matches
from typing import Any

from agents.campus_agent import web as campus_web
from backend.db import repositories as repo
from shared.schemas import StudyProgram, University
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import batas_diminta, inisial, kata_pencarian, normalize

_RE_CAMP_ID = re.compile(r"\b(camp-[a-z0-9]+)\b", re.IGNORECASE)
_RE_JENJANG = re.compile(r"\b(s1|s2|s3)\b", re.IGNORECASE)
_KATA_GENERIK_KAMPUS = frozenset(
    {"universitas", "kampus", "institut", "sekolah", "politeknik", "akademi", "indonesia"}
)
_AKRONIM_DIABAIKAN = frozenset({"di", "ke", "ya", "ai", "s1", "s2", "s3"})
_KATA_BUKAN_PRODI = frozenset(
    {
        "kurikulum", "mata", "kuliah", "matkul", "kompetensi", "semester",
        "prospek", "karier", "karir", "gaji", "kerja", "program", "studi",
        "prodi", "jurusan", "detail", "info", "informasi", "tentang",
        "apa", "saja", "di", "ke", "yang", "dan", "untuk", "dari", "bidang",
    }
)
_ALIAS_NEGARA: dict[str, tuple[str, ...]] = {
    "indonesia": ("indonesia",),
    "jepang": ("jepang", "japan"),
    "inggris": ("inggris", "uk", "united kingdom", "britania"),
    "jerman": ("jerman", "germany"),
    "belanda": ("belanda", "netherlands", "holland"),
    "amerika": ("amerika", "amerika serikat", "usa", "united states", "us"),
    "australia": ("australia", "aussie"),
    "korea selatan": ("korea selatan", "korsel", "south korea", "korea"),
    "singapura": ("singapura", "singapore"),
    "malaysia": ("malaysia",),
    "taiwan": ("taiwan",),
    "prancis": ("prancis", "perancis", "france"),
    "kanada": ("kanada", "canada"),
    "swedia": ("swedia", "sweden"),
    "selandia baru": ("selandia baru", "new zealand"),
}


def _peta_kampus() -> dict[str, str]:
    return {item.id: item.name for item in repo.list_universities()}


def _lokasi(city: str | None, country: str | None) -> str:
    bagian = [x for x in (city, country) if x]
    return ", ".join(bagian) or "-"


def _cari_kampus(kata: str) -> University | None:
    daftar = repo.list_universities()
    kunci = normalize(kata)
    if not kunci:
        return None
    kunci_rapat = kunci.replace(" ", "")

    # 1) id atau nama persis.
    for item in daftar:
        if item.id == kata.strip() or normalize(item.name) == kunci:
            return repo.get_university(item.id)

    # 2) singkatan persis, mis. "UIB" -> Universitas Internasional Batam.
    for item in daftar:
        if inisial(item.name) == kunci_rapat:
            return repo.get_university(item.id)

    # 3) nama kampus disebut utuh di dalam kalimat (prioritaskan nama terpanjang).
    for item in sorted(daftar, key=lambda x: len(x.name), reverse=True):
        nama_norm = normalize(item.name)
        if nama_norm and nama_norm in kunci:
            return repo.get_university(item.id)

    # 4) kueri merupakan bagian dari nama kampus (abaikan kata generik).
    if kunci not in _KATA_GENERIK_KAMPUS:
        for item in daftar:
            if kunci in normalize(item.name):
                return repo.get_university(item.id)

    # 5) singkatan kampus di dalam kalimat, mis. "kurikulum hukum di UGM".
    kata_semua = set(kunci.split())
    for item in daftar:
        singkat = inisial(item.name)
        if len(singkat) >= 2 and singkat not in _AKRONIM_DIABAIKAN and singkat in kata_semua:
            return repo.get_university(item.id)

    kata_kunci = set(kata_pencarian(kata))
    if not kata_kunci:
        return None

    # 6) pencocokan longgar memakai kata bermakna saja (stopwords dibuang).
    terbaik: tuple[int, str] | None = None
    for item in daftar:
        cocok = len(kata_kunci & set(kata_pencarian(item.name)))
        if cocok and (terbaik is None or cocok > terbaik[0]):
            terbaik = (cocok, item.id)
    return repo.get_university(terbaik[1]) if terbaik else None


def _cari_program(kata: str) -> tuple[StudyProgram, str] | None:
    """Cari program studi; kembalikan (prodi, nama kampus).

    Bila kalimat menyebut kampus ("... di UGM"), pencarian dibatasi ke kampus
    itu lebih dulu supaya "Ilmu Hukum di UGM" tidak tertukar dengan kampus lain.
    """
    kunci = normalize(kata)
    if not kunci:
        return None
    peta = _peta_kampus()
    kata_kunci = set(kata_pencarian(kata))

    kampus_disebut = _cari_kampus(kata)
    if kampus_disebut is not None:
        kandidat = [
            prodi
            for prodi in repo.list_programs()
            if prodi.university_id == kampus_disebut.id
        ]
        if kandidat:
            for prodi in kandidat:
                if prodi.id == kata.strip() or normalize(prodi.name) in kunci:
                    return prodi, kampus_disebut.name

            terbaik_lokal = max(
                kandidat,
                key=lambda prodi: len(kata_kunci & set(kata_pencarian(prodi.name))),
            )
            skor_terbaik = len(kata_kunci & set(kata_pencarian(terbaik_lokal.name)))
            if skor_terbaik > 0:
                return terbaik_lokal, kampus_disebut.name

            # Jika tidak ada kata prodi lain selain nama kampus & kata tanya, ambil prodi pertama.
            kata_kampus = set(kata_pencarian(kampus_disebut.name)) | {
                inisial(kampus_disebut.name)
            }
            sisa_kata = kata_kunci - kata_kampus - _KATA_BUKAN_PRODI
            if not sisa_kata:
                return kandidat[0], kampus_disebut.name
            return None

    terbaik: tuple[int, StudyProgram] | None = None
    for prodi in repo.list_programs():
        nama_kampus = normalize(peta.get(prodi.university_id, ""))
        gabungan = f"{normalize(prodi.name)} {nama_kampus}"

        if normalize(prodi.name) == kunci or prodi.id == kata.strip():
            return prodi, peta.get(prodi.university_id, "")
        if kunci in gabungan:
            return prodi, peta.get(prodi.university_id, "")

        cocok = len(kata_kunci & set(kata_pencarian(gabungan)))
        if cocok and (terbaik is None or cocok > terbaik[0]):
            terbaik = (cocok, prodi)

    if terbaik:
        return terbaik[1], peta.get(terbaik[1].university_id, "")
    return None


def _jurusan_profil(student_id: str | None = None) -> str:
    """Jurusan (atau bidang minat pertama) dari profil aktif."""
    profil = repo.get_student(student_id)
    if profil is None:
        return ""
    if profil.major:
        return profil.major
    return profil.field_interest[0] if profil.field_interest else ""


def _tebak_jurusan(jurusan: str, jenjang: str | None = None) -> str | None:
    """Tebak nama prodi yang dimaksud bila ada salah ketik (mis. "akutansi")."""
    kata_jurusan = kata_pencarian(jurusan)
    if not kata_jurusan:
        return None

    for prodi in repo.list_programs():
        if jenjang and prodi.degree != jenjang:
            continue
        for kata_prodi in kata_pencarian(prodi.name):
            for kata in kata_jurusan:
                if get_close_matches(kata, [kata_prodi], n=1, cutoff=0.82):
                    return prodi.name
    return None


def _cocokkan_prodi(
    jurusan: str, jenjang: str | None = None
) -> list[StudyProgram]:
    """Semua prodi yang namanya beririsan dengan jurusan user."""
    kata_jurusan = set(kata_pencarian(jurusan))
    if not kata_jurusan:
        return []

    hasil: list[StudyProgram] = []
    for prodi in repo.list_programs():
        if jenjang and prodi.degree != jenjang:
            continue
        kata_prodi = set(kata_pencarian(prodi.name))
        if kata_jurusan & kata_prodi:
            hasil.append(prodi)

    hasil.sort(
        key=lambda prodi: -len(kata_jurusan & set(kata_pencarian(prodi.name)))
    )
    return hasil


def _ekstrak_negara(text: str) -> str | None:
    """Cari nama negara dari katalog kampus atau alias umum."""
    try:
        negara_katalog = sorted(
            {item.country for item in repo.list_universities() if item.country},
            key=len,
            reverse=True,
        )
    except Exception:  # noqa: BLE001 - filter opsional
        negara_katalog = []

    for negara in negara_katalog:
        n_norm = normalize(negara)
        if not n_norm:
            continue
        if n_norm == "inggris" and re.search(r"\bbahasa\s+inggris\b", text):
            continue
        if re.search(rf"\b{re.escape(n_norm)}\b", text):
            return negara

    for kanon, sinonim in _ALIAS_NEGARA.items():
        for kata in sinonim:
            if kata == "inggris" and re.search(r"\bbahasa\s+inggris\b", text):
                continue
            if kata == "us" and not re.search(r"\b(?:di|ke|negara)\s+us\b", text):
                continue
            if re.search(rf"\b{re.escape(kata)}\b", text):
                for negara in negara_katalog:
                    n_norm = normalize(negara)
                    if n_norm in sinonim or n_norm == kanon:
                        return negara
                return kanon.title()
    return None


def _bersihkan_nama_kampus(query: str) -> str:
    teks = normalize(query)
    for frasa in (
        "persyaratan masuk",
        "syarat masuk",
        "admission",
        "profil kampus",
        "profil universitas",
        "detail kampus",
        "detail universitas",
        "info kampus",
        "info universitas",
        "peringkat",
        "ranking",
        "akreditasi",
        "tentang",
        "tolong",
        "cek",
        "lihat",
        "tampilkan",
        "dong",
        "ya",
    ):
        teks = re.sub(rf"\b{re.escape(frasa)}\b", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip()
    return teks or query.strip()


def _bersihkan_target_kandidat(query: str) -> str:
    match_id = _RE_CAMP_ID.search(query)
    if match_id:
        return match_id.group(1).lower()
    teks = normalize(query)
    for kata in (
        "setujui",
        "approve",
        "terima",
        "acc",
        "tolak",
        "reject",
        "batalkan",
        "kandidat",
        "kampus",
        "universitas",
        "dong",
        "ya",
        "tolong",
    ):
        teks = re.sub(rf"\b{re.escape(kata)}\b", " ", teks)
    return re.sub(r"\s+", " ", teks).strip()


def _resolve_campus_candidate(target: str) -> tuple[dict[str, Any] | None, str | None]:
    raw = (target or "").strip()
    if not raw:
        return None, "Sebutkan ID kandidat kampus (contoh: `camp-1234abcd`) atau nama kampusnya."

    match_id = _RE_CAMP_ID.search(raw)
    if match_id:
        cid = match_id.group(1).lower()
        kandidat = repo.get_campus_candidate(cid)
        if kandidat is not None:
            return kandidat, None
        return None, f"Kandidat kampus `{cid}` tidak ditemukan."

    kunci = normalize(raw)
    kunci_rapat = kunci.replace(" ", "")
    kata_kunci = set(kata_pencarian(raw))
    pending = repo.list_campus_candidates(status="pending", limit=200)

    persis = [
        item
        for item in pending
        if normalize(item.get("name") or "") == kunci
        or inisial(item.get("name") or "") == kunci_rapat
    ]
    if len(persis) == 1:
        return persis[0], None

    cocok = [
        item
        for item in pending
        if (kunci and kunci in normalize(item.get("name") or ""))
        or (kata_kunci and kata_kunci <= set(kata_pencarian(item.get("name") or "")))
    ]
    if len(cocok) == 1:
        return cocok[0], None
    if len(cocok) > 1:
        daftar = ", ".join(f"{item['name']} (`{item['id']}`)" for item in cocok[:5])
        return None, f"Ada beberapa kandidat kampus yang cocok: {daftar}. Sebutkan ID-nya (`camp-...`)."

    return None, (
        f"Kandidat kampus pending '{raw}' tidak ditemukan. "
        'Cek daftar lewat perintah "daftar kandidat kampus".'
    )


def _ekstrak_argumen_cari_online(query: str) -> dict[str, Any]:
    """Ekstrak nama_kampus, prodi, dan jenjang dari kalimat pencarian kampus online."""
    teks = normalize(query)
    teks = re.sub(r"\b(?:carikan|cari)\s+(?:program studi|prodi)\b", "prodi", teks)
    for frasa in (
        "cari kampus di internet",
        "cari universitas di internet",
        "kampus di luar katalog",
        "yang belum ada di katalog",
        "belum ada di katalog",
        "dari internet",
        "di internet",
        "dari web",
        "di web",
        "secara online",
        "online",
        "carikan kampus",
        "cari kampus",
        "carikan universitas",
        "cari universitas",
        "tolong",
        "dong",
        "ya",
        "baru",
    ):
        teks = teks.replace(frasa, " ")
    teks = re.sub(r"\s+", " ", teks).strip()

    args: dict[str, Any] = {}
    match_jenjang = _RE_JENJANG.search(teks)
    if match_jenjang:
        args["jenjang"] = match_jenjang.group(1).upper()
        teks = re.sub(r"\b(s1|s2|s3)\b", " ", teks, flags=re.IGNORECASE)
        teks = re.sub(r"\s+", " ", teks).strip()

    match_prodi = re.search(r"\b(?:program studi|prodi|jurusan)\s+(.+)", teks)
    if match_prodi:
        sebelum = teks[: match_prodi.start()].strip(" ,.-")
        sesudah = match_prodi.group(1).strip(" ,.-")
        if " di " in sesudah:
            prodi_teks, kampus_teks = sesudah.rsplit(" di ", 1)
            if prodi_teks.strip():
                args["prodi"] = prodi_teks.strip()
            if kampus_teks.strip() and not sebelum:
                sebelum = kampus_teks.strip()
        elif sesudah:
            args["prodi"] = sesudah
        teks = sebelum

    teks = re.sub(r"\b(yang|untuk|tentang|di|ke)\b", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip(" ,.-")
    if len(teks) >= 2 and teks not in {"luar negeri", "dalam negeri", "mana", "apa", "saja"}:
        args["nama_kampus"] = teks
    return args


# ═══════════════════════════════════════════════════════════════════
# Tool
# ═══════════════════════════════════════════════════════════════════
async def programs_for_profile(
    student_id: str | None = None, limit: int = 10
) -> dict[str, Any]:
    """Program studi di semua kampus yang sesuai dengan jurusan di profil."""
    jurusan = _jurusan_profil(student_id)
    if not jurusan:
        return {
            "action": "no_profile",
            "error": "Jurusan di profil belum diisi. Isi dulu di tab Profil, "
            "lalu saya carikan program studi yang sesuai.",
            "items": [],
        }

    profil = repo.get_student(student_id)
    jenjang = profil.jenjang_target if profil is not None else None

    prodi = _cocokkan_prodi(jurusan, jenjang)
    tebakan: str | None = None

    if not prodi:
        tebakan = _tebak_jurusan(jurusan, jenjang)
        if tebakan:
            prodi = _cocokkan_prodi(tebakan, jenjang)

    if not prodi:
        semua = _cocokkan_prodi(jurusan)
        if semua:
            jenjang_ada = sorted({item.degree for item in semua})
            return {
                "action": "jenjang_tidak_tersedia",
                "jurusan": jurusan,
                "jenjang_diminta": jenjang,
                "jenjang_tersedia": jenjang_ada,
                "error": (
                    f"Katalog belum punya prodi '{jurusan}' untuk jenjang {jenjang}. "
                    f"Yang tersedia: {', '.join(jenjang_ada)}. "
                    "Saya bisa mencarikannya di internet."
                ),
                "items": [],
            }

        tersedia = sorted({item.name for item in repo.list_programs()})
        return {
            "action": "not_found",
            "jurusan": jurusan,
            "error": f"Belum ada program studi '{jurusan}' di katalog kampus.",
            "tersedia": tersedia[:12],
            "items": [],
        }

    peta = _peta_kampus()
    items = [
        {
            "id": item.id,
            "name": item.name,
            "degree": item.degree,
            "university": peta.get(item.university_id, ""),
            "faculty": item.faculty,
            "accreditation": item.accreditation,
            "jumlah_mata_kuliah": len(item.courses),
            "kompetensi": item.competencies,
            "contoh_mata_kuliah": [mata.name for mata in item.courses[:4]],
            "careers": [karier.position for karier in item.careers],
        }
        for item in prodi[: max(1, int(limit))]
    ]

    return {
        "action": "programs_for_me",
        "jurusan": jurusan,
        "jenjang": jenjang,
        "count": len(items),
        "total_cocok": len(prodi),
        "catatan": (
            f"'{jurusan}' dibaca sebagai '{tebakan}'" if tebakan else None
        ),
        "sama_dengan_jenjang_sekarang": (
            profil is not None and jenjang == profil.degree
        ),
        "items": items,
    }


async def list_universities(country: str | None = None) -> dict[str, Any]:
    """Daftar universitas beserta program studi yang tersedia."""
    kampus = repo.list_universities(country)
    peta_prodi: dict[str, list[str]] = {}
    for prodi in repo.list_programs():
        peta_prodi.setdefault(prodi.university_id, []).append(
            f"{prodi.name} ({prodi.degree})"
        )

    return {
        "action": "universities",
        "country": country,
        "count": len(kampus),
        "items": [
            {
                "id": item.id,
                "name": item.name,
                "country": item.country,
                "city": item.city,
                "ranking": item.ranking,
                "programs": peta_prodi.get(item.id, []),
            }
            for item in kampus
        ],
    }


async def university_detail(name: str) -> dict[str, Any]:
    """Profil universitas: lokasi, peringkat, persyaratan masuk, dan prodi."""
    kampus = _cari_kampus(name)
    if kampus is None:
        return {
            "action": "not_found",
            "error": f"Universitas '{name}' tidak ada di katalog.",
        }

    return {
        "action": "university",
        "name": kampus.name,
        "country": kampus.country,
        "city": kampus.city,
        "ranking": kampus.ranking,
        "profile": kampus.profile,
        "website": kampus.website,
        "admission_requirements": kampus.admission_requirements,
        "programs": [
            {
                "id": prodi.id,
                "name": prodi.name,
                "degree": prodi.degree,
                "faculty": prodi.faculty,
                "accreditation": prodi.accreditation,
            }
            for prodi in kampus.programs
        ],
    }


async def program_detail(
    name: str | None = None, student_id: str | None = None
) -> dict[str, Any]:
    """Kurikulum program studi: mata kuliah per semester, kompetensi, karier."""
    kunci = (name or "").strip()
    if not kunci:
        sesuai = await programs_for_profile(student_id=student_id, limit=1)
        if sesuai["action"] != "programs_for_me":
            return sesuai
        kunci = sesuai["items"][0]["id"]

    hasil = _cari_program(kunci)
    if hasil is None:
        return {
            "action": "not_found",
            "error": f"Program studi '{kunci}' tidak ada di katalog.",
        }

    prodi, nama_kampus = hasil
    per_semester: dict[int, list[dict[str, Any]]] = {}
    for mata_kuliah in prodi.courses:
        per_semester.setdefault(mata_kuliah.semester, []).append(
            {
                "name": mata_kuliah.name,
                "credits": mata_kuliah.credits,
                "competencies": mata_kuliah.competencies,
            }
        )

    return {
        "action": "program",
        "id": prodi.id,
        "name": prodi.name,
        "university": nama_kampus,
        "degree": prodi.degree,
        "faculty": prodi.faculty,
        "accreditation": prodi.accreditation,
        "description": prodi.description,
        "kompetensi_lulusan": prodi.competencies,
        "kurikulum": {
            str(semester): daftar for semester, daftar in sorted(per_semester.items())
        },
        "total_mata_kuliah": len(prodi.courses),
        "careers": [
            {
                "position": karier.position,
                "industry": karier.industry,
                "salary_range": karier.salary_range,
            }
            for karier in prodi.careers
        ],
    }


async def _cari_kampus_online(
    nama_kampus: str | None = None,
    prodi: str | None = None,
    jenjang: str | None = None,
    limit: int = 2,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Tool: cari kampus di internet lalu simpan sebagai kandidat."""
    return await campus_web.cari_kampus_online(
        nama_kampus=nama_kampus,
        prodi=prodi,
        jenjang=jenjang,
        student_id=student_id,
        limit=limit,
    )


async def list_campus_candidates(
    status: str = "pending",
    limit: int = 20,
) -> dict[str, Any]:
    """Daftar kandidat kampus hasil pencarian online untuk ditinjau."""
    peta_status = {
        "pending": "pending",
        "menunggu": "pending",
        "approved": "approved",
        "disetujui": "approved",
        "rejected": "rejected",
        "ditolak": "rejected",
        "all": None,
        "semua": None,
    }
    raw = (status or "pending").strip().lower()
    filter_status = peta_status.get(raw, "pending")
    items = repo.list_campus_candidates(
        status=filter_status,
        limit=max(1, min(int(limit or 20), 50)),
    )
    pending_count = len(repo.list_campus_candidates(status="pending", limit=200))
    return {
        "action": "candidates",
        "status": filter_status or "semua",
        "count": len(items),
        "pending_count": pending_count,
        "items": items,
    }


async def approve_campus_candidate(candidate_id: str) -> dict[str, Any]:
    """Setujui kandidat kampus (ID `camp-...` atau nama/singkatan unik)."""
    kandidat, error = _resolve_campus_candidate(candidate_id)
    if error or kandidat is None:
        return {
            "action": "candidate_error",
            "error": error or "Kandidat kampus tidak ditemukan.",
        }

    cid = kandidat["id"]
    if kandidat.get("status") != "pending":
        return {
            "action": "candidate_error",
            "error": (
                f"Kandidat kampus `{cid}` ({kandidat.get('name')}) sudah diproses "
                f"(status: {kandidat.get('status')})."
            ),
        }

    hasil = repo.approve_campus_candidate(cid)
    if hasil is None:
        return {
            "action": "candidate_error",
            "error": (
                f"Kandidat kampus `{cid}` gagal disetujui "
                "(pastikan kandidat memiliki minimal satu program studi yang valid)."
            ),
        }

    return {
        "action": "candidate_approved",
        "candidate_id": cid,
        "university": {
            "id": hasil.id,
            "name": hasil.name,
            "country": hasil.country,
            "city": hasil.city,
            "program_count": len(hasil.programs),
        },
    }


async def reject_campus_candidate(candidate_id: str) -> dict[str, Any]:
    """Tolak kandidat kampus (ID `camp-...` atau nama/singkatan unik)."""
    kandidat, error = _resolve_campus_candidate(candidate_id)
    if error or kandidat is None:
        return {
            "action": "candidate_error",
            "error": error or "Kandidat kampus tidak ditemukan.",
        }

    cid = kandidat["id"]
    if kandidat.get("status") != "pending":
        return {
            "action": "candidate_error",
            "error": (
                f"Kandidat kampus `{cid}` ({kandidat.get('name')}) sudah diproses "
                f"(status: {kandidat.get('status')})."
            ),
        }

    if not repo.reject_campus_candidate(cid):
        return {
            "action": "candidate_error",
            "error": f"Kandidat kampus `{cid}` gagal ditolak.",
        }

    return {
        "action": "candidate_rejected",
        "candidate_id": cid,
        "name": kandidat.get("name"),
    }


async def career_prospects(
    name: str | None = None, student_id: str | None = None
) -> dict[str, Any]:
    """Prospek karier sebuah program studi."""
    kunci = (name or "").strip()

    if not kunci:
        jurusan = _jurusan_profil(student_id)
        if not jurusan:
            return {
                "action": "no_profile",
                "error": "Jurusan di profil belum diisi. Isi dulu di tab Profil, "
                "lalu saya tampilkan prospek kariernya.",
            }

        daftar_prodi = _cocokkan_prodi(jurusan)
        if not daftar_prodi:
            return {
                "action": "not_found",
                "error": f"Belum ada program studi '{jurusan}' di katalog kampus.",
            }

        peta = _peta_kampus()
        posisi: dict[str, dict[str, Any]] = {}
        kompetensi: list[str] = []
        kampus: list[str] = []

        for prodi in daftar_prodi:
            kampus.append(peta.get(prodi.university_id, ""))
            for karier in prodi.careers:
                posisi.setdefault(
                    karier.position,
                    {
                        "position": karier.position,
                        "industry": karier.industry,
                        "salary_range": karier.salary_range,
                    },
                )
            for item in prodi.competencies:
                if item not in kompetensi:
                    kompetensi.append(item)

        return {
            "action": "careers",
            "name": jurusan,
            "universities": sorted({nama for nama in kampus if nama}),
            "careers": list(posisi.values())[:10],
            "kompetensi": kompetensi[:6],
        }

    hasil = _cari_program(kunci)
    if hasil is None:
        return {
            "action": "not_found",
            "error": f"Program studi '{kunci}' tidak ada di katalog.",
        }

    prodi, nama_kampus = hasil
    return {
        "action": "careers",
        "name": prodi.name,
        "university": nama_kampus,
        "universities": [nama_kampus],
        "careers": [
            {
                "position": karier.position,
                "industry": karier.industry,
                "salary_range": karier.salary_range,
            }
            for karier in prodi.careers
        ],
        "kompetensi": prodi.competencies,
    }


# ═══════════════════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════════════════
def _format_karier(item: dict[str, Any]) -> str:
    detail = ", ".join(x for x in (item.get("industry"), item.get("salary_range")) if x)
    return f"  - {item['position']} ({detail})" if detail else f"  - {item['position']}"


def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action == "error":
        return f"Maaf, informasi kampus gagal diambil: {facts.get('error')}"

    if action == "not_found":
        pesan = facts.get("error", "Data kampus tidak ditemukan.")
        if facts.get("tersedia"):
            pesan += "\nSementara yang tersedia: " + ", ".join(facts["tersedia"])
        return pesan

    if action in {"no_profile", "jenjang_tidak_tersedia", "candidate_error"}:
        return facts.get("error", "Data tidak tersedia.")

    if action == "programs_for_me":
        kepala = f"**{facts['total_cocok']} program studi** untuk jurusan {facts['jurusan']}"
        if facts.get("jenjang"):
            kepala += f" (jenjang {facts['jenjang']})"
        baris = [kepala]
        if facts.get("catatan"):
            baris.append(f"Catatan: {facts['catatan']}")
        for item in facts["items"]:
            contoh = ", ".join(item["contoh_mata_kuliah"]) or "-"
            karier = ", ".join(item["careers"][:3]) or "-"
            baris.append(
                f"\n- **{item['name']} ({item['degree']})** — {item['university']}"
                f"\n   Akreditasi {item['accreditation'] or '-'} · "
                f"{item['jumlah_mata_kuliah']} mata kuliah"
                f"\n   Mata kuliah: {contoh}"
                f"\n   Prospek karier: {karier}"
            )
        return "\n".join(baris)

    if action == "universities":
        if not facts["items"]:
            negara = facts.get("country")
            if negara:
                return f"Belum ada universitas di negara **{negara}** pada katalog."
            return "Katalog kampus masih kosong."
        header = (
            f"Ada {facts['count']} universitas di **{facts['country']}**:"
            if facts.get("country")
            else f"Ada {facts['count']} universitas di katalog:"
        )
        baris = [header]
        for item in facts["items"]:
            prodi = ", ".join(item["programs"][:4]) or "-"
            lokasi = _lokasi(item.get("city"), item.get("country"))
            baris.append(
                f"- **{item['name']}** ({lokasi}) · peringkat {item['ranking'] or '-'}\n"
                f"  Prodi: {prodi}"
            )
        return "\n".join(baris)

    if action == "university":
        syarat = "\n".join(f"  - {item}" for item in facts["admission_requirements"]) or "  -"
        prodi = "\n".join(
            f"  - {item['name']} ({item['degree']}"
            + (f", {item['faculty']}" if item.get("faculty") else "")
            + ")"
            for item in facts["programs"]
        ) or "  -"
        lokasi = _lokasi(facts.get("city"), facts.get("country"))
        return (
            f"**{facts['name']}**\n"
            f"Lokasi: {lokasi} | Peringkat: {facts['ranking'] or '-'}\n\n"
            f"{facts['profile']}\n\n"
            f"Persyaratan masuk:\n{syarat}\n\n"
            f"Program studi:\n{prodi}\n\n"
            f"Situs: {facts['website'] or '-'}"
        )

    if action == "program":
        kurikulum = []
        for semester, daftar in facts["kurikulum"].items():
            mata_kuliah = ", ".join(item["name"] for item in daftar)
            kurikulum.append(f"  Semester {semester}: {mata_kuliah}")
        karier = "\n".join(_format_karier(item) for item in facts["careers"]) or "  -"
        kompetensi = ", ".join(facts["kompetensi_lulusan"]) or "-"
        blok_kurikulum = "\n".join(kurikulum) or "  -"

        return (
            f"**{facts['name']}** — {facts['university']} ({facts['degree']})\n"
            f"Akreditasi: {facts['accreditation'] or '-'} | Total mata kuliah: "
            f"{facts['total_mata_kuliah']}\n\n"
            f"{facts['description']}\n\n"
            f"Kompetensi lulusan: {kompetensi}\n\n"
            f"Kurikulum:\n{blok_kurikulum}\n\nProspek karier:\n{karier}"
        )

    if action == "careers":
        karier = "\n".join(_format_karier(item) for item in facts["careers"]) or "  -"
        tempat = facts.get("university") or ", ".join(facts.get("universities") or []) or "-"
        return (
            f"**Prospek karier {facts['name']}** ({tempat}):\n{karier}\n\n"
            f"Kompetensi pendukung: {', '.join(facts['kompetensi']) or '-'}"
        )

    if action == "candidates":
        items = facts.get("items") or []
        if not items:
            return (
                f"Tidak ada kandidat kampus berstatus **{facts.get('status')}**. "
                'Coba jalankan pencarian online, misalnya `"cari kampus MIT prodi Computer Science"`.'
            )
        baris = [
            f"**Kandidat kampus** (status: {facts.get('status')}, tampil {len(items)}, "
            f"pending: {facts.get('pending_count', 0)})",
            "",
        ]
        for item in items:
            lokasi = _lokasi(item.get("city"), item.get("country"))
            prodi_list = item.get("programs") or []
            contoh_prodi = ", ".join(
                p.get("name") for p in prodi_list[:3] if isinstance(p, dict) and p.get("name")
            )
            info_prodi = f"{len(prodi_list)} prodi" + (f" ({contoh_prodi})" if contoh_prodi else "")
            baris.append(
                f"- `{item['id']}` **{item['name']}** — {lokasi} · {info_prodi} · "
                f"status: {item.get('status')}"
            )
        baris.append("")
        baris.append(
            'Ketik misalnya `"setujui kandidat kampus camp-xxxxxxxx"` atau '
            '`"tolak kandidat kampus camp-xxxxxxxx"`.'
        )
        return "\n".join(baris)

    if action == "candidate_approved":
        item = facts.get("university") or {}
        lokasi = _lokasi(item.get("city"), item.get("country"))
        return (
            f"✅ Kandidat `{facts.get('candidate_id')}` (**{item.get('name')}**, {lokasi}) "
            f"berhasil disetujui dan masuk ke katalog kampus ({item.get('program_count', 0)} prodi)."
        )

    if action == "candidate_rejected":
        return (
            f"❌ Kandidat kampus `{facts.get('candidate_id')}` (**{facts.get('name')}**) "
            "berhasil ditolak."
        )

    if action in {"campus_online", "no_input", "no_search", "no_llm"}:
        return campus_web.render(facts)

    return str(facts)


# ═══════════════════════════════════════════════════════════════════
# Deteksi intent + daftar tool
# ═══════════════════════════════════════════════════════════════════
def _sebut_prodi_atau_kampus(query: str) -> bool:
    kunci = normalize(query)
    if any(normalize(prodi.name) in kunci for prodi in repo.list_programs()):
        return True
    return _cari_kampus(query) is not None


def detect_intent(query: str) -> ToolCall | None:
    text = normalize(query)
    batas = batas_diminta(query)
    negara = _ekstrak_negara(text)

    # 1. Pengelolaan kandidat kampus (prioritas di atas catch-all "kampus"/"universitas").
    if re.search(r"\b(setujui|approve|terima|acc)\b", text) and (
        _RE_CAMP_ID.search(query)
        or any(
            k in text
            for k in (
                "kandidat kampus",
                "kandidat universitas",
                "setujui kampus",
                "approve kampus",
                "setujui universitas",
                "approve universitas",
            )
        )
    ):
        return ToolCall(
            name="approve_campus_candidate",
            arguments={"candidate_id": _bersihkan_target_kandidat(query)},
        )

    if re.search(r"\b(tolak|reject|batalkan)\b", text) and (
        _RE_CAMP_ID.search(query)
        or any(
            k in text
            for k in (
                "kandidat kampus",
                "kandidat universitas",
                "tolak kampus",
                "reject kampus",
                "tolak universitas",
                "reject universitas",
            )
        )
    ):
        return ToolCall(
            name="reject_campus_candidate",
            arguments={"candidate_id": _bersihkan_target_kandidat(query)},
        )

    if any(
        kata in text
        for kata in (
            "kandidat kampus",
            "daftar kandidat kampus",
            "tinjau kandidat kampus",
            "cek kandidat kampus",
            "list kandidat kampus",
            "lihat kandidat kampus",
            "kandidat universitas",
            "pending kampus",
        )
    ):
        status = "pending"
        if any(k in text for k in ("disetujui", "approved")):
            status = "approved"
        elif any(k in text for k in ("ditolak", "rejected")):
            status = "rejected"
        elif any(k in text for k in ("semua", "all")):
            status = "semua"
        return ToolCall(
            name="list_campus_candidates",
            arguments={"status": status, "limit": batas if batas is not None else 20},
        )

    # 2. Pencarian kampus online.
    if any(
        kata in text
        for kata in (
            "cari kampus",
            "carikan kampus",
            "cari universitas",
            "carikan universitas",
            "kampus di luar katalog",
            "belum ada di katalog",
            "cari prodi di internet",
            "carikan prodi di internet",
        )
    ):
        return ToolCall(
            name="cari_kampus_online",
            arguments=_ekstrak_argumen_cari_online(query),
        )

    # 3. Prospek karier.
    if any(
        kata in text
        for kata in ("prospek", "karier", "karir", "gaji", "kerja apa", "bidang kerja")
    ):
        if _sebut_prodi_atau_kampus(query):
            return ToolCall(name="career_prospects", arguments={"name": query})
        return ToolCall(name="career_prospects", arguments={})

    # 4. Prodi sesuai profil.
    if any(
        kata in text
        for kata in (
            "prodi saya",
            "program studi saya",
            "jurusan saya",
            "prodi yang cocok",
            "kampus mana",
            "prodi apa",
            "jurusan apa",
            "cocok untuk jurusan",
            "sesuai jurusan",
        )
    ):
        return ToolCall(name="programs_for_profile", arguments={})

    # 5. Kurikulum / mata kuliah.
    if any(
        kata in text
        for kata in ("kurikulum", "mata kuliah", "matkul", "kompetensi", "semester")
    ):
        if _sebut_prodi_atau_kampus(query):
            return ToolCall(name="program_detail", arguments={"name": query})
        return ToolCall(name="program_detail", arguments={})

    # 6. Detail kampus (syarat masuk, profil, ranking, akreditasi kampus).
    if any(
        kata in text
        for kata in (
            "syarat masuk",
            "admission",
            "persyaratan masuk",
            "profil kampus",
            "profil universitas",
            "detail kampus",
            "detail universitas",
            "info kampus",
            "info universitas",
            "peringkat",
            "ranking",
            "akreditasi",
        )
    ):
        if any(k in text for k in ("prodi", "program studi", "jurusan")) and _sebut_prodi_atau_kampus(query):
            return ToolCall(name="program_detail", arguments={"name": query})
        return ToolCall(
            name="university_detail",
            arguments={"name": _bersihkan_nama_kampus(query)},
        )

    # 7. Daftar kampus (dengan filter negara opsional).
    if any(kata in text for kata in ("universitas", "kampus", "katalog kampus")):
        if (
            not any(k in text for k in ("daftar", "list", "semua", "katalog", "apa saja"))
            and _cari_kampus(query) is not None
        ):
            return ToolCall(
                name="university_detail",
                arguments={"name": _bersihkan_nama_kampus(query)},
            )
        args: dict[str, Any] = {}
        if negara:
            args["country"] = negara
        return ToolCall(name="list_universities", arguments=args)

    # 8. Program studi / jurusan.
    if any(kata in text for kata in ("program studi", "prodi", "jurusan")):
        if _sebut_prodi_atau_kampus(query):
            return ToolCall(name="program_detail", arguments={"name": query})
        return ToolCall(name="programs_for_profile", arguments={})

    return None


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="programs_for_profile",
        description=(
            "Cari program studi di semua kampus yang sesuai dengan jurusan "
            "mahasiswa di profil (tanpa perlu menyebut nama prodi)."
        ),
        parameters=object_schema(
            {
                "student_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            }
        ),
        handler=programs_for_profile,
    ),
    Tool(
        name="list_universities",
        description="Daftar universitas di katalog beserta program studinya.",
        parameters=object_schema(
            {"country": {"type": "string", "description": "Filter negara (opsional)"}}
        ),
        handler=list_universities,
    ),
    Tool(
        name="university_detail",
        description=(
            "Profil universitas: lokasi, peringkat, persyaratan penerimaan, dan "
            "daftar program studi."
        ),
        parameters=object_schema(
            {"name": {"type": "string", "description": "Nama atau id universitas"}},
            required=["name"],
        ),
        handler=university_detail,
    ),
    Tool(
        name="program_detail",
        description=(
            "Detail program studi: struktur kurikulum per semester, mata kuliah, "
            "kompetensi lulusan, dan prospek karier."
        ),
        parameters=object_schema(
            {
                "name": {
                    "type": "string",
                    "description": "Nama program studi (kosongkan untuk memakai jurusan profil)",
                },
                "student_id": {"type": "string"},
            }
        ),
        handler=program_detail,
    ),
    Tool(
        name="cari_kampus_online",
        description=(
            "Cari kampus/program studi di INTERNET (Tavily) ketika katalog belum punya "
            "datanya: persyaratan masuk, daftar prodi, kurikulum, mata kuliah, dan "
            "prospek karier. Hasil disimpan sebagai kandidat untuk disetujui pengguna."
        ),
        parameters=object_schema(
            {
                "nama_kampus": {"type": "string"},
                "prodi": {"type": "string"},
                "jenjang": {"type": "string", "enum": ["S1", "S2", "S3"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 3},
                "student_id": {"type": "string"},
            }
        ),
        handler=_cari_kampus_online,
    ),
    Tool(
        name="list_campus_candidates",
        description=(
            "Daftar kandidat kampus hasil pencarian online (pending/approved/rejected/semua) "
            "untuk ditinjau sebelum masuk katalog resmi."
        ),
        parameters=object_schema(
            {
                "status": {
                    "type": "string",
                    "enum": ["pending", "approved", "rejected", "semua"],
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            }
        ),
        handler=list_campus_candidates,
    ),
    Tool(
        name="approve_campus_candidate",
        description=(
            "Setujui satu kandidat kampus berdasarkan ID (`camp-...`) atau nama/singkatan "
            "unik agar dimasukkan ke katalog universitas."
        ),
        parameters=object_schema(
            {"candidate_id": {"type": "string", "description": "ID camp-... atau nama kampus"}},
            required=["candidate_id"],
        ),
        handler=approve_campus_candidate,
    ),
    Tool(
        name="reject_campus_candidate",
        description=(
            "Tolak satu kandidat kampus berdasarkan ID (`camp-...`) atau nama/singkatan unik."
        ),
        parameters=object_schema(
            {"candidate_id": {"type": "string", "description": "ID camp-... atau nama kampus"}},
            required=["candidate_id"],
        ),
        handler=reject_campus_candidate,
    ),
    Tool(
        name="career_prospects",
        description="Prospek karier dan bidang pekerjaan dari sebuah program studi.",
        parameters=object_schema(
            {
                "name": {
                    "type": "string",
                    "description": "Nama program studi (kosongkan untuk memakai jurusan profil)",
                },
                "student_id": {"type": "string"},
            }
        ),
        handler=career_prospects,
    ),
)