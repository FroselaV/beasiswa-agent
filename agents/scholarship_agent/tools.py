"""Tool Agent 2 — Rekomendasi Beasiswa.

Alur: ambil profil -> ambil katalog -> hitung skor (content-based filtering +
weighted scoring) -> urutkan -> simpan run agar hasil bisa direproduksi.
Dilengkapi sinkronisasi katalog dan peninjauan kandidat berbasis prompt.
"""

from __future__ import annotations

import inspect
import re
from typing import Any
from urllib.parse import quote_plus, urlparse

from agents.scholarship_agent.scoring import rank_scholarships, score_scholarship
from backend.db import repositories as repo
from shared.exceptions import NotFoundError
from shared.schemas import MatchResult, Scholarship, StudentProfile
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import (
    batas_diminta,
    days_until,
    kata_pencarian,
    normalize,
    rupiah,
)

BULAN = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)

_RE_CAND_ID = re.compile(r"\b(cand-[a-z0-9]+)\b", re.IGNORECASE)
_RE_DEGREE = re.compile(r"\b(d3|d4|s1|s2|s3)\b", re.IGNORECASE)
_KATA_HAPUS_NAMA = (
    "persyaratan", "syarat", "detail", "informasi", "info", "jelaskan",
    "tentang", "beasiswa", "daftar", "mendaftar", "untuk", "dari",
    "apa", "saja", "dong", "ya", "tolong", "cek", "lihat", "tampilkan", "kasih",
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
    "eropa": ("eropa", "europe"),
}


def _profil(student_id: str | None = None) -> StudentProfile:
    profil = repo.get_student(student_id)
    if profil is None:
        raise NotFoundError(
            "Profil mahasiswa belum ada, jadi rekomendasi belum bisa dihitung. "
            "Isi profil dulu di tab Profil (IPK, jurusan, jenjang, negara tujuan)."
        )
    return profil


def _tanggal(nilai: str | None) -> str:
    """Ubah 2027-05-31 menjadi 31 Mei 2027 agar enak dibaca."""
    if not nilai:
        return "-"
    teks = str(nilai)[:10]
    try:
        tahun, bulan, hari = teks.split("-")
        return f"{int(hari)} {BULAN[int(bulan) - 1]} {tahun}"
    except (ValueError, IndexError):
        return teks


def _label_sisa_hari(sisa: int | None) -> str:
    if sisa is None:
        return ""
    if sisa < 0:
        return " (sudah ditutup)"
    if sisa == 0:
        return " (hari ini)"
    return f" ({sisa} hari)"


def _cari_beasiswa(kata: str) -> Scholarship | None:
    katalog = repo.list_scholarships()
    kunci = normalize(kata)
    if not kunci:
        return None

    for item in katalog:
        if item.id == kata.strip() or normalize(item.name) == kunci:
            return item
    for item in katalog:
        if kunci in normalize(item.name):
            return item

    # Pencocokan longgar: pakai kata bermakna saja, supaya "Beasiswa Bulan"
    # tidak cocok hanya karena sama-sama mengandung kata "beasiswa".
    kata_kunci = set(kata_pencarian(kata))
    if not kata_kunci:
        return None

    terbaik: tuple[int, Scholarship] | None = None
    for item in katalog:
        cocok = len(kata_kunci & set(kata_pencarian(item.name)))
        if cocok and (terbaik is None or cocok > terbaik[0]):
            terbaik = (cocok, item)
    return terbaik[1] if terbaik else None


def _cari_url_pendaftaran(beasiswa: Scholarship) -> str | None:
    """Tautan pencarian khusus domain resmi, untuk beasiswa tanpa apply_url."""
    domain = urlparse(beasiswa.source_url or "").netloc
    if not domain:
        return None
    kueri = f"site:{domain} pendaftaran beasiswa {beasiswa.name}"
    return f"https://www.google.com/search?q={quote_plus(kueri)}"


