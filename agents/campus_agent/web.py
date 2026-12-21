"""Agen kampus menelusuri internet: cari kampus & prodi, lalu ekstrak datanya.

Alur (sama seperti agen beasiswa):
    Tavily (menemukan URL)  ->  unduh halaman  ->  LLM mengekstrak JSON
    ->  kode memvalidasi  ->  disimpan sebagai KANDIDAT (status pending)
    ->  manusia menyetujui  ->  masuk katalog

Pembagian tugas ini disengaja: Tavily hanya mencari, LLM hanya mengubah teks jadi
struktur, dan kode yang memutuskan apakah datanya layak.
"""

from __future__ import annotations

import json
import logging
from urllib.parse import urlparse
from typing import Any

from backend.core.config import get_settings
from backend.db import repositories as repo
from backend.integrations.tavily import TavilyClient, TavilyError
from backend.integrations.webpage import FetchError, ambil_teks
from shared.llm import LLMError, get_llm
from shared.utils import normalize, slugify

logger = logging.getLogger(__name__)

#: Teks halaman dipotong agar tidak menghabiskan kuota token (Groq TPM 8000).
BATAS_TEKS = 3000
JENJANG_SAH = ("S1", "S2", "S3")

SISTEM = """Kamu mengekstrak informasi kampus dari teks halaman web.

Balas HANYA JSON valid dengan bentuk:
{
  "university": {"name": "...", "country": "...", "city": "...", "website": "https://..."},
  "admission_requirements": ["...", "..."],
  "programs": [
    {
      "name": "...",
      "degree": "S1" | "S2" | "S3",
      "faculty": "...",
      "accreditation": "...",
      "description": "...",
      "competencies": ["...", "..."],
      "courses": [{"semester": 1, "name": "...", "credits": 3}],
      "careers": [{"position": "...", "industry": "...", "salary_range": "..."}]
    }
  ]
}

Aturan:
- Isi hanya dari teks yang diberikan. Jangan mengarang nama prodi, mata kuliah,
  atau angka gaji.
- Bila sebuah bagian tidak ada di teks, pakai array kosong.
- Maksimal 6 program studi, 20 mata kuliah per prodi, 6 karier per prodi.
- "degree" harus salah satu: S1, S2, S3. Bila tidak jelas, pakai "{jenjang}".
- Nama universitas harus nama resmi.
"""


SISTEM_KURIKULUM = """Kamu mengekstrak kurikulum program studi dari teks halaman web.

Balas HANYA JSON valid:
{
  "courses": [{"semester": 1, "name": "...", "credits": 3}],
  "competencies": ["..."],
  "careers": [{"position": "...", "industry": "...", "salary_range": "..."}]
}

Aturan:
- Isi hanya dari teks. Jangan mengarang nama mata kuliah.
- Maksimal 24 mata kuliah, 8 kompetensi, 6 karier.
- Bila tidak ada di teks, pakai array kosong.
"""


def _kueri(nama_kampus: str | None, prodi: str | None, jenjang: str) -> list[str]:
    """Susun query pencarian dari input user / profil."""
    if nama_kampus:
        return [
            f"{nama_kampus} program studi kurikulum mata kuliah",
            f"{nama_kampus} persyaratan masuk pendaftaran {jenjang}",
        ]

    bidang = prodi or "semua jurusan"
    return [
        f"universitas jurusan {bidang} kurikulum mata kuliah {jenjang} Indonesia",
        f"program studi {bidang} {jenjang} persyaratan masuk akreditasi universitas",
    ]


def _bersihkan_teks(nilai: Any) -> str:
    return " ".join(str(nilai or "").split())[:300]


def validasi_kandidat(data: dict[str, Any], *, jenjang: str = "S1") -> tuple[dict[str, Any] | None, list[str]]:
    """Saring hasil ekstraksi LLM sebelum disimpan. Kembalikan (data, catatan)."""
    catatan: list[str] = []

    universitas = data.get("university") or {}
    nama = _bersihkan_teks(universitas.get("name"))
    if len(nama) < 3:
        return None, ["Nama universitas tidak jelas."]

    website = _bersihkan_teks(universitas.get("website"))
    if website and not website.startswith("http"):
        website = ""
        catatan.append("Situs diabaikan karena bukan URL sah.")

    syarat = [
        _bersihkan_teks(item)
        for item in (data.get("admission_requirements") or [])
        if _bersihkan_teks(item)
    ][:12]

    program_bersih: list[dict[str, Any]] = []
    for item in (data.get("programs") or [])[:6]:
        if not isinstance(item, dict):
            continue
        nama_prodi = _bersihkan_teks(item.get("name"))
        if len(nama_prodi) < 3:
            continue

        derajat = _bersihkan_teks(item.get("degree")).upper()
        if derajat not in JENJANG_SAH:
            derajat = jenjang if jenjang in JENJANG_SAH else "S1"

        mata_kuliah = []
        for mata in (item.get("courses") or [])[:20]:
            if not isinstance(mata, dict):
                continue
            nama_mata = _bersihkan_teks(mata.get("name"))
            if len(nama_mata) < 3:
                continue
            try:
                semester = max(1, min(14, int(mata.get("semester") or 1)))
            except (TypeError, ValueError):
                semester = 1
            try:
                sks = max(1, min(8, int(mata.get("credits") or 3)))
            except (TypeError, ValueError):
                sks = 3
            mata_kuliah.append(
                {"semester": semester, "name": nama_mata[:120], "credits": sks}
            )

        karier = []
        for karir in (item.get("careers") or [])[:6]:
            if not isinstance(karir, dict):
                continue
            posisi = _bersihkan_teks(karir.get("position"))
            if len(posisi) < 3:
                continue
            karier.append(
                {
                    "position": posisi[:80],
                    "industry": _bersihkan_teks(karir.get("industry"))[:60] or "-",
                    "salary_range": _bersihkan_teks(karir.get("salary_range"))[:40] or "-",
                }
            )

        program_bersih.append(
            {
                "name": nama_prodi[:120],
                "degree": derajat,
                "faculty": _bersihkan_teks(item.get("faculty"))[:80],
                "accreditation": _bersihkan_teks(item.get("accreditation"))[:30],
                "description": _bersihkan_teks(item.get("description"))[:400],
                "competencies": [
                    _bersihkan_teks(k)
                    for k in (item.get("competencies") or [])[:8]
                    if _bersihkan_teks(k)
                ],
                "courses": mata_kuliah,
                "careers": karier,
            }
        )

    if not program_bersih:
        return None, ["Tidak ada program studi yang bisa dibaca dari halaman ini."]

    return (
        {
            "university": {
                "name": nama[:120],
                "country": _bersihkan_teks(universitas.get("country"))[:40] or "Indonesia",
                "city": _bersihkan_teks(universitas.get("city"))[:60],
                "website": website[:200],
            },
            "admission_requirements": syarat,
            "programs": program_bersih,
        },
        catatan,
    )


async def _lengkapi_kurikulum(
    kampus: str, program: dict[str, Any], domain: str, searcher: TavilyClient
) -> dict[str, Any]:
    """Hop kedua: cari halaman kurikulum prodi untuk mengisi mata kuliah & karier.

    Halaman pendaftaran biasanya tidak memuat kurikulum, jadi pencarian dilanjutkan
    dengan query khusus kurikulum pada domain kampus yang sama.
    """
    if program.get("courses") and program.get("careers"):
        return program

    kueri = (
        f"site:{domain} kurikulum {program['name']} mata kuliah"
        if domain
        else f"kurikulum {program['name']} {kampus} mata kuliah"
    )

    try:
        temuan = await searcher.search(kueri, max_results=2)
    except TavilyError:
        return program

    for hasil in temuan[:2]:
        url = hasil.get("url") or ""
        if not url:
            continue
        try:
            teks = await ambil_teks(url, max_chars=BATAS_TEKS)
        except FetchError:
            continue
        if len(teks) < 200:
            continue

        try:
            jawaban = await get_llm().complete(
                system=SISTEM_KURIKULUM,
                user=f"URL: {url}\n\nTEKS HALAMAN:\n{teks}",
                temperature=0.1,
            )
        except LLMError:
            continue

        data = _ambil_json(jawaban) or {}
        mata_kuliah: list[dict[str, Any]] = []
        for mata in (data.get("courses") or [])[:24]:
            if not isinstance(mata, dict):
                continue
            nama_mata = _bersihkan_teks(mata.get("name"))
            if len(nama_mata) < 3:
                continue
            try:
                semester = max(1, min(14, int(mata.get("semester") or 1)))
                sks = max(1, min(8, int(mata.get("credits") or 3)))
            except (TypeError, ValueError):
                semester, sks = 1, 3
            mata_kuliah.append({"semester": semester, "name": nama_mata[:120], "credits": sks})

        karier: list[dict[str, Any]] = []
        for karir in (data.get("careers") or [])[:6]:
            if not isinstance(karir, dict):
                continue
            posisi = _bersihkan_teks(karir.get("position"))
            if len(posisi) < 3:
                continue
            karier.append(
                {
                    "position": posisi[:80],
                    "industry": _bersihkan_teks(karir.get("industry"))[:60] or "-",
                    "salary_range": _bersihkan_teks(karir.get("salary_range"))[:40] or "-",
                }
            )

        kompetensi = [
            _bersihkan_teks(k) for k in (data.get("competencies") or [])[:8] if _bersihkan_teks(k)
        ]

        if mata_kuliah and not program.get("courses"):
            program["courses"] = mata_kuliah
        if karier and not program.get("careers"):
            program["careers"] = karier
        if kompetensi and not program.get("competencies"):
            program["competencies"] = kompetensi
        program["sumber_kurikulum"] = url

        if program.get("courses") and program.get("careers"):
            break

    return program


