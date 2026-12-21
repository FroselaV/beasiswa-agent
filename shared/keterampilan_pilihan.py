"""Daftar resmi KETERAMPILAN + aturan "tambah sendiri asal masuk akal".

Aturannya:
1. Keterampilan dipilih dari daftar ini (dropdown yang bisa dicari).
2. Bila tidak ada di daftar, pengguna BOLEH menambah sendiri, tetapi dicek dulu:
   - format wajar (2-40 huruf, maks 4 kata, bukan kata acak/berulang),
   - bukan hal yang jelas bukan keterampilan (tokoh kartun, makanan, rebahan...),
   - LLM menilai apakah itu keterampilan nyata untuk studi/kerja.
   Tanpa LLM, keterampilan di luar daftar ditolak (pilih dari daftar saja).
3. Saat ditolak, pengguna diberi pilihan yang mirip dari daftar.

Satu sumber kebenaran: frontend mengambil daftar ini dari
GET /api/students/keterampilan-options.
"""

from __future__ import annotations

import difflib
import logging
import re

from shared.saran_pilihan import normal, saran

logger = logging.getLogger(__name__)

MAKS_KETERAMPILAN: int = 10

KATEGORI_KETERAMPILAN: dict[str, tuple[str, ...]] = {
    "Teknologi & Data": (
        "Python", "Java", "JavaScript", "C++", "PHP", "SQL", "R", "HTML & CSS", "React",
        "Git", "Linux", "Struktur Data", "Basis Data", "Machine Learning",
        "Kecerdasan Buatan (AI)", "Analisis Data", "Visualisasi Data", "Power BI", "Tableau",
        "Cloud Computing", "Jaringan Komputer", "Keamanan Siber", "Desain UI/UX", "Figma",
        "Pengembangan Web", "Pengembangan Aplikasi Mobile",
    ),
    "Bisnis & Ekonomi": (
        "Microsoft Excel", "Microsoft Office", "Analisis Keuangan", "Akuntansi", "Perpajakan",
        "Riset Pasar", "Digital Marketing", "SEO", "Manajemen Proyek", "Perencanaan Bisnis",
        "Negosiasi", "Penjualan", "Customer Service", "Manajemen SDM",
    ),
    "Hukum & Politik": (
        "Legal Drafting", "Legal Research", "Analisis Putusan", "Bahasa Inggris Hukum",
        "Analisis Kebijakan", "Penulisan Kebijakan", "Advokasi",
    ),
    "Sosial & Humaniora": ("Analisis Sosial", "Konseling", "Komunikasi Publik", "Pemberdayaan Masyarakat"),
    "Pendidikan": (
        "Perancangan Pembelajaran", "Asesmen Siswa", "Manajemen Kelas", "Teknologi Pendidikan",
        "Mengajar / Tutor",
    ),
    "Kesehatan": (
        "Anatomi Dasar", "Komunikasi Pasien", "Etika Profesi", "Pertolongan Pertama",
        "Gizi & Nutrisi", "Farmakologi Dasar",
    ),
    "Sains": ("Statistik", "Kerja Laboratorium", "MATLAB", "SPSS", "Kimia Analitik"),
    "Teknik": (
        "AutoCAD", "SolidWorks", "Perangkat Desain Teknik", "Analisis Teknis",
        "K3 (Keselamatan Kerja)", "GIS / Pemetaan", "Perencanaan Tambang", "Eksplorasi Geologi",
        "Manajemen Rantai Pasok", "Kelistrikan",
    ),
    "Lingkungan & Pertanian": (
        "Budidaya Tanaman", "Analisis Usaha Tani", "Pengelolaan Lingkungan", "AMDAL",
    ),
    "Seni, Desain & Media": (
        "Desain Grafis", "Adobe Photoshop", "Adobe Illustrator", "Canva", "Video Editing",
        "Fotografi", "Animasi", "Content Creation", "Desain Interior",
    ),
    "Bahasa, Komunikasi & Pariwisata": (
        "Public Speaking", "Komunikasi Profesional", "Penulisan Laporan", "Copywriting",
        "Penulisan Kreatif", "Editing", "Penerjemahan", "Jurnalistik", "Bahasa Inggris",
        "Bahasa Jepang", "Bahasa Mandarin", "Bahasa Korea", "Bahasa Jerman", "Bahasa Arab",
        "Bahasa Prancis",
    ),
    "Penelitian & Akademik": (
        "Metodologi Penelitian", "Penulisan Ilmiah", "Analisis Statistik", "Riset Pustaka",
        "Presentasi Ilmiah",
    ),
    "Soft Skill": (
        "Kepemimpinan", "Kerja Tim", "Manajemen Waktu", "Pemecahan Masalah", "Berpikir Kritis",
        "Kreativitas", "Adaptasi", "Manajemen Acara",
    ),
}