def _ringkas_beasiswa(beasiswa: Scholarship) -> dict[str, Any]:
    return {
        "id": beasiswa.id,
        "name": beasiswa.name,
        "provider": beasiswa.provider,
        "country": beasiswa.country,
        "degree_levels": beasiswa.degree_levels,
        "fields": beasiswa.fields,
        "min_gpa": beasiswa.min_gpa,
        "deadline": beasiswa.deadline,
        "sisa_hari": days_until(beasiswa.deadline),
        "funding": beasiswa.funding,
        "funding_amount": beasiswa.funding_amount,
        "language_requirement": beasiswa.language_requirement,
        "source_url": beasiswa.source_url,
        "apply_url": beasiswa.apply_url,
        "cari_pendaftaran_url": _cari_url_pendaftaran(beasiswa),
        "benefits": beasiswa.benefits,
        "requirements": beasiswa.requirements,
    }


def _ringkas_match(match: MatchResult) -> dict[str, Any]:
    return {
        **_ringkas_beasiswa(match.scholarship),
        "score": match.score,
        "breakdown": match.breakdown,
        "reasons": match.reasons,
        "gaps": match.gaps,
    }


def _resolve_candidate(target: str) -> tuple[dict[str, Any] | None, str | None]:
    raw = (target or "").strip()
    if not raw:
        return None, "Sebutkan ID kandidat (contoh: `cand-1234abcd`) atau nama beasiswanya."

    match_id = _RE_CAND_ID.search(raw)
    if match_id:
        cid = match_id.group(1).lower()
        kandidat = repo.get_candidate(cid)
        if kandidat is not None:
            return kandidat, None
        return None, f"Kandidat `{cid}` tidak ditemukan."

    kunci = normalize(raw)
    kata_kunci = set(kata_pencarian(raw))
    pending = repo.list_candidates(status="pending", limit=200)

    persis = [item for item in pending if normalize(item.get("name") or "") == kunci]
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
        return None, f"Ada beberapa kandidat yang cocok: {daftar}. Sebutkan ID-nya (`cand-...`)."

    return None, (
        f"Kandidat pending '{raw}' tidak ditemukan. "
        'Cek daftar lewat perintah "daftar kandidat beasiswa".'
    )