async def cari_kampus_online(
    nama_kampus: str | None = None,
    prodi: str | None = None,
    jenjang: str | None = None,
    student_id: str | None = None,
    limit: int = 2,
    searcher: TavilyClient | None = None,
) -> dict[str, Any]:
    """Cari kampus/prodi di internet, simpan sebagai kandidat, kembalikan ringkasan."""
    settings = get_settings()

    profil = repo.get_student(student_id)
    if profil is not None:
        prodi = prodi or profil.major or None
        jenjang = jenjang or profil.jenjang_target

    jenjang = (jenjang or "S1").upper()
    if jenjang not in JENJANG_SAH:
        jenjang = "S1"

    if not nama_kampus and not prodi:
        return {
            "action": "no_input",
            "error": "Sebutkan nama kampus/prodi, atau isi jurusan di profil dulu.",
            "items": [],
        }

    if searcher is None:
        if not settings.tavily_ready or settings.tavily_api_key is None:
            return {
                "action": "no_search",
                "error": "TAVILY_API_KEY belum diisi di .env, jadi pencarian internet "
                "belum bisa dijalankan.",
                "items": [],
            }
        searcher = TavilyClient(settings.tavily_api_key.get_secret_value())

    if not get_llm().is_configured:
        return {
            "action": "no_llm",
            "error": "LLM_API_KEY belum diisi, jadi hasil pencarian tidak bisa "
            "diubah menjadi data terstruktur.",
            "items": [],
        }

    kandidat: list[dict[str, Any]] = []
    errors: list[str] = []
    sumber_dipakai: list[str] = []

    for query in _kueri(nama_kampus, prodi, jenjang):
        try:
            temuan = await searcher.search(query, max_results=3)
        except TavilyError as exc:
            errors.append(exc.message)
            continue

        for hasil in temuan[:limit]:
            url = hasil.get("url") or ""
            if not url or url in sumber_dipakai:
                continue
            sumber_dipakai.append(url)

            try:
                teks = await ambil_teks(url, max_chars=BATAS_TEKS)
            except FetchError as exc:
                errors.append(str(exc))
                continue

            if len(teks) < 200:
                continue

            try:
                jawaban = await get_llm().complete(
                    system=SISTEM.replace("{jenjang}", jenjang),
                    user=f"URL: {url}\n\nTEKS HALAMAN:\n{teks}",
                    temperature=0.1,
                )
            except LLMError as exc:
                errors.append(str(exc))
                continue

            data = _ambil_json(jawaban)
            if data is None:
                errors.append(f"Balasan LLM bukan JSON untuk {url}")
                continue

            bersih, catatan = validasi_kandidat(data, jenjang=jenjang)
            if bersih is None:
                errors.extend(catatan)
                continue

            # Hop kedua: lengkapi kurikulum & karier untuk 2 prodi pertama.
            domain = urlparse(url).netloc
            for program in bersih["programs"][:2]:
                await _lengkapi_kurikulum(
                    bersih["university"]["name"], program, domain, searcher
                )

            kandidat.append(
                {
                    "name": bersih["university"]["name"],
                    "country": bersih["university"]["country"],
                    "city": bersih["university"]["city"],
                    "website": bersih["university"]["website"] or url,
                    "source_url": url,
                    "admission_requirements": bersih["admission_requirements"],
                    "programs": bersih["programs"],
                    "confidence": min(1.0, 0.5 + 0.1 * len(bersih["programs"])),
                    "notes": "; ".join(catatan)[:300],
                }
            )

    tersimpan = 0
    for item in kandidat:
        if repo.insert_campus_candidate(item):
            tersimpan += 1

    return {
        "action": "campus_online",
        "jenjang": jenjang,
        "prodi": prodi,
        "count": len(kandidat),
        "baru": tersimpan,
        "items": kandidat,
        "errors": errors[:3],
    }


def _ambil_json(teks: str) -> dict[str, Any] | None:
    """Ambil objek JSON dari balasan LLM (kadang dibungkus ```json)."""
    isi = (teks or "").strip()
    if "```" in isi:
        bagian = isi.split("```")
        for potong in bagian:
            kandidat = potong.strip().removeprefix("json").strip()
            if kandidat.startswith("{"):
                isi = kandidat
                break

    awal = isi.find("{")
    akhir = isi.rfind("}")
    if awal < 0 or akhir <= awal:
        return None

    try:
        data = json.loads(isi[awal : akhir + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action in {"no_input", "no_search", "no_llm"}:
        return facts.get("error", "Pencarian kampus tidak bisa dijalankan.")

    if not facts.get("items"):
        pesan = "Tidak ada kampus yang berhasil dibaca dari internet."
        if facts.get("errors"):
            pesan += f" Penyebab: {facts['errors'][0]}"
        return pesan

    baris = [
        f"Hasil pencarian kampus di internet (jenjang {facts.get('jenjang')}):",
    ]
    for index, item in enumerate(facts["items"], start=1):
        prodi = item.get("programs") or []
        baris.append(
            f"{index}. {item['name']}"
            f"{' - ' + item['city'] if item.get('city') else ''}\n"
            f"   {len(prodi)} program studi terbaca, {len(item.get('admission_requirements') or [])} syarat masuk\n"
            f"   Sumber: {item.get('source_url')}"
        )
        for prodi_item in prodi[:3]:
            baris.append(
                f"     - {prodi_item['name']} ({prodi_item['degree']}): "
                f"{len(prodi_item.get('courses') or [])} mata kuliah, "
                f"{len(prodi_item.get('careers') or [])} prospek karier"
            )

    baris.append(
        "\nData ini BELUM masuk katalog. Setujui dulu di tab Kampus supaya bisa "
        "dipakai sebagai jawaban agent."
    )
    return "\n".join(baris)
