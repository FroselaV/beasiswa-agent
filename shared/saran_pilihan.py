"""Mencari PILIHAN yang mirip dari daftar resmi (minat / keterampilan).

Dipakai saat pengguna mengetik sesuatu yang tidak ada di daftar ("doraemon")
atau bertanya ("minat yang berhubungan dengan komputer apa?"). Hasilnya
ditampilkan sebagai dropdown, jadi pengguna tetap memilih dari daftar resmi.

Dua cara mencari, digabung:
1. Kata topik -> rumpun ("komputer" -> "Teknologi & Data").
2. Kemiripan tulisan ("phyton" -> "Python", "data sains" -> "Data Science").
"""

from __future__ import annotations

import difflib
import re
import unicodedata

#: Kata yang sering dipakai orang -> nama rumpun (sama untuk minat & keterampilan).
KATA_RUMPUN: dict[str, tuple[str, ...]] = {
    "Teknologi & Data": (
        "komputer", "teknologi", "it", "ti", "informatika", "program", "pemrograman",
        "coding", "koding", "software", "aplikasi", "web", "website", "internet",
        "digital", "data", "database", "ai", "robot", "jaringan", "siber", "cyber",
        "hacker", "teknik informatika", "sistem informasi", "programmer", "developer",
    ),
    "Bisnis & Ekonomi": (
        "bisnis", "ekonomi", "uang", "keuangan", "usaha", "dagang", "jualan", "jual",
        "pasar", "marketing", "manajemen", "akuntan", "akuntansi", "bank", "investasi",
        "saham", "kantor", "perusahaan", "startup",
    ),
    "Hukum & Politik": (
        "hukum", "politik", "pengacara", "advokat", "negara", "pemerintah", "kebijakan",
        "diplomat", "internasional", "undang",
    ),
    "Sosial & Humaniora": (
        "sosial", "masyarakat", "budaya", "psikologi", "sejarah", "agama", "manusia",
        "humaniora", "filsafat",
    ),
    "Pendidikan": ("pendidikan", "guru", "mengajar", "sekolah", "anak", "dosen", "tutor", "belajar"),
    "Kesehatan": (
        "kesehatan", "medis", "dokter", "kedokteran", "perawat", "rumah sakit", "obat",
        "farmasi", "gizi", "pasien", "klinik",
    ),
    "Sains": ("sains", "ilmu alam", "matematika", "fisika", "kimia", "biologi", "statistik", "lab"),
    "Teknik": (
        "teknik", "mesin", "listrik", "elektro", "sipil", "bangunan", "tambang",
        "pertambangan", "industri", "pabrik", "insinyur", "engineering", "konstruksi", "energi",
    ),
    "Lingkungan & Pertanian": (
        "lingkungan", "alam", "pertanian", "tani", "kebun", "hutan", "laut", "ikan",
        "iklim", "pangan", "hijau",
    ),
    "Seni, Desain & Media": (
        "seni", "desain", "design", "gambar", "menggambar", "kreatif", "video", "foto",
        "film", "musik", "media", "konten", "animasi", "editing",
    ),
    "Bahasa, Komunikasi & Pariwisata": (
        "bahasa", "komunikasi", "menulis", "tulisan", "bicara", "pariwisata", "wisata",
        "hotel", "jurnalis", "berita", "inggris", "asing",
    ),
    "Penelitian & Akademik": ("penelitian", "riset", "ilmiah", "jurnal", "skripsi", "akademik"),
    "Soft Skill": (
        "soft skill", "softskill", "kepemimpinan", "pemimpin", "leader", "tim", "organisasi",
        "kerja sama", "waktu", "berpikir",
    ),
}

#: Kata yang menandakan pengguna BERTANYA minta pilihan, bukan mengubah.
_KATA_TANYA = (
    "apa", "apa saja", "apa aja", "yang mana", "mana", "rekomendasi", "saran", "sarankan",
    "pilihan", "opsi", "daftar", "list", "contoh", "berhubungan", "terkait", "cocok",
    "mirip", "kayak", "seperti", "bingung", "bidang apa", "skill apa",
)


def normal(teks: str) -> str:
    teks = unicodedata.normalize("NFKD", str(teks or ""))
    teks = "".join(ch for ch in teks if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", teks).strip().casefold()


def _ada(teks: str, kata: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(kata)}(?![\w])", teks) is not None


def tampak_bertanya(teks: str) -> bool:
    """True bila pesan berupa pertanyaan/permintaan pilihan."""
    bersih = normal(teks)
    return "?" in teks or any(_ada(bersih, k) for k in _KATA_TANYA)


def rumpun_dari_teks(teks: str) -> list[str]:
    """Rumpun yang disebut lewat kata topik, urut sesuai posisi di kalimat."""
    bersih = normal(teks)
    hasil: list[tuple[int, str]] = []
    for rumpun, kata in KATA_RUMPUN.items():
        posisi = [m.start() for k in kata for m in re.finditer(rf"(?<![\w]){re.escape(k)}(?![\w])", bersih)]
        if posisi:
            hasil.append((min(posisi), rumpun))
    return [r for _, r in sorted(hasil)]


def mirip_tulisan(teks: str, peta: dict[str, str], n: int = 6) -> list[str]:
    """Nama resmi yang tulisannya mirip `teks` (salah ketik / sebagian kata)."""
    bersih = normal(teks)
    if len(bersih) < 2:
        return []
    hasil: list[str] = []

    def tambah(nama: str) -> None:
        if nama not in hasil:
            hasil.append(nama)

    for kunci in difflib.get_close_matches(bersih, list(peta), n=n, cutoff=0.72):
        tambah(peta[kunci])
    # Setiap kata (>=4 huruf) yang muncul di nama resmi: "data sains" -> Data Science.
    for kata in (k for k in re.findall(r"[\w+#/]+", bersih) if len(k) >= 4):
        for kunci, nama in peta.items():
            if _ada(kunci, kata) or difflib.SequenceMatcher(None, kata, kunci).ratio() >= 0.85:
                tambah(nama)
    return hasil[:n]


def saran(
    teks: str,
    kategori: dict[str, tuple[str, ...]],
    peta: dict[str, str],
    *,
    cadangan_rumpun: list[str] | None = None,
    kecuali: list[str] | None = None,
    n: int = 16,
) -> tuple[list[str], str | None, str | None]:
    """Pilihan dari daftar resmi + rumpun + ASAL saran (untuk judul dropdown).

    Asal saran: "tulisan" (mirip ketikan), "topik" (kata topik di kalimat),
    "cadangan" (rumpun minat pengguna sekarang; ketikannya TIDAK berhubungan
    dengan rumpun itu, jadi judul tidak boleh bilang "mirip").
    """
    buang = set(kecuali or [])
    hasil: list[str] = []
    rumpun_dipakai: str | None = None
    asal: str | None = None

    for nama in mirip_tulisan(teks, peta):
        if nama not in buang and nama not in hasil:
            hasil.append(nama)
            asal = "tulisan"
    for jenis, sumber in (("topik", rumpun_dari_teks(teks)), ("cadangan", cadangan_rumpun or [])):
        for rumpun in sumber:
            if rumpun not in kategori:
                continue
            rumpun_dipakai = rumpun_dipakai or rumpun
            asal = "topik" if jenis == "topik" else (asal or jenis)
            for nama in kategori[rumpun]:
                if nama not in buang and nama not in hasil:
                    hasil.append(nama)
        if hasil:
            break
    return hasil[:n], rumpun_dipakai, asal
