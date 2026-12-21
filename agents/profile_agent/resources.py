"""Mencari kursus, pelatihan, sertifikasi, dan lomba di internet sesuai profil.

Tavily dipakai untuk *menemukan* halaman; hasilnya disimpan sebagai sumber
(bukan dimasukkan ke katalog) dan selalu ditampilkan bersama URL aslinya.
Tidak ada validasi otomatis terhadap isi kursus -- karena itu UI memberi label
"hasil pencarian web, periksa sendiri".
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from backend.core.config import get_settings
from backend.db import repositories as repo
from backend.integrations.tavily import TavilyClient, TavilyError
from shared.schemas import StudentProfile
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Penanda jenis sumber berdasarkan judul/URL.
JENIS_PENANDA: dict[str, tuple[str, ...]] = {
    "sertifikasi": ("sertifikasi", "certification", "certified", "bnsp", "sertifikat"),
    "kursus": ("kursus", "course", "kelas", "bootcamp", "dicoding", "coursera", "udemy"),
    "pelatihan": ("pelatihan", "training", "workshop", "webinar", "pelatda"),
    "lomba": ("lomba", "kompetisi", "competition", "hackathon", "olimpiade", "contest"),
    "beasiswa_riset": ("riset", "research", "fellowship", "magang", "internship"),
}


def _jenis(item: dict[str, Any]) -> str:
    teks = normalize(f"{item.get('title', '')} {item.get('url', '')} {item.get('content', '')}")
    for jenis, penanda in JENIS_PENANDA.items():
        if any(kata in teks for kata in penanda):
            return jenis
    return "lainnya"


def _kata_profil(profil: StudentProfile) -> list[str]:
    kata: list[str] = []
    if profil.major:
        kata.append(profil.major)
    kata.extend(profil.field_interest[:2])
    kata.extend(skill.name for skill in profil.skills[:2])
    return [item for item in kata if item]


def _queries_jurusan(profil: StudentProfile) -> list[str]:
    """Query berdasarkan JURUSAN kuliah."""
    tahun = date.today().year
    bidang = profil.major or "bidang studi"
    dasar = _kata_profil(profil)
    keterampilan = dasar[1] if len(dasar) > 1 else bidang

    return [
        f"kursus online bersertifikat {bidang} {tahun}",
        f"pelatihan {keterampilan} bersertifikat untuk mahasiswa",
        f"sertifikasi profesi {bidang} resmi {tahun}",
        f"lomba atau kompetisi {bidang} {tahun} untuk mahasiswa",
    ]


def _queries_minat(pemahaman: dict[str, Any]) -> list[str]:
    """Query berdasarkan MINAT (dari hasil pemahaman makna minat)."""
    tahun = date.today().year
    kata = (pemahaman.get("kata_kunci_pencarian") or [])[:2]
    kueri = [f"kursus {item} bersertifikat" for item in kata]

    for sertifikat in (pemahaman.get("sertifikasi") or [])[:1]:
        kueri.append(f"sertifikasi {sertifikat}")

    if kata:
        kueri.append(f"lomba atau kompetisi {kata[0]} {tahun}")

    return kueri[:3]


async def _cari_grup(
    searcher: TavilyClient,
    queries: list[str],
    *,
    asal: str,
    jurusan: str | None,
    minat: str | None,
    errors: list[str],
) -> list[dict[str, Any]]:
    """Jalankan satu kelompok query dan kembalikan hasil mentahnya."""
    hasil: list[dict[str, Any]] = []

    for query in queries:
        try:
            temuan = await searcher.search(query, max_results=4)
        except TavilyError as exc:
            logger.warning("Pencarian sumber gagal (%s): %s", query, exc.message)
            errors.append(exc.message)
            continue

        for item in temuan:
            hasil.append(
                {
                    "url": item["url"],
                    "title": item.get("title") or item["url"],
                    "snippet": (item.get("content") or "")[:280],
                    "kind": _jenis(item),
                    "jurusan": jurusan,
                    "minat": minat,
                    "asal": asal,
                }
            )

    return hasil


def _dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unik: dict[str, dict[str, Any]] = {}
    for item in items:
        unik.setdefault(item["url"], item)
    return list(unik.values())


async def cari_sumber_pengembangan(
    student_id: str | None = None,
    *,
    limit: int = 8,
    searcher: TavilyClient | None = None,
) -> dict[str, Any]:
    """Cari sumber belajar JURUSAN dan MINAT, simpan, lalu kembalikan keduanya."""
    settings = get_settings()
    profil = repo.get_student(student_id)
    if profil is None:
        return {
            "action": "no_profile",
            "error": "Profil belum diisi. Isi jurusan dan keterampilan dulu supaya "
            "pencarian kursus relevan.",
            "items": [],
            "minat_items": [],
        }

    if searcher is None:
        if not settings.tavily_ready or settings.tavily_api_key is None:
            return {
                "action": "no_search",
                "error": "TAVILY_API_KEY belum diisi di .env, jadi pencarian internet "
                "belum bisa dijalankan.",
                "items": repo.list_resources(limit=limit, asal="jurusan"),
                "minat_items": [],
            }
        searcher = TavilyClient(settings.tavily_api_key.get_secret_value())

    # Pahami makna minat lebih dulu, lalu jadikan kata kuncinya bahan pencarian.
    from agents.profile_agent.minat import pahami_minat

    pemahaman = await pahami_minat(profil.field_interest)
    label_minat = ", ".join(profil.field_interest) or None

    errors: list[str] = []

    hasil_jurusan = await _cari_grup(
        searcher,
        _queries_jurusan(profil),
        asal="jurusan",
        jurusan=profil.major,
        minat=None,
        errors=errors,
    )

    hasil_minat: list[dict[str, Any]] = []
    if label_minat:
        hasil_minat = await _cari_grup(
            searcher,
            _queries_minat(pemahaman),
            asal="minat",
            jurusan=profil.major,
            minat=label_minat,
            errors=errors,
        )

    # Simpan keduanya; URL yang sudah ada dilewati.
    baru = repo.insert_resources(_dedupe([*hasil_jurusan, *hasil_minat]))

    items_jurusan = repo.list_resources(
        limit=max(limit, 1), jurusan=profil.major, asal="jurusan"
    )
    items_minat = (
        repo.list_resources(
            limit=max(limit, 1), jurusan=profil.major, minat=label_minat
        )
        if label_minat
        else []
    )

    return {
        "action": "resources",
        "jurusan": profil.major,
        "minat": label_minat,
        # count = jumlah temuan BARU pada pencarian ini (kompatibel dengan
        # pemanggil lama); count_jurusan = jumlah cache yang ditampilkan.
        "count": len(_dedupe(hasil_jurusan)),
        "count_jurusan": len(items_jurusan),
        "minat_count": len(items_minat),
        "baru": baru,
        "items": items_jurusan,
        "minat_items": items_minat,
        "errors": errors[:3],
        "tersimpan_total": repo.count_resources(jurusan=profil.major),
    }


def sumber_tersimpan(
    limit: int = 12,
    jurusan: str | None = None,
    minat: str | None = None,
) -> dict[str, Any]:
    """Sumber tersimpan (tanpa internet), dipisah jurusan dan minat."""
    items = repo.list_resources(limit=limit, jurusan=jurusan, asal="jurusan")
    items_minat = repo.list_resources(limit=limit, jurusan=jurusan, minat=minat) if minat else []

    return {
        "action": "resources",
        "jurusan": jurusan,
        "minat": minat,
        "count": len(items),
        "minat_count": len(items_minat),
        "items": items,
        "minat_items": items_minat,
        "tersimpan_total": repo.count_resources(jurusan=jurusan),
    }


def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action in {"no_profile", "no_search"}:
        return facts.get("error", "Tidak bisa mencari sumber pengembangan.")

    if action != "resources":
        return str(facts)

    if not facts.get("items") and not facts.get("minat_items"):
        return (
            "Belum ada kursus/pelatihan yang bisa saya tampilkan. "
            "Coba lagi, atau isi keterampilan di profil supaya pencarian lebih tepat."
        )

    baris = [f"Sumber belajar untuk {facts.get('jurusan') or 'bidangmu'}:"]
    for index, item in enumerate(facts["items"], start=1):
        baris.append(
            f"{index}. [{item.get('kind', 'lainnya')}] {item['title']}\n   {item['url']}"
        )
    if facts.get("minat_items"):
        baris.append(f"\nSesuai minat {facts.get('minat')}:")
        for index, item in enumerate(facts["minat_items"], start=1):
            baris.append(
                f"{index}. [{item.get('kind', 'lainnya')}] {item['title']}\n   {item['url']}"
            )

    baris.append(
        "\nSemua ini hasil pencarian web, BELUM diverifikasi. Periksa sendiri "
        "apakah kursusnya masih dibuka dan cocok dengan kebutuhanmu."
    )
    if facts.get("errors"):
        baris.append(f"({len(facts['errors'])} pencarian gagal, sisanya tetap ditampilkan)")
    return "\n".join(baris)