def _bersihkan_nama_beasiswa(query: str) -> str:
    teks = normalize(query)
    for kata in _KATA_HAPUS_NAMA:
        teks = re.sub(rf"\b{re.escape(kata)}\b", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip()
    return teks or query.strip()


def _bersihkan_target_kandidat(query: str) -> str:
    match_id = _RE_CAND_ID.search(query)
    if match_id:
        return match_id.group(1).lower()
    teks = normalize(query)
    for kata in ("setujui", "approve", "terima", "acc", "tolak", "reject", "batalkan", "kandidat", "beasiswa", "dong", "ya", "tolong"):
        teks = re.sub(rf"\b{re.escape(kata)}\b", " ", teks)
    return re.sub(r"\s+", " ", teks).strip()


def _ekstrak_negara(text: str) -> str | None:
    """Cari nama negara dari katalog atau alias umum tanpa salah tangkap 'bahasa inggris'."""
    try:
        negara_katalog = sorted(
            {item.country for item in repo.list_scholarships() if item.country},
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


def _ekstrak_jenjang(query: str) -> str | None:
    cocok = _RE_DEGREE.search(query)
    return cocok.group(1).upper() if cocok else None


# ═══════════════════════════════════════════════════════════════════
# Tool
# ═══════════════════════════════════════════════════════════════════
async def recommend_scholarships(
    limit: int | None = 10,
    country: str | None = None,
    degree: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Rekomendasi beasiswa terurut berdasarkan kecocokan dengan profil.

    `limit=None` (atau 0) berarti tampilkan SEMUA beasiswa yang cocok.
    """
    from agents.scholarship_agent.sync import pastikan_segar, ringkas_sinkron

    info_sinkron = await pastikan_segar()
    profil = _profil(student_id)

    degree_norm = degree.strip().upper() if degree else None
    country_norm = country.strip() if country else None

    katalog = repo.list_scholarships(degree=degree_norm, country=country_norm)
    if not katalog:
        return {"action": "empty", "count": 0, "matches": [], "profile": profil.model_dump()}

    terbuka: list[Scholarship] = []
    ditutup = 0
    for item in katalog:
        sisa = days_until(item.deadline)
        if sisa is not None and sisa < 0:
            ditutup += 1
            continue
        terbuka.append(item)

    batas = None if limit in (None, 0) else max(1, int(limit))
    matches = rank_scholarships(profil, terbuka, limit=batas)
    run_id = (
        repo.save_recommendation_run(profil.id, matches, profile=profil)
        if matches
        else None
    )

    return {
        "action": "recommended",
        "run_id": run_id,
        "count": len(matches),
        "ditutup": ditutup,
        "total_katalog": len(katalog),
        "matches": [_ringkas_match(item) for item in matches],
        "profile": profil.model_dump(),
        "sinkron": info_sinkron,
        "sinkron_teks": ringkas_sinkron(info_sinkron),
    }


async def scholarship_detail(name: str, student_id: str | None = None) -> dict[str, Any]:
    """Detail satu beasiswa: syarat, manfaat, deadline, dan alasan skor."""
    beasiswa = _cari_beasiswa(name)
    if beasiswa is None:
        return {
            "action": "not_found",
            "error": f"Beasiswa '{name}' tidak ada di katalog. Coba sebut kata kunci lain.",
        }

    profil = repo.get_student(student_id)
    ringkas = (
        _ringkas_match(score_scholarship(profil, beasiswa))
        if profil
        else {
            **_ringkas_beasiswa(beasiswa),
            "score": None,
            "breakdown": {},
            "reasons": [],
            "gaps": [],
        }
    )

    return {
        "action": "detail",
        **ringkas,
        "scholarship": beasiswa.model_dump(),
    }


async def scholarship_deadlines(
    limit: int = 5,
    country: str | None = None,
    degree: str | None = None,
) -> dict[str, Any]:
    """Beasiswa dengan deadline terdekat yang belum ditutup."""
    degree_norm = degree.strip().upper() if degree else None
    country_norm = country.strip() if country else None
    katalog = repo.list_scholarships(degree=degree_norm, country=country_norm)
    berjalan = [
        item
        for item in katalog
        if (days_until(item.deadline) is None or days_until(item.deadline) >= 0)
    ]
    berjalan.sort(
        key=lambda item: (days_until(item.deadline) is None, days_until(item.deadline) or 0)
    )

    batas = max(1, min(int(limit or 5), 50))
    hasil = [
        {
            "id": item.id,
            "name": item.name,
            "country": item.country,
            "deadline": item.deadline,
            "sisa_hari": days_until(item.deadline),
            "min_gpa": item.min_gpa,
        }
        for item in berjalan[:batas]
    ]
    return {"action": "deadlines", "count": len(hasil), "items": hasil}


async def catalog_summary() -> dict[str, Any]:
    """Klasifikasi katalog: per negara, jenjang, bidang, dan rentang dana."""
    katalog = repo.list_scholarships()
    if not katalog:
        return {"action": "empty", "total": 0}

    per_negara: dict[str, int] = {}
    per_jenjang: dict[str, int] = {}
    per_bidang: dict[str, int] = {}

    for item in katalog:
        per_negara[item.country] = per_negara.get(item.country, 0) + 1
        for jenjang in item.degree_levels:
            per_jenjang[jenjang] = per_jenjang.get(jenjang, 0) + 1
        for bidang in item.fields:
            per_bidang[bidang] = per_bidang.get(bidang, 0) + 1

    dana = [item.funding_amount for item in katalog if item.funding_amount]
    terdekat = sorted(
        (item for item in katalog if item.deadline and (days_until(item.deadline) or -1) >= 0),
        key=lambda item: days_until(item.deadline) or 0,
    )[:3]

    return {
        "action": "summary",
        "total": len(katalog),
        "per_negara": dict(sorted(per_negara.items(), key=lambda kv: -kv[1])),
        "per_jenjang": dict(sorted(per_jenjang.items(), key=lambda kv: -kv[1])),
        "per_bidang": dict(sorted(per_bidang.items(), key=lambda kv: -kv[1])),
        "dana_tertinggi": rupiah(max(dana)) if dana else "-",
        "dana_rata_rata": rupiah(sum(dana) / len(dana)) if dana else "-",
        "deadline_terdekat": [
            {"name": item.name, "deadline": item.deadline, "sisa_hari": days_until(item.deadline)}
            for item in terdekat
        ],
    }


async def sync_scholarships(force: bool = True) -> dict[str, Any]:
    """Jalankan sinkronisasi katalog beasiswa dari sumber web."""
    from agents.scholarship_agent import sync as _sync

    fungsi = getattr(_sync, "sync_scholarships", None) or getattr(_sync, "run_sync", None)
    try:
        if callable(fungsi):
            sig = inspect.signature(fungsi)
            hasil = fungsi(trigger="assistant") if "trigger" in sig.parameters else fungsi()
        else:
            sig = inspect.signature(_sync.pastikan_segar)
            hasil = (
                _sync.pastikan_segar(force=force)
                if "force" in sig.parameters
                else _sync.pastikan_segar()
            )

        if inspect.isawaitable(hasil):
            hasil = await hasil
    except Exception as exc:  # noqa: BLE001 - error jaringan tidak boleh menjatuhkan agent
        return {"action": "error", "error": str(exc)}

    if isinstance(hasil, dict):
        return {
            "action": "synced",
            "sinkron": hasil,
            "sinkron_teks": _sync.ringkas_sinkron(hasil),
        }
    return {
        "action": "synced",
        "sinkron": {"result": str(hasil)},
        "sinkron_teks": "",
    }


async def list_scholarship_candidates(
    status: str = "pending",
    limit: int = 20,
) -> dict[str, Any]:
    """Daftar kandidat beasiswa hasil sinkronisasi untuk ditinjau."""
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
    items = repo.list_candidates(
        status=filter_status,
        limit=max(1, min(int(limit or 20), 50)),
    )
    return {
        "action": "candidates",
        "status": filter_status or "semua",
        "count": len(items),
        "pending_count": repo.count_candidates("pending"),
        "items": items,
    }


async def approve_scholarship_candidate(candidate_id: str) -> dict[str, Any]:
    """Setujui kandidat beasiswa (ID `cand-...` atau nama unik) ke katalog resmi."""
    kandidat, error = _resolve_candidate(candidate_id)
    if error or kandidat is None:
        return {"action": "candidate_error", "error": error or "Kandidat tidak ditemukan."}

    cid = kandidat["id"]
    if kandidat.get("status") != "pending":
        return {
            "action": "candidate_error",
            "error": (
                f"Kandidat `{cid}` ({kandidat.get('name')}) sudah diproses "
                f"(status: {kandidat.get('status')})."
            ),
        }

    hasil = repo.approve_candidate(cid)
    if hasil is None:
        return {
            "action": "candidate_error",
            "error": f"Kandidat `{cid}` gagal disetujui.",
        }

    return {
        "action": "candidate_approved",
        "candidate_id": cid,
        "scholarship": hasil.model_dump(),
    }


async def reject_scholarship_candidate(candidate_id: str) -> dict[str, Any]:
    """Tolak kandidat beasiswa (ID `cand-...` atau nama unik)."""
    kandidat, error = _resolve_candidate(candidate_id)
    if error or kandidat is None:
        return {"action": "candidate_error", "error": error or "Kandidat tidak ditemukan."}

    cid = kandidat["id"]
    if kandidat.get("status") != "pending":
        return {
            "action": "candidate_error",
            "error": (
                f"Kandidat `{cid}` ({kandidat.get('name')}) sudah diproses "
                f"(status: {kandidat.get('status')})."
            ),
        }

    if not repo.reject_candidate(cid):
        return {
            "action": "candidate_error",
            "error": f"Kandidat `{cid}` gagal ditolak.",
        }

    return {
        "action": "candidate_rejected",
        "candidate_id": cid,
        "name": kandidat.get("name"),
    }


# ═══════════════════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════════════════
def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action == "error":
        return f"Maaf, proses beasiswa gagal: {facts.get('error')}"

    if action in {"not_found", "candidate_error"}:
        return facts.get("error", "Data beasiswa tidak ditemukan.")

    if action == "empty":
        return (
            "Tidak ada beasiswa yang cocok dengan filter tersebut. "
            "Coba longgarkan negara atau jenjang."
        )

    if action == "recommended":
        if not facts.get("matches"):
            return (
                "Belum ada beasiswa yang bisa saya rekomendasikan dari katalog saat ini. "
                "Coba periksa kembali IPK/jenjang di profil."
            )

        profil = facts.get("profile") or {}
        baris = [
            f"**Rekomendasi untuk** {profil.get('name')} · "
            f"{profil.get('major') or '-'} · {profil.get('degree')} · "
            f"IPK {profil.get('gpa')}",
            "",
        ]
        for index, item in enumerate(facts["matches"], start=1):
            alasan = "; ".join(item["reasons"][:2]) or "-"
            celah = "; ".join(item["gaps"][:2])
            baris.append(f"{index}. **{item['name']}** — skor {item['score']}/100")
            baris.append(f"   {item['provider']} · {item['country']}")
            baris.append(f"   Manfaat: {item['funding']}")
            baris.append(
                f"   Deadline: {_tanggal(item.get('deadline'))}"
                f"{_label_sisa_hari(item.get('sisa_hari'))}"
            )
            tautan = item.get("apply_url") or item.get("cari_pendaftaran_url")
            if tautan:
                label = "Pendaftaran" if item.get("apply_url") else "Cari pendaftaran"
                baris.append(f"   {label}: [buka halaman]({tautan})")
            baris.append(f"   Alasan: {alasan}")
            if celah:
                baris.append(f"   Catatan: {celah}")
            baris.append("")

        if facts.get("ditutup"):
            baris.append(f"({facts['ditutup']} beasiswa dilewati karena pendaftaran sudah ditutup)")
        if facts.get("sinkron_teks"):
            baris.append("")
            baris.append(facts["sinkron_teks"])
        return "\n".join(baris).strip()

    if action == "detail":
        syarat = "\n".join(f"  - {item}" for item in facts.get("requirements", [])) or "  -"
        manfaat = "\n".join(f"  - {item}" for item in facts.get("benefits", [])) or "  -"
        celah = "\n".join(f"  - {item}" for item in facts.get("gaps", [])) or "  (tidak ada)"
        skor_teks = f"{facts['score']}/100" if facts.get("score") is not None else "-"
        tautan = facts.get("apply_url") or facts.get("cari_pendaftaran_url")
        baris_tautan = (
            f"Pendaftaran: [buka halaman]({tautan})\n" if tautan else ""
        )
        return (
            f"**{facts['name']}** — skor {skor_teks}\n\n"
            f"Penyedia : {facts.get('provider') or '-'}\n"
            f"Negara   : {facts.get('country') or '-'}\n"
            f"Jenjang  : {', '.join(facts.get('degree_levels') or []) or '-'}\n"
            f"Deadline : {_tanggal(facts.get('deadline'))}{_label_sisa_hari(facts.get('sisa_hari'))}\n"
            f"Dana     : {facts.get('funding') or '-'}\n"
            f"{baris_tautan}\n"
            f"Persyaratan:\n{syarat}\n\n"
            f"Manfaat:\n{manfaat}\n\n"
            f"Yang perlu kamu lengkapi:\n{celah}"
        )

    if action == "deadlines":
        if not facts.get("items"):
            return "Belum ada beasiswa aktif dengan filter tersebut."
        baris = ["**Deadline terdekat:**"]
        for item in facts["items"]:
            baris.append(
                f"- {_tanggal(item.get('deadline'))}{_label_sisa_hari(item.get('sisa_hari'))}: "
                f"{item['name']} [{item['country']}] min IPK {item['min_gpa']}"
            )
        return "\n".join(baris)

    if action == "summary":
        negara = ", ".join(f"{k} ({v})" for k, v in facts["per_negara"].items())
        jenjang = ", ".join(f"{k} ({v})" for k, v in facts["per_jenjang"].items())
        bidang = ", ".join(f"{k} ({v})" for k, v in facts["per_bidang"].items())
        terdekat = "\n".join(
            f"  - {item['name']}: {_tanggal(item['deadline'])}{_label_sisa_hari(item.get('sisa_hari'))}"
            for item in facts["deadline_terdekat"]
        )
        return (
            f"Katalog berisi {facts['total']} beasiswa.\n\n"
            f"Per negara : {negara}\n"
            f"Per jenjang: {jenjang}\n"
            f"Per bidang : {bidang}\n"
            f"Dana tertinggi: {facts['dana_tertinggi']} | rata-rata: {facts['dana_rata_rata']}\n\n"
            f"Deadline terdekat:\n{terdekat}"
        )

    if action == "synced":
        teks = facts.get("sinkron_teks") or "Sinkronisasi katalog beasiswa selesai dijalankan."
        pending = repo.count_candidates("pending")
        return f"{teks}\n\nKandidat menunggu peninjauan saat ini: **{pending}**."

    if action == "candidates":
        items = facts.get("items") or []
        if not items:
            return (
                f"Tidak ada kandidat beasiswa berstatus **{facts.get('status')}**. "
                "Jalankan sinkronisasi jika ingin mencari kandidat baru."
            )
        baris = [
            f"**Kandidat beasiswa** (status: {facts.get('status')}, tampil {len(items)}, "
            f"pending: {facts.get('pending_count', 0)})",
            "",
        ]
        for item in items:
            jenjang = ", ".join(item.get("degree_levels") or []) or "-"
            baris.append(
                f"- `{item['id']}` **{item['name']}** — {item.get('provider') or '-'} "
                f"({item.get('country') or '-'} · {jenjang} · status: {item.get('status')})"
            )
        baris.append("")
        baris.append(
            'Ketik misalnya `"setujui kandidat cand-xxxxxxxx"` atau '
            '`"tolak kandidat cand-xxxxxxxx"`.'
        )
        return "\n".join(baris)

    if action == "candidate_approved":
        item = facts.get("scholarship") or {}
        return (
            f"✅ Kandidat `{facts.get('candidate_id')}` (**{item.get('name')}**) "
            "berhasil disetujui dan masuk ke katalog beasiswa."
        )

    if action == "candidate_rejected":
        return (
            f"❌ Kandidat `{facts.get('candidate_id')}` (**{facts.get('name')}**) "
            "berhasil ditolak."
        )

    return str(facts)


# ═══════════════════════════════════════════════════════════════════
# Deteksi intent + daftar tool
# ═══════════════════════════════════════════════════════════════════
def detect_intent(query: str) -> ToolCall | None:
    text = normalize(query)
    batas = batas_diminta(query)
    negara = _ekstrak_negara(text)
    jenjang = _ekstrak_jenjang(query)

    # 1. Pengelolaan kandidat & sinkronisasi katalog (prioritas di atas catch-all "beasiswa")
    if re.search(r"\b(setujui|approve|terima|acc)\b", text) and (
        "kandidat" in text
        or _RE_CAND_ID.search(query)
        or "setujui beasiswa" in text
        or "approve beasiswa" in text
    ):
        target = _bersihkan_target_kandidat(query)
        return ToolCall(
            name="approve_scholarship_candidate",
            arguments={"candidate_id": target},
        )

    if re.search(r"\b(tolak|reject|batalkan)\b", text) and (
        "kandidat" in text
        or _RE_CAND_ID.search(query)
        or "tolak beasiswa" in text
        or "reject beasiswa" in text
    ):
        target = _bersihkan_target_kandidat(query)
        return ToolCall(
            name="reject_scholarship_candidate",
            arguments={"candidate_id": target},
        )

    if (
        any(
            kata in text
            for kata in (
                "kandidat beasiswa",
                "daftar kandidat",
                "tinjau kandidat",
                "cek kandidat",
                "list kandidat",
                "lihat kandidat",
                "kandidat pending",
                "pending beasiswa",
            )
        )
        or text == "kandidat"
    ):
        status = "pending"
        if any(k in text for k in ("disetujui", "approved")):
            status = "approved"
        elif any(k in text for k in ("ditolak", "rejected")):
            status = "rejected"
        elif any(k in text for k in ("semua", "all")):
            status = "semua"
        return ToolCall(
            name="list_scholarship_candidates",
            arguments={"status": status, "limit": batas if batas is not None else 20},
        )

    if any(
        kata in text
        for kata in (
            "sinkron",
            "sync",
            "perbarui katalog",
            "update katalog",
            "refresh katalog",
            "perbarui beasiswa",
            "update beasiswa",
            "cari beasiswa baru",
            "cek sumber beasiswa",
        )
    ):
        return ToolCall(name="sync_scholarships", arguments={"force": True})

    # 2. Deadline, ringkasan katalog, detail
    if any(kata in text for kata in ("deadline", "batas waktu", "tutup kapan", "kapan ditutup")):
        args: dict[str, Any] = {"limit": batas if batas is not None else 5}
        if negara:
            args["country"] = negara
        if jenjang:
            args["degree"] = jenjang
        return ToolCall(name="scholarship_deadlines", arguments=args)

    if any(kata in text for kata in ("kategori", "klasifikasi", "ringkasan katalog", "statistik")):
        return ToolCall(name="catalog_summary", arguments={})

    if any(kata in text for kata in ("syarat", "detail", "persyaratan")):
        return ToolCall(
            name="scholarship_detail",
            arguments={"name": _bersihkan_nama_beasiswa(query)},
        )

    # 3. Rekomendasi beasiswa
    filter_opsional: dict[str, Any] = {}
    if negara:
        filter_opsional["country"] = negara
    if jenjang:
        filter_opsional["degree"] = jenjang

    if any(kata in text for kata in ("semua beasiswa", "seluruh beasiswa", "daftar lengkap")):
        return ToolCall(
            name="recommend_scholarships",
            arguments={"limit": 0 if batas is None else batas, **filter_opsional},
        )

    if any(
        kata in text
        for kata in (
            "rekomendasi",
            "cocok",
            "carikan",
            "beasiswa apa",
            "beasiswa untuk",
            "peluang beasiswa",
            "daftar beasiswa",
        )
    ):
        return ToolCall(
            name="recommend_scholarships",
            arguments={"limit": batas if batas is not None else 10, **filter_opsional},
        )

    if "beasiswa" in text:
        return ToolCall(
            name="recommend_scholarships",
            arguments={"limit": batas if batas is not None else 5, **filter_opsional},
        )

    return None


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="recommend_scholarships",
        description=(
            "Berikan rekomendasi beasiswa terurut berdasarkan tingkat kecocokan "
            "dengan profil mahasiswa (content-based filtering + weighted scoring)."
        ),
        parameters=object_schema(
            {
                "limit": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 50,
                    "description": "0 atau kosong = tampilkan semua",
                },
                "country": {"type": "string", "description": "Filter negara (opsional)"},
                "degree": {"type": "string", "description": "Filter jenjang, mis. S1"},
                "student_id": {"type": "string"},
            }
        ),
        handler=recommend_scholarships,
    ),
    Tool(
        name="scholarship_detail",
        description="Detail satu beasiswa: syarat, manfaat, deadline, dan alasan skor.",
        parameters=object_schema(
            {
                "name": {"type": "string", "description": "Nama atau id beasiswa"},
                "student_id": {"type": "string"},
            },
            required=["name"],
        ),
        handler=scholarship_detail,
    ),
    Tool(
        name="scholarship_deadlines",
        description="Beasiswa dengan deadline terdekat yang masih bisa didaftar.",
        parameters=object_schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "country": {"type": "string", "description": "Filter negara (opsional)"},
                "degree": {"type": "string", "description": "Filter jenjang (opsional)"},
            }
        ),
        handler=scholarship_deadlines,
    ),
    Tool(
        name="catalog_summary",
        description="Ringkasan katalog: jumlah per negara, jenjang, bidang, dan rentang dana.",
        parameters=object_schema({}),
        handler=catalog_summary,
    ),
    Tool(
        name="sync_scholarships",
        description="Sinkronisasi ulang katalog beasiswa dari sumber web.",
        parameters=object_schema(
            {
                "force": {
                    "type": "boolean",
                    "description": "True untuk memaksa pengecekan ulang meski cache masih baru",
                }
            }
        ),
        handler=sync_scholarships,
    ),
    Tool(
        name="list_scholarship_candidates",
        description=(
            "Daftar kandidat beasiswa hasil sinkronisasi (pending/approved/rejected/semua) "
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
        handler=list_scholarship_candidates,
    ),
    Tool(
        name="approve_scholarship_candidate",
        description=(
            "Setujui satu kandidat beasiswa berdasarkan ID (`cand-...`) atau nama unik "
            "agar dipindahkan ke katalog resmi."
        ),
        parameters=object_schema(
            {"candidate_id": {"type": "string", "description": "ID cand-... atau nama kandidat"}},
            required=["candidate_id"],
        ),
        handler=approve_scholarship_candidate,
    ),
    Tool(
        name="reject_scholarship_candidate",
        description="Tolak satu kandidat beasiswa berdasarkan ID (`cand-...`) atau nama unik.",
        parameters=object_schema(
            {"candidate_id": {"type": "string", "description": "ID cand-... atau nama kandidat"}},
            required=["candidate_id"],
        ),
        handler=reject_scholarship_candidate,
    ),
)