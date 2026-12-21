"""Daftar resmi BIDANG MINAT yang boleh dipilih di profil.

Minat tidak lagi diketik bebas: pengguna memilih dari daftar ini (dropdown yang
bisa dicari di frontend). Backend memeriksa ulang setiap minat yang dikirim,
sehingga minat asal-asalan ("makan", "asdf", dll.) ditolak walau dikirim lewat
API atau chat.

Satu sumber kebenaran: frontend mengambil daftar ini dari
GET /api/students/minat-options.
"""

from __future__ import annotations

import re
import unicodedata

#: Jumlah minat maksimal per profil (agar rekomendasi tetap terarah).
MAKS_MINAT: int = 5

#: Minat dikelompokkan per rumpun supaya mudah dicari dan dibaca.
KATEGORI_MINAT: dict[str, tuple[str, ...]] = {
    "Teknologi & Data": (
        "Sistem Informasi",
        "Pengembangan Web",
        "Pengembangan Aplikasi Mobile",
        "Rekayasa Perangkat Lunak",
        "Analisis Data",
        "Data Science",
        "Business Intelligence",
        "Kecerdasan Buatan (AI)",
        "Machine Learning",
        "Keamanan Siber",
        "Jaringan Komputer",
        "Cloud Computing",
        "Internet of Things (IoT)",
        "Pengembangan Game",
        "Desain UI/UX",
        "Blockchain",
    ),
    "Bisnis & Ekonomi": (
        "Manajemen Bisnis",
        "Kewirausahaan",
        "Digital Marketing",
        "Pemasaran",
        "Keuangan",
        "Akuntansi",
        "Perpajakan",
        "Perbankan",
        "Ekonomi Pembangunan",
        "Ekonomi Syariah",
        "Manajemen Sumber Daya Manusia",
        "Manajemen Rantai Pasok",
        "E-Commerce",
        "Investasi & Pasar Modal",
    ),
    "Hukum & Politik": (
        "Hukum Internasional",
        "Hak Asasi Manusia (HAM)",
        "Hukum Bisnis",
        "Hukum Pidana",
        "Hukum Tata Negara",
        "Hukum Lingkungan",
        "Riset Hukum",
        "Hubungan Internasional",
        "Ilmu Politik",
        "Kebijakan Publik",
        "Administrasi Publik",
        "Diplomasi",
    ),
    "Sosial & Humaniora": (
        "Psikologi",
        "Sosiologi",
        "Antropologi",
        "Sejarah",
        "Filsafat",
        "Studi Gender",
        "Pembangunan Masyarakat",
        "Studi Agama",
    ),
    "Pendidikan": (
        "Pendidikan",
        "Teknologi Pendidikan",
        "Pendidikan Anak Usia Dini",
        "Pendidikan Inklusif",
    ),
    "Kesehatan": (
        "Kedokteran",
        "Kesehatan Masyarakat",
        "Keperawatan",
        "Farmasi",
        "Gizi",
        "Kesehatan Mental",
        "Kedokteran Gigi",
        "Bioteknologi",
    ),
    "Sains": (
        "Matematika",
        "Statistika",
        "Fisika",
        "Kimia",
        "Biologi",
        "Astronomi",
        "Geologi",
    ),
    "Teknik": (
        "Teknik Sipil",
        "Teknik Mesin",
        "Teknik Elektro",
        "Teknik Industri",
        "Teknik Kimia",
        "Arsitektur",
        "Perencanaan Wilayah & Kota",
        "Energi Terbarukan",
        "Robotika",
        "Transportasi & Logistik",
    ),
    "Lingkungan & Pertanian": (
        "Ilmu Lingkungan",
        "Perubahan Iklim",
        "Pertanian",
        "Kehutanan",
        "Kelautan & Perikanan",
        "Teknologi Pangan",
    ),
    "Seni, Desain & Media": (
        "Desain Grafis",
        "Desain Produk",
        "Video Making",
        "Fotografi",
        "Animasi",
        "Film",
        "Musik",
        "Seni Rupa",
        "Fashion",
        "Content Creator",
    ),
    "Bahasa, Komunikasi & Pariwisata": (
        "Ilmu Komunikasi",
        "Jurnalistik",
        "Penulisan Kreatif",
        "Public Relations",
        "Penerjemahan",
        "Linguistik",
        "Sastra",
        "Pariwisata",
        "Perhotelan",
        "Podcast",
        "Voice Over",
    ),
}

#: Nama lain yang sering diketik -> nama resmi di daftar.
ALIAS_MINAT: dict[str, str] = {
    "ham": "Hak Asasi Manusia (HAM)",
    "hak asasi manusia": "Hak Asasi Manusia (HAM)",
    "ai": "Kecerdasan Buatan (AI)",
    "artificial intelligence": "Kecerdasan Buatan (AI)",
    "kecerdasan buatan": "Kecerdasan Buatan (AI)",
    "iot": "Internet of Things (IoT)",
    "internet of things": "Internet of Things (IoT)",
    "ui/ux": "Desain UI/UX",
    "ui ux": "Desain UI/UX",
    "ux": "Desain UI/UX",
    "data": "Analisis Data",
    "data analyst": "Analisis Data",
    "data intelligence": "Business Intelligence",
    "cyber security": "Keamanan Siber",
    "cybersecurity": "Keamanan Siber",
    "hi": "Hubungan Internasional",
    "legal research": "Riset Hukum",
    "pwk": "Perencanaan Wilayah & Kota",
    "dkv": "Desain Grafis",
    "pr": "Public Relations",
}


def _normal(teks: str) -> str:
    teks = unicodedata.normalize("NFKD", str(teks or ""))
    teks = "".join(ch for ch in teks if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", teks).strip().casefold()


def semua_minat() -> list[str]:
    return [minat for daftar in KATEGORI_MINAT.values() for minat in daftar]


_PETA: dict[str, str] = {_normal(m): m for m in semua_minat()}
_PETA.update({_normal(k): v for k, v in ALIAS_MINAT.items()})


def cocokkan_minat(teks: str) -> str | None:
    """Nama resmi minat bila `teks` ada di daftar (tidak peka huruf besar/kecil)."""
    return _PETA.get(_normal(teks))


def saring_minat(daftar: list[str] | None) -> tuple[list[str], list[str]]:
    """Pisahkan minat yang sah (nama resmi, tanpa duplikat) dan yang ditolak."""
    sah: list[str] = []
    ditolak: list[str] = []
    for item in daftar or []:
        teks = str(item or "").strip()
        if not teks:
            continue
        resmi = cocokkan_minat(teks)
        if resmi is None:
            ditolak.append(teks)
        elif resmi not in sah:
            sah.append(resmi)
    return sah, ditolak


def pilihan_minat() -> dict[str, object]:
    """Bentuk siap-kirim untuk frontend."""
    return {
        "maks": MAKS_MINAT,
        "kategori": [
            {"nama": nama, "minat": list(daftar)} for nama, daftar in KATEGORI_MINAT.items()
        ],
    }


#: Alias yang terlalu umum untuk dicari di tengah kalimat ("data" dalam
#: "ubah data saya", "hi" = sapaan). Tetap sah bila diketik sebagai nama minat.
_ALIAS_TIDAK_DIPINDAI = {"data", "hi", "pr", "ux"}


def cari_minat_dalam_teks(teks: str) -> list[tuple[int, str]]:
    """Semua minat resmi yang disebut di kalimat: [(posisi, nama_resmi)], urut posisi."""
    bersih = _normal(teks)
    ditemukan: list[tuple[int, int, str]] = []
    for kunci in sorted(_PETA, key=len, reverse=True):
        if kunci in _ALIAS_TIDAK_DIPINDAI and bersih != kunci:
            continue
        for m in re.finditer(rf"(?<![\w]){re.escape(kunci)}(?![\w])", bersih):
            if any(a <= m.start() < b or a < m.end() <= b for a, b, _ in ditemukan):
                continue
            ditemukan.append((m.start(), m.end(), _PETA[kunci]))
    hasil: list[tuple[int, str]] = []
    for awal, _, nama in sorted(ditemukan):
        if nama not in [n for _, n in hasil]:
            hasil.append((awal, nama))
    return hasil


def saran_minat(
    teks: str, *, rumpun_cadangan: list[str] | None = None, kecuali: list[str] | None = None
) -> tuple[list[str], str | None, str | None]:
    """Minat resmi yang mirip / satu rumpun dengan `teks` (untuk dropdown saran)."""
    from shared.saran_pilihan import saran

    return saran(teks, KATEGORI_MINAT, _PETA, cadangan_rumpun=rumpun_cadangan, kecuali=kecuali)


def rumpun_minat(daftar: list[str]) -> list[str]:
    """Rumpun dari minat yang sudah dipilih (untuk saran cadangan)."""
    hasil: list[str] = []
    for minat in daftar:
        for rumpun, isi in KATEGORI_MINAT.items():
            if minat in isi and rumpun not in hasil:
                hasil.append(rumpun)
    return hasil
