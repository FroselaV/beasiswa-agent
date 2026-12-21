"""Memahami MAKNA minat user, bukan sekadar mencocokkan kata kunci.

Peta kata kunci (MINAT_PLAYBOOK) hanya bisa menangkap minat yang sudah terdaftar.
Untuk minat seperti "voice over", "podcast", atau "astronomi amatir", pemetaan
kata kunci tidak cukup.

Modul ini memakai LLM untuk MENAFSIRKAN minat menjadi:
  - kelompok minat
  - keterampilan yang perlu dikuasai
  - aktivitas/portofolio yang relevan
  - sertifikasi yang masuk akal
  - kata kunci pencarian untuk Tavily

Bila LLM tidak tersedia atau balasannya tidak sah, dipakai pemetaan kata kunci
sebagai cadangan sehingga fitur tetap berjalan tanpa API key.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from agents.profile_agent.playbooks import MINAT_PLAYBOOK, rencana_untuk_minat
from shared.llm import LLMError, get_llm
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Kelompok minat yang dikenali sistem.
KELOMPOK = (
    "video",
    "data",
    "desain",
    "menulis",
    "marketing",
    "cyber",
    "bahasa",
    "lainnya",
)

SISTEM = """Kamu menafsirkan MINAT seorang mahasiswa menjadi rencana pengembangan yang konkret.

Balas HANYA JSON valid dengan bentuk:
{
  "kelompok": "video" | "data" | "desain" | "menulis" | "marketing" | "cyber" | "bahasa" | "lainnya",
  "ringkas": "satu kalimat: minat ini sebenarnya tentang apa",
  "keterampilan": ["...", "..."],
  "aktivitas": ["...", "..."],
  "sertifikasi": ["...", "..."],
  "kata_kunci_pencarian": ["...", "..."]
}

Aturan:
- Isi maksimal 3 butir per daftar.
- "keterampilan" = kemampuan teknis yang harus dikuasai untuk minat itu.
- "aktivitas" = kegiatan/portofolio yang bisa dibuktikan (bukan sekadar ikut seminar).
- "sertifikasi" = sertifikasi nyata yang diakui industri; kosongkan bila tidak ada
  sertifikasi yang benar-benar relevan (jangan mengarang nama sertifikat).
