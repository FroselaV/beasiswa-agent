"""Utilitas kecil yang dipakai di banyak modul."""

from __future__ import annotations

import re
from datetime import date, datetime

from shared.constants import AGENT_LABELS

_SPASI_RE = re.compile(r"\s+")
_BUKAN_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize(text: str | None) -> str:
    """Huruf kecil, spasi dirapikan, tanda baca dibuang."""
    if not text:
        return ""
    return _SPASI_RE.sub(" ", str(text).lower()).strip()


def slugify(text: str | None) -> str:
    """Buat kunci stabil dari teks (mis. judul beasiswa)."""
    if not text:
        return ""
    return _BUKAN_ALNUM_RE.sub("-", normalize(text)).strip("-")


def agent_label(name: str | None) -> str:
    if not name:
        return "Agent"
    return AGENT_LABELS.get(str(name), str(name))


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def today() -> date:
    return date.today()


def days_until(deadline: str | None) -> int | None:
    """Selisih hari menuju deadline ISO (YYYY-MM-DD). None bila tidak valid."""
    if not deadline:
        return None
    try:
        target = datetime.fromisoformat(str(deadline)[:10]).date()
    except ValueError:
        return None
    return (target - date.today()).days


def rupiah(amount: int | float | None) -> str:
    if not amount:
        return "-"
    return "Rp " + f"{int(amount):,}".replace(",", ".")


def token_overlap(left: list[str], right: list[str]) -> float:
    """Kemiripan dua himpunan kata (Jaccard) -- dasar content-based filtering."""
    kiri = {normalize(item) for item in left if normalize(item)}
    kanan = {normalize(item) for item in right if normalize(item)}
    if not kiri or not kanan:
        return 0.0
    irisan = kiri & kanan
    gabungan = kiri | kanan
    return len(irisan) / len(gabungan)


def split_list(text: str | None) -> list[str]:
    """'a, b; c' -> ['a', 'b', 'c']."""
    if not text:
        return []
    potongan = re.split(r"[,;/|]+", str(text))
    return [item.strip() for item in potongan if item.strip()]


#: Konversi kasar TOEFL ITP -> IELTS (dipakai Agent 1 & 2 untuk cek syarat bahasa).
ITP_TO_IELTS: list[tuple[int, float]] = [
    (400, 4.0), (450, 5.0), (480, 5.5), (500, 6.0),
    (525, 6.0), (550, 6.5), (580, 7.0), (600, 7.5),
]


def estimasi_ielts(itp: int | float | None) -> float | None:
    """Perkiraan IELTS dari skor TOEFL ITP. None bila belum ada skor."""
    if not itp:
        return None
    hasil = 4.0
    for ambang, ielts in ITP_TO_IELTS:
        if float(itp) >= ambang:
            hasil = ielts
    return hasil


def kata_beririsan(kiri: list[str], kanan: list[str]) -> float:
    """Jaccard berbasis awalan kata (5 huruf).

    Dipakai content-based filtering: "informasi" dan "informatika" dianggap
    beririsan karena berbagi awalan "infor", sehingga jurusan "Sistem
    Informasi" tetap cocok dengan bidang "Teknik Informatika".
    """
    def potong_kata(daftar: list[str]) -> set[str]:
        hasil: set[str] = set()
        for item in daftar:
            for kata in normalize(item).split():
                if len(kata) >= 4:
                    hasil.add(kata[:5])
        return hasil

    a = potong_kata(kiri)
    b = potong_kata(kanan)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


#: Kata yang terlalu umum untuk dipakai mencocokkan nama kampus/beasiswa.
#: Tanpa daftar ini, "Universitas Tidak Ada" akan cocok dengan kampus apa pun.
STOPWORDS_PENCARIAN: frozenset[str] = frozenset(
    {
        "universitas", "institut", "politeknik", "akademi", "sekolah", "kampus",
        "ilmu",  # supaya "Ilmu Hukum" tidak cocok dengan "Ilmu Komputer"
        "program", "studi", "prodi", "jurusan", "fakultas", "beasiswa",
        "nasional", "internasional", "swasta", "negeri", "tinggi",
        "tidak", "ada", "untuk", "dengan", "yang", "dari", "pada", "dalam",
        "dan", "atau", "saya", "mau", "ingin", "tolong", "apa", "saja",
    }
)


#: Kata bilangan Indonesia yang lazim dipakai user.
ANGKA_KATA: dict[str, int] = {
    "satu": 1,
    "dua": 2,
    "tiga": 3,
    "empat": 4,
    "lima": 5,
    "enam": 6,
    "tujuh": 7,
    "delapan": 8,
    "sembilan": 9,
    "sepuluh": 10,
}

#: Kata benda yang biasanya mengikuti bilangan ("5 beasiswa", "lima kampus").
KATA_BENDA = ("beasiswa", "kampus", "prodi", "program studi", "sertifikasi", "kursus", "saran")


def batas_diminta(teks: str) -> int | None:
    """Baca jumlah yang diminta user, mis. "rekomendasi 5 beasiswa" -> 5.

    Mengembalikan None bila user tidak menyebut jumlah, supaya pemanggil bisa
    memakai nilai bawaan.
    """
    if not teks:
        return None

    isi = normalize(teks)

    # Angka: hanya 1-10 yang masuk akal untuk daftar rekomendasi.
    for potong in re.findall(r"\b(\d{1,2})\b", isi):
        nilai = int(potong)
        if 1 <= nilai <= 10:
            return nilai

    # Kata bilangan: "lima beasiswa", "tiga kampus".
    for kata, nilai in ANGKA_KATA.items():
        if re.search(rf"\b{kata}\s+(\w+\s*){{0,2}}({'|'.join(KATA_BENDA)})", isi):
            return nilai
        if re.search(rf"({'|'.join(KATA_BENDA)})\s+(\w+\s*){{0,2}}\b{kata}\b", isi):
            return nilai

    return None


def kata_pencarian(text: str | None) -> list[str]:
    """Kata bermakna untuk pencocokan longgar (stopwords dibuang)."""
    return [
        kata
        for kata in normalize(text).split()
        if len(kata) > 3 and kata not in STOPWORDS_PENCARIAN
    ]


def inisial(text: str | None) -> str:
    """'Universitas Internasional Batam' -> 'uib' (untuk pencocokan singkatan)."""
    return "".join(kata[0] for kata in normalize(text).split() if kata)