#: Penulisan lain yang sering dipakai -> nama resmi.
ALIAS_KETERAMPILAN: dict[str, str] = {
    "ai": "Kecerdasan Buatan (AI)",
    "artificial intelligence": "Kecerdasan Buatan (AI)",
    "kecerdasan buatan": "Kecerdasan Buatan (AI)",
    "ml": "Machine Learning",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "html": "HTML & CSS",
    "css": "HTML & CSS",
    "html css": "HTML & CSS",
    "reactjs": "React",
    "react js": "React",
    "github": "Git",
    "database": "Basis Data",
    "mysql": "SQL",
    "postgresql": "SQL",
    "ui/ux": "Desain UI/UX",
    "ui ux": "Desain UI/UX",
    "uiux": "Desain UI/UX",
    "ux": "Desain UI/UX",
    "excel": "Microsoft Excel",
    "excel lanjutan": "Microsoft Excel",
    "ms excel": "Microsoft Excel",
    "word": "Microsoft Office",
    "ms office": "Microsoft Office",
    "powerpoint": "Microsoft Office",
    "cloud": "Cloud Computing",
    "cloud dasar": "Cloud Computing",
    "cyber security": "Keamanan Siber",
    "cybersecurity": "Keamanan Siber",
    "data analysis": "Analisis Data",
    "analisis data dasar": "Analisis Data",
    "data visualization": "Visualisasi Data",
    "powerbi": "Power BI",
    "marketing": "Digital Marketing",
    "pemasaran": "Digital Marketing",
    "project management": "Manajemen Proyek",
    "rantai pasok": "Manajemen Rantai Pasok",
    "supply chain": "Manajemen Rantai Pasok",
    "k3": "K3 (Keselamatan Kerja)",
    "keselamatan kerja": "K3 (Keselamatan Kerja)",
    "gis": "GIS / Pemetaan",
    "pemetaan": "GIS / Pemetaan",
    "arcgis": "GIS / Pemetaan",
    "qgis": "GIS / Pemetaan",
    "autocad": "AutoCAD",
    "laboratorium": "Kerja Laboratorium",
    "lab": "Kerja Laboratorium",
    "statistika": "Statistik",
    "photoshop": "Adobe Photoshop",
    "illustrator": "Adobe Illustrator",
    "edit video": "Video Editing",
    "editing video": "Video Editing",
    "content creator": "Content Creation",
    "konten": "Content Creation",
    "budidaya": "Budidaya Tanaman",
    "english": "Bahasa Inggris",
    "inggris": "Bahasa Inggris",
    "bahasa asing": "Bahasa Inggris",
    "mandarin": "Bahasa Mandarin",
    "jepang": "Bahasa Jepang",
    "korea": "Bahasa Korea",
    "jerman": "Bahasa Jerman",
    "arab": "Bahasa Arab",
    "prancis": "Bahasa Prancis",
    "berbicara di depan umum": "Public Speaking",
    "presentasi": "Public Speaking",
    "leadership": "Kepemimpinan",
    "teamwork": "Kerja Tim",
    "kerjasama tim": "Kerja Tim",
    "time management": "Manajemen Waktu",
    "problem solving": "Pemecahan Masalah",
    "critical thinking": "Berpikir Kritis",
    "event organizer": "Manajemen Acara",
    "mengajar": "Mengajar / Tutor",
    "tutor": "Mengajar / Tutor",
    "les privat": "Mengajar / Tutor",
}


