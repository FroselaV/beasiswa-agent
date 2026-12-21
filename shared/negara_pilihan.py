"""Daftar resmi NEGARA TUJUAN yang boleh dipilih di profil.

Dipakai chatbot perubahan profil supaya negara tujuan tidak bisa diisi asal
("planet mars", "asdf"). Nama lain yang sering diketik (USA, UK, Korea, ...)
dipetakan ke nama resmi.
"""

from __future__ import annotations

import re
import unicodedata

#: Negara tujuan maksimal per profil.
MAKS_NEGARA: int = 3

NEGARA_RESMI: tuple[str, ...] = (
    "Indonesia",
    "Amerika Serikat",
    "Inggris",
    "Australia",
    "Selandia Baru",
    "Kanada",
    "Belanda",
    "Jerman",
    "Prancis",
    "Swedia",
    "Finlandia",
    "Norwegia",
    "Denmark",
    "Irlandia",
    "Belgia",
    "Swiss",
    "Austria",
    "Italia",
    "Spanyol",
    "Hongaria",
    "Turki",
    "Jepang",
    "Korea Selatan",
    "China",
    "Taiwan",
    "Hong Kong",
    "Singapura",
    "Malaysia",
    "Thailand",
    "Brunei Darussalam",
    "Arab Saudi",
    "Uni Emirat Arab",
    "Qatar",
    "Mesir",
)

ALIAS_NEGARA: dict[str, str] = {
    "amerika": "Amerika Serikat",
    "as": "Amerika Serikat",
    "usa": "Amerika Serikat",
    "us": "Amerika Serikat",
    "united states": "Amerika Serikat",
    "america": "Amerika Serikat",
    "uk": "Inggris",
    "united kingdom": "Inggris",
    "england": "Inggris",
    "britania raya": "Inggris",
    "new zealand": "Selandia Baru",
    "nz": "Selandia Baru",
    "canada": "Kanada",
    "netherlands": "Belanda",
    "holland": "Belanda",
    "germany": "Jerman",
    "jerman barat": "Jerman",
    "perancis": "Prancis",
    "france": "Prancis",
    "sweden": "Swedia",
    "finland": "Finlandia",
    "norway": "Norwegia",
    "ireland": "Irlandia",
    "belgium": "Belgia",
    "switzerland": "Swiss",
    "italy": "Italia",
    "spain": "Spanyol",
    "hungary": "Hongaria",
    "turkiye": "Turki",
    "turkey": "Turki",
    "japan": "Jepang",
    "negeri sakura": "Jepang",
    "korea": "Korea Selatan",
    "korsel": "Korea Selatan",
    "south korea": "Korea Selatan",
    "tiongkok": "China",
    "cina": "China",
    "rrc": "China",
    "singapore": "Singapura",
    "brunei": "Brunei Darussalam",
    "saudi": "Arab Saudi",
    "saudi arabia": "Arab Saudi",
    "uea": "Uni Emirat Arab",
    "uae": "Uni Emirat Arab",
    "dubai": "Uni Emirat Arab",
    "egypt": "Mesir",
    "dalam negeri": "Indonesia",
}

#: Alias pendek yang terlalu mudah salah tangkap di tengah kalimat
#: ("as" = "seperti"); hanya dipakai bila pesan isinya memang nama negara saja.
_ALIAS_PENDEK = {"as", "us", "uk", "nz"}


def _normal(teks: str) -> str:
    teks = unicodedata.normalize("NFKD", str(teks or ""))
    teks = "".join(ch for ch in teks if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", teks).strip().casefold()


_PETA: dict[str, str] = {_normal(n): n for n in NEGARA_RESMI}
_PETA.update({_normal(k): v for k, v in ALIAS_NEGARA.items()})


def cocokkan_negara(teks: str) -> str | None:
    """Nama resmi negara bila `teks` ada di daftar (tidak peka huruf besar/kecil)."""
    return _PETA.get(_normal(teks))


def cari_negara_dalam_teks(teks: str) -> list[tuple[int, str]]:
    """Semua negara yang disebut di kalimat: [(posisi, nama_resmi)], urut posisi."""
    bersih = _normal(teks)
    ditemukan: list[tuple[int, int, str]] = []
    # Kunci terpanjang dulu: "korea selatan" menang atas "korea".
    for kunci in sorted(_PETA, key=len, reverse=True):
        if kunci in _ALIAS_PENDEK and bersih != kunci:
            # Hanya cocok bila ditulis kapital di teks asli (USA/UK), bukan "as" biasa.
            if not re.search(rf"\b{re.escape(kunci.upper())}\b", teks):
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


def pilihan_negara() -> dict[str, object]:
    return {"maks": MAKS_NEGARA, "negara": list(NEGARA_RESMI)}