- "kata_kunci_pencarian" = 2-3 frasa pendek untuk mencari kursus/pelatihan.
- Jangan mengulang nama minat saja; jelaskan turunannya.
"""

#: Cache hasil pemahaman per minat (agar tidak memanggil LLM berulang).
_CACHE: dict[str, dict[str, Any]] = {}


def _rapikan(teks: Any) -> str:
    return " ".join(str(teks or "").split())[:200]


def _daftar_teks(nilai: Any, batas: int = 3) -> list[str]:
    if not isinstance(nilai, list):
        return []
    hasil = [_rapikan(item) for item in nilai[:batas]]
    return [item for item in hasil if len(item) >= 3]


def _dari_kata_kunci(minat: list[str]) -> dict[str, Any]:
    """Cadangan deterministik: pakai MINAT_PLAYBOOK yang sudah ada.

    Setiap minat dipetakan sendiri-sendiri, supaya dua minat berbeda
    (mis. video making + data) tetap menghasilkan saran dari keduanya.
    """
    if not minat:
        return {
            "kelompok": "lainnya",
            "ringkas": "",
            "keterampilan": [],
            "aktivitas": [],
            "sertifikasi": [],
            "kata_kunci_pencarian": [],
        }

    aktivitas_per_minat: list[list[str]] = []
    sertifikasi_per_minat: list[list[str]] = []
    kata_kunci: list[str] = []
    kelompok = "lainnya"

    for item in minat:
        bersih = normalize(item)
        kata_kunci.append(item)

        cocok: tuple[str, dict[str, Any]] | None = None
        for nama, playbook in MINAT_PLAYBOOK.items():
            if any(kata in bersih for kata in playbook["kata"]):
                cocok = (nama, playbook)
                break

        if cocok is None:
            kata_kunci.append(f"kursus {item}")
            continue

        nama, playbook = cocok
        if kelompok == "lainnya":
            kelompok = nama

        butir_aktivitas: list[str] = []
        butir_sertifikasi: list[str] = []
        for teks, jenis, _alasan, _prioritas in playbook["development"]:
            wadah = butir_sertifikasi if jenis == "sertifikasi" else butir_aktivitas
            if teks not in wadah:
                wadah.append(teks)

        aktivitas_per_minat.append(butir_aktivitas[:2])
        sertifikasi_per_minat.append(butir_sertifikasi[:1])

    def _selang_seling(daftar: list[list[str]], batas: int) -> list[str]:
        """Ambil bergiliran antar minat supaya tidak didominasi minat pertama."""
        hasil: list[str] = []
        indeks = 0
        while len(hasil) < batas and any(indeks < len(item) for item in daftar):
            for item in daftar:
                if indeks < len(item) and item[indeks] not in hasil:
                    hasil.append(item[indeks])
                if len(hasil) >= batas:
                    break
            indeks += 1
        return hasil

    return {
        "kelompok": kelompok,
        "ringkas": f"Minat pada {', '.join(minat)}",
        "keterampilan": [],
        "aktivitas": _selang_seling(aktivitas_per_minat, 3),
        "sertifikasi": _selang_seling(sertifikasi_per_minat, 2),
        "kata_kunci_pencarian": [*dict.fromkeys(kata_kunci)][:4],
    }


def _validasi(data: dict[str, Any], minat: list[str]) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None

    kelompok = _rapikan(data.get("kelompok")).lower()
    if kelompok not in KELOMPOK:
        kelompok = "lainnya"

    hasil = {
        "kelompok": kelompok,
        "ringkas": _rapikan(data.get("ringkas")),
        "keterampilan": _daftar_teks(data.get("keterampilan")),
        "aktivitas": _daftar_teks(data.get("aktivitas")),
        "sertifikasi": _daftar_teks(data.get("sertifikasi"), batas=2),
        "kata_kunci_pencarian": _daftar_teks(data.get("kata_kunci_pencarian")),
    }

    # Harus ada isi yang berguna; kalau kosong, lebih baik pakai cadangan.
    if not (hasil["keterampilan"] or hasil["aktivitas"] or hasil["ringkas"]):
        return None

    if not hasil["kata_kunci_pencarian"]:
        hasil["kata_kunci_pencarian"] = list(minat[:2])
    return hasil


def _ambil_json(teks: str) -> dict[str, Any] | None:
    isi = (teks or "").strip()
    awal, akhir = isi.find("{"), isi.rfind("}")
    if awal < 0 or akhir <= awal:
        return None
    try:
        data = json.loads(isi[awal : akhir + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


async def pahami_minat(minat: list[str] | str | None) -> dict[str, Any]:
    """Tafsirkan minat user (pakai LLM bila tersedia, cache per minat)."""
    daftar = [minat] if isinstance(minat, str) else list(minat or [])
    daftar = [item.strip() for item in daftar if item and item.strip()]
    if not daftar:
        return _dari_kata_kunci([])

    kunci = "|".join(sorted(normalize(item) for item in daftar))
    if kunci in _CACHE:
        return _CACHE[kunci]

    dasar = _dari_kata_kunci(daftar)
    llm = get_llm()
    if not llm.is_configured:
        _CACHE[kunci] = dasar
        return dasar

    try:
        jawaban = await llm.complete(
            system=SISTEM,
            user=f"Minat mahasiswa: {', '.join(daftar)}",
            temperature=0.1,
        )
    except LLMError as exc:
        logger.warning("Gagal memahami minat (%s); pakai kata kunci.", exc)
        _CACHE[kunci] = dasar
        return dasar

    data = _ambil_json(jawaban)
    hasil = _validasi(data, daftar) if data else None
    if hasil is None:
        _CACHE[kunci] = dasar
        return dasar

    # Lengkapi dari kata kunci bila LLM tidak menyebut sertifikasi/aktivitas.
    if not hasil["aktivitas"]:
        hasil["aktivitas"] = dasar["aktivitas"]
    if not hasil["sertifikasi"]:
        hasil["sertifikasi"] = dasar["sertifikasi"]

    _CACHE[kunci] = hasil
    return hasil


def rencana_dari_pemahaman(
    pemahaman: dict[str, Any], minat: list[str]
) -> list[tuple[str, str, str, str]]:
    """Ubah hasil pemahaman menjadi butir rencana (aktivitas, jenis, alasan, prioritas)."""
    ringkas = pemahaman.get("ringkas") or ", ".join(minat)
    hasil: list[tuple[str, str, str, str]] = []

    for aktivitas in pemahaman.get("aktivitas", [])[:2]:
        hasil.append(
            (aktivitas, "aktivitas", f"Minat {', '.join(minat)}: {ringkas}", "tinggi")
        )

    for keterampilan in pemahaman.get("keterampilan", [])[:2]:
        hasil.append(
            (
                f"Kuasai {keterampilan}",
                "kursus",
                f"Keterampilan inti untuk minat {', '.join(minat)}",
                "tinggi",
            )
        )

    for sertifikat in pemahaman.get("sertifikasi", [])[:1]:
        hasil.append(
            (
                f"Ambil sertifikasi: {sertifikat}",
                "sertifikasi",
                "Usulan dari pemahaman minat — periksa dulu apakah sertifikatnya "
                "benar-benar ada dan diakui",
                "sedang",
            )
        )

    return hasil


def kata_kunci_pencarian(minat: list[str] | str | None) -> list[str]:
    """Kata kunci pencarian dari pemahaman minat (bila sudah pernah dipahami)."""
    daftar = [minat] if isinstance(minat, str) else list(minat or [])
    daftar = [item.strip() for item in daftar if item and item.strip()]
    if not daftar:
        return []

    kunci = "|".join(sorted(normalize(item) for item in daftar))
    pemahaman = _CACHE.get(kunci)
    if pemahaman:
        return list(pemahaman.get("kata_kunci_pencarian") or [])
    return [*daftar[:2]]


def rencana_cadangan(minat: list[str]) -> list[tuple[str, str, str, str]]:
    """Rencana dari peta kata kunci (dipakai bila pemahaman LLM tidak ada)."""
    return rencana_untuk_minat(minat)