def semua_keterampilan() -> list[str]:
    return [nama for daftar in KATEGORI_KETERAMPILAN.values() for nama in daftar]


_PETA: dict[str, str] = {normal(n): n for n in semua_keterampilan()}
_PETA.update({normal(k): v for k, v in ALIAS_KETERAMPILAN.items()})

#: Alias terlalu umum untuk dicari di tengah kalimat.
_ALIAS_TIDAK_DIPINDAI = {"ai", "ml", "js", "r", "ux", "word", "lab", "konten", "cloud", "arab", "korea",
                         "jepang", "jerman", "inggris", "mandarin", "prancis"}


def cocokkan_keterampilan(teks: str) -> str | None:
    """Nama resmi bila `teks` ada di daftar (tidak peka huruf besar/kecil)."""
    return _PETA.get(normal(teks))


def cari_keterampilan_dalam_teks(teks: str) -> list[str]:
    """Keterampilan resmi yang disebut di kalimat (urut posisi)."""
    bersih = normal(teks)
    ditemukan: list[tuple[int, int, str]] = []
    for kunci in sorted(_PETA, key=len, reverse=True):
        if kunci in _ALIAS_TIDAK_DIPINDAI and bersih != kunci:
            continue
        for m in re.finditer(rf"(?<![\w]){re.escape(kunci)}(?![\w])", bersih):
            if any(a <= m.start() < b or a < m.end() <= b for a, b, _ in ditemukan):
                continue
            ditemukan.append((m.start(), m.end(), _PETA[kunci]))
    hasil: list[str] = []
    for _, _, nama in sorted(ditemukan):
        if nama not in hasil:
            hasil.append(nama)
    return hasil


def saran_keterampilan(
    teks: str, *, rumpun_cadangan: list[str] | None = None, kecuali: list[str] | None = None
) -> tuple[list[str], str | None, str | None]:
    return saran(teks, KATEGORI_KETERAMPILAN, _PETA, cadangan_rumpun=rumpun_cadangan, kecuali=kecuali)


def pilihan_keterampilan() -> dict[str, object]:
    return {
        "maks": MAKS_KETERAMPILAN,
        "boleh_tambah_sendiri": True,
        "kategori": [{"nama": nama, "keterampilan": list(d)} for nama, d in KATEGORI_KETERAMPILAN.items()],
    }


# ─────────────────────────────────────────────────────────────────
# Keterampilan TAMBAHAN SENDIRI (di luar daftar)
# ─────────────────────────────────────────────────────────────────
#: Jelas bukan keterampilan studi/kerja: ditolak tanpa perlu bertanya ke LLM.
_BUKAN_KETERAMPILAN = (
    # tokoh fiksi / kartun / anime / game
    "doraemon", "nobita", "pokemon", "pikachu", "naruto", "sasuke", "goku", "one piece", "luffy",
    "spongebob", "upin ipin", "upin", "ipin", "shinchan", "hello kitty", "mickey", "barbie",
    "batman", "superman", "spiderman", "ultraman", "power rangers", "minecraft", "mobile legend",
    "mobile legends", "free fire", "pubg", "genshin", "roblox", "valorant", "tiktok",
    # kegiatan santai / makanan
    "makan", "minum", "tidur", "rebahan", "mandi", "nonton", "ngemil", "bakso", "nasi goreng",
    "mie", "indomie", "seblak", "martabak", "jajan", "pacaran", "galau", "gabut", "mager",
    "main game", "ngegame", "scroll", "nongkrong", "bucin", "ngopi", "rokok", "merokok",
    "judi", "slot", "mabuk",
)

_SISTEM_CEK = """Kamu penilai profil beasiswa. Nilai apakah teks dari pengguna adalah
KETERAMPILAN yang nyata dan pantas ditulis di CV/profil beasiswa (hard skill teknis,
alat/software, bahasa, keahlian bidang studi, atau soft skill profesional).
Jawab TIDAK untuk: tokoh fiksi, merek/nama orang, makanan, hobi santai, kegiatan
sehari-hari, kata acak, lelucon, atau hal tidak pantas.
Balas SATU baris saja:
YA | <nama keterampilan yang ditulis rapi, maks 4 kata>
atau
TIDAK | <alasan singkat bahasa Indonesia>"""

_cache_cek: dict[str, tuple[bool, str, str]] = {}


def periksa_format(nama: str) -> str | None:
    """Alasan penolakan bila format/isi jelas tidak masuk akal, None bila lolos."""
    teks = re.sub(r"\s+", " ", str(nama or "")).strip()
    bersih = normal(teks)
    if len(teks) < 2:
        return "Nama keterampilan terlalu pendek."
    if len(teks) > 40 or len(teks.split()) > 4:
        return "Nama keterampilan terlalu panjang. Tulis singkat, mis. \"Python\"."
    if not re.search(r"[A-Za-z]{2}", teks) and teks.upper() not in {"R", "C"}:
        return "Nama keterampilan harus berisi huruf."
    if re.search(r"https?://|www\.|@", bersih):
        return "Tulis nama keterampilannya saja, tanpa link atau email."
    if re.search(r"(.)\1{3,}", bersih) or not re.search(r"[aiueo]", bersih) and len(bersih) > 5:
        return f"\"{teks}\" tidak terlihat seperti keterampilan."
    for kata in _BUKAN_KETERAMPILAN:
        if re.search(rf"(?<![\w]){re.escape(kata)}(?![\w])", bersih):
            return f"\"{teks}\" bukan keterampilan untuk studi atau kerja."
    return None


async def nilai_keterampilan(nama: str) -> dict[str, object]:
    """Periksa satu keterampilan. Hasil: {ok, nama, resmi, alasan}.

    - Ada di daftar -> ok, nama resmi.
    - Di luar daftar -> cek format, lalu minta LLM menilai. Tanpa LLM -> ditolak.
    """
    teks = re.sub(r"\s+", " ", str(nama or "")).strip()
    resmi = cocokkan_keterampilan(teks)
    if resmi:
        return {"ok": True, "nama": resmi, "resmi": True, "alasan": ""}
    alasan = periksa_format(teks)
    if alasan:
        return {"ok": False, "nama": teks, "resmi": False, "alasan": alasan}

    kunci = normal(teks)
    if kunci in _cache_cek:
        ok, rapi, alasan = _cache_cek[kunci]
        return {"ok": ok, "nama": rapi, "resmi": False, "alasan": alasan}

    try:
        from shared.llm import get_llm

        llm = get_llm()
        if not llm.is_configured:
            return {
                "ok": False,
                "nama": teks,
                "resmi": False,
                "alasan": f"\"{teks}\" belum ada di daftar keterampilan. Pilih yang ada di daftar.",
            }
        balasan = (await llm.complete(system=_SISTEM_CEK, user=teks, temperature=0) or "").strip()
    except Exception:  # noqa: BLE001 - LLM gagal: jangan meloloskan yang belum dicek
        logger.warning("LLM gagal menilai keterampilan tambahan.", exc_info=True)
        return {
            "ok": False,
            "nama": teks,
            "resmi": False,
            "alasan": "Keterampilan tambahan belum bisa dicek sekarang. Pilih dari daftar dulu.",
        }

    baris = balasan.splitlines()[0].strip() if balasan else ""
    jawab, _, isi = baris.partition("|")
    isi = isi.strip().strip("\"'")
    if jawab.strip().upper().startswith("YA"):
        rapi = isi if isi and difflib.SequenceMatcher(None, normal(isi), kunci).ratio() >= 0.6 else teks
        if rapi.islower():
            rapi = rapi.title()
        hasil = (True, rapi[:40], "")
    else:
        hasil = (False, teks, f"\"{teks}\" tidak terlihat seperti keterampilan untuk studi/kerja"
                 + (f" ({isi})." if isi else "."))
    _cache_cek[kunci] = hasil
    return {"ok": hasil[0], "nama": hasil[1], "resmi": False, "alasan": hasil[2]}


__all__ = [
    "MAKS_KETERAMPILAN",
    "KATEGORI_KETERAMPILAN",
    "cocokkan_keterampilan",
    "cari_keterampilan_dalam_teks",
    "saran_keterampilan",
    "pilihan_keterampilan",
    "periksa_format",
    "nilai_keterampilan",
]
