"""Chatbot PERUBAHAN PROFIL setelah profil dikunci.

Profil yang sudah disimpan dikunci. Perubahan hanya bisa diajukan lewat chatbot
ini, dan TIDAK bisa sembarangan:

1. Hanya bagian tertentu yang boleh diubah (negara tujuan, bidang minat,
   jenjang yang dicari, keterampilan, pengalaman & prestasi). Data akademik
   resmi (nama, kampus, jurusan, semester, IPK, skor bahasa Inggris) ditolak.
2. Nilai baru harus ada di daftar resmi (negara & minat) dan lolos batas
   (maks 3 negara, maks 5 minat, level keterampilan 1-5, tahun masuk akal).
3. Chatbot hanya MENGUSULKAN. Perubahan baru disimpan setelah pengguna
   menekan tombol konfirmasi.
4. Maksimal BATAS_HARIAN perubahan dalam 24 jam, dan semua perubahan dicatat.

Pesan dipahami dengan aturan kata kunci. Bila aturan tidak paham dan LLM aktif,
LLM hanya diminta MENGEKSTRAK maksud (JSON); hasilnya tetap divalidasi aturan
yang sama, jadi LLM tidak bisa mengubah data di luar aturan.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any

from backend.db import repositories as repo
from shared.keterampilan_pilihan import (
    cari_keterampilan_dalam_teks,
    cocokkan_keterampilan,
    nilai_keterampilan,
    periksa_format,
    saran_keterampilan,
)
from shared.minat_pilihan import (
    MAKS_MINAT,
    cari_minat_dalam_teks,
    cocokkan_minat,
    rumpun_minat,
    saran_minat,
)
from shared.negara_pilihan import MAKS_NEGARA, cari_negara_dalam_teks, cocokkan_negara
from shared.saran_pilihan import tampak_bertanya
from shared.schemas import Experience, Skill, StudentProfile
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Perubahan maksimal per 24 jam (supaya profil tidak diubah-ubah seenaknya).
BATAS_HARIAN = 5
#: Usulan kedaluwarsa bila tidak dikonfirmasi dalam waktu ini.
USULAN_BERLAKU_MENIT = 30
MAKS_KETERAMPILAN = 10
MAKS_PENGALAMAN = 15

LABEL_BAGIAN = {
    "negara": "Negara tujuan",
    "minat": "Bidang minat",
    "jenjang": "Jenjang yang dicari",
    "keterampilan": "Keterampilan",
    "pengalaman": "Pengalaman & prestasi",
}

#: Bagian yang TIDAK boleh diubah lewat chatbot, beserta alasannya.
BAGIAN_TERKUNCI: dict[str, tuple[tuple[str, ...], str]] = {
    "IPK / nilai rapor": (
        ("ipk", "gpa", "nilai rapor", "rata-rata rapor", "rata rata rapor", "rapor"),
        "IPK/nilai adalah data akademik resmi dan dipakai untuk menilai kelayakan beasiswa.",
    ),
    "skor bahasa Inggris": (
        ("toefl", "ielts", "skor inggris", "skor bahasa inggris", "nilai toefl", "toeic"),
        "skor tes bahasa Inggris harus sesuai sertifikat resmi.",
    ),
    "nama": (("nama", "name"), "identitas tidak boleh diubah setelah dikunci."),
    "email": (("email", "e-mail"), "identitas tidak boleh diubah setelah dikunci."),
    "universitas": (
        ("universitas", "kampus asal", "kampusku", "kampus saya", "perguruan tinggi"),
        "kampus asal adalah data akademik resmi.",
    ),
    "jurusan": (("jurusan", "prodi", "program studi", "major"), "jurusan adalah data akademik resmi."),
    "semester": (("semester",), "semester adalah data akademik resmi."),
    "status": (
        ("status mahasiswa", "status saya", "jadi lulusan", "jadi mahasiswa", "jadi profesional"),
        "status pendidikan adalah data akademik resmi.",
    ),
}

_KATA_BAGIAN: dict[str, tuple[str, ...]] = {
    "negara": ("negara", "kuliah di", "kuliah ke", "studi di", "sekolah di", "tujuan"),
    "minat": ("minat", "bidang", "peminatan", "interest"),
    "jenjang": ("jenjang", "s1", "s2", "s3", "sarjana", "magister", "master", "doktor", "phd"),
    "keterampilan": ("keterampilan", "skill", "kemampuan", "keahlian"),
    "pengalaman": (
        "pengalaman", "prestasi", "organisasi", "lomba", "juara", "magang", "kerja",
        "kepanitiaan", "relawan", "volunteer", "kegiatan", "sertifikat", "penghargaan",
    ),
}

_HAPUS = ("hapus", "buang", "hilangkan", "keluarkan", "copot", "tidak jadi", "gak jadi",
          "ga jadi", "nggak jadi", "batalkan", "kurangi", "delete", "remove")
_GANTI = ("aja", "saja", "ganti", "ubah", "jadi", "menjadi", "pindah", "tukar", "ganti ke", "diganti",
          "replace", "change", "update", "perbarui")
_TAMBAH = ("tambah", "tambahkan", "tambahin", "masukkan", "masukin", "juga", "add", "plus")

_PEMISAH_GANTI = re.compile(r"\b(jadi|menjadi|dengan|ke|kepada|diganti)\b")
_TINGKAT_PRESTASI = ("internasional", "nasional", "wilayah", "provinsi", "lokal", "kampus")


class _DenganPilihan(Exception):
    """Pesan untuk pengguna + (opsional) dropdown pilihan dari daftar resmi."""

    def __init__(self, pesan: str, pilihan: dict[str, Any] | None = None) -> None:
        super().__init__(pesan)
        self.pilihan = pilihan


class TidakPaham(_DenganPilihan):
    """Pesan tidak bisa dipahami sebagai permintaan perubahan."""


class Ditolak(_DenganPilihan):
    """Permintaan dipahami tetapi melanggar aturan."""


class PerluPilih(_DenganPilihan):
    """Pengguna bertanya / perlu memilih dulu dari dropdown."""


def _judul_saran(jenis: str, rumpun: str | None, asal: str | None) -> str:
    """Judul dropdown yang jujur soal asal sarannya."""
    if asal == "tulisan":
        return f"{jenis} yang tulisannya mirip"
    if asal == "cadangan" and rumpun:
        # Ketikannya tidak cocok dengan apa pun: tawarkan dari rumpun minatnya sekarang.
        return f"{jenis} lain sesuai minatmu sekarang ({rumpun})"
    if rumpun:
        return f"{jenis} rumpun {rumpun}"
    return f"Pilihan {jenis.lower()}"


def _pilihan(bagian: str, aksi: str, opsi: list[str], judul: str) -> dict[str, Any] | None:
    """Dropdown pilihan untuk frontend. Memilih = mengirim perintah baku ke bot."""
    if not opsi:
        return None
    return {
        "bagian": bagian,
        "aksi": "ganti" if aksi == "ganti" else "tambah",
        "judul": judul,
        "opsi": opsi,
        "pakai_level": bagian == "keterampilan",
    }


# ─────────────────────────────────────────────────────────────────
# Bantuan umum
# ─────────────────────────────────────────────────────────────────
def _ada(teks: str, kata: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", teks) for k in kata)


def _aksi(teks: str) -> str:
    if _ada(teks, _HAPUS):
        return "hapus"
    if _ada(teks, _TAMBAH):
        return "tambah"
    if _ada(teks, _GANTI):
        return "ganti"
    return "tambah"


def _profil(student_id: str | None) -> StudentProfile:
    profil = repo.get_student(student_id)
    if profil is None or not profil.id:
        raise Ditolak("Profil belum ada. Isi dan simpan profil dulu.")
    if not profil.locked_at:
        raise Ditolak(
            "Profil belum dikunci, jadi masih bisa diubah langsung lewat form di kiri."
        )
    return profil


def _negara_profil(profil: StudentProfile) -> list[str]:
    if profil.destination_countries:
        return list(profil.destination_countries)
    return [profil.destination_country] if profil.destination_country else []


def kuota(student_id: str) -> dict[str, int]:
    sejak = (datetime.now() - timedelta(hours=24)).replace(microsecond=0).isoformat()
    terpakai = repo.count_profile_changes_since(student_id, sejak)
    return {"batas": BATAS_HARIAN, "terpakai": terpakai, "sisa": max(0, BATAS_HARIAN - terpakai)}


def _daftar(nilai: list[str]) -> str:
    return ", ".join(nilai) if nilai else "(kosong)"


def _ringkas_skill(daftar: list[dict[str, Any]]) -> list[str]:
    return [f"{s['name']} (level {s['level']})" for s in daftar]


def _ringkas_exp(daftar: list[dict[str, Any]]) -> list[str]:
    return [
        " · ".join(str(x) for x in (e.get("title"), e.get("level"), e.get("year")) if x)
        for e in daftar
    ]


# ─────────────────────────────────────────────────────────────────
# Memahami pesan -> {bagian, sesudah}
# ─────────────────────────────────────────────────────────────────
def _cek_terkunci(teks: str) -> None:
    for nama, (kata, alasan) in BAGIAN_TERKUNCI.items():
        if _ada(teks, kata):
            raise Ditolak(
                f"Maaf, **{nama}** tidak bisa diubah lewat chatbot karena {alasan} "
                "Bila datanya memang salah, minta admin/dosen untuk membuka kunci profil."
            )


def _tentukan_bagian(teks: str, asli: str) -> str | None:
    if _ada(teks, _KATA_BAGIAN["keterampilan"]) or _RE_LEVEL.search(teks):
        return "keterampilan"
    if _ada(teks, _KATA_BAGIAN["pengalaman"]):
        return "pengalaman"
    if _ada(teks, _KATA_BAGIAN["minat"]):
        return "minat"
    if _ada(teks, _KATA_BAGIAN["negara"]) or cari_negara_dalam_teks(asli):
        return "negara"
    if _ada(teks, _KATA_BAGIAN["jenjang"]) or _ada(teks, ("otomatis",)):
        return "jenjang"
    if cari_minat_dalam_teks(asli):
        return "minat"
    return None


def _ubah_daftar(
    lama: list[str], ditemukan: list[tuple[int, str]], teks: str, aksi: str, nama: str
) -> list[str]:
    """Terapkan tambah/hapus/ganti pada daftar negara atau minat."""
    nilai = [n for _, n in ditemukan]
    if not nilai:
        raise TidakPaham(f"Saya tidak menemukan {nama} yang dimaksud di pesanmu.")

    if aksi == "hapus":
        tidak_ada = [n for n in nilai if n not in lama]
        if tidak_ada and len(tidak_ada) == len(nilai):
            raise Ditolak(f"{_daftar(tidak_ada)} memang tidak ada di {nama} kamu.")
        return [n for n in lama if n not in nilai]

    if aksi == "ganti":
        # "ganti Amerika Serikat jadi Jepang": yang disebut SEBELUM kata "jadi"
        # dan memang ada di profil diganti dengan yang disebut SESUDAHNYA.
        pemisah = _PEMISAH_GANTI.search(normalize(teks))
        if pemisah:
            sebelum = [n for pos, n in ditemukan if pos < pemisah.start() and n in lama]
            sesudah = [n for pos, n in ditemukan if pos >= pemisah.start()]
            if sebelum and sesudah:
                hasil = list(lama)
                for i, n in enumerate(sebelum):
                    idx = hasil.index(n)
                    hasil[idx] = sesudah[min(i, len(sesudah) - 1)]
                for n in sesudah[len(sebelum):]:
                    hasil.append(n)
                return list(dict.fromkeys(hasil))
        # "ganti negara tujuan ke Jepang" -> seluruh daftar diganti.
        return list(dict.fromkeys(nilai))

    return list(dict.fromkeys([*lama, *nilai]))


def _pahami_negara(profil: StudentProfile, teks: str, asli: str) -> dict[str, Any]:
    lama = _negara_profil(profil)
    ditemukan = cari_negara_dalam_teks(asli)
    if not ditemukan:
        raise Ditolak(
            "Negara itu tidak ada di daftar negara tujuan yang tersedia. "
            "Contoh yang tersedia: Jepang, Korea Selatan, Inggris, Australia, Belanda, Jerman."
        )
    baru = _ubah_daftar(lama, ditemukan, asli, _aksi(teks), "negara tujuan")
    if len(baru) > MAKS_NEGARA:
        raise Ditolak(
            f"Negara tujuan maksimal {MAKS_NEGARA}. Hapus salah satu dulu, atau pakai "
            f"\"ganti <negara lama> jadi <negara baru>\". Sekarang: {_daftar(lama)}."
        )
    return {"bagian": "negara", "sebelum": lama, "sesudah": baru}


def _pahami_minat(profil: StudentProfile, teks: str, asli: str) -> dict[str, Any]:
    lama = list(profil.field_interest)
    ditemukan = cari_minat_dalam_teks(asli)
    if not ditemukan:
        opsi, rumpun, asal = saran_minat(asli, rumpun_cadangan=rumpun_minat(lama), kecuali=lama)
        aksi = "tambah" if _aksi(teks) == "hapus" else _aksi(teks)
        judul = _judul_saran("Bidang minat", rumpun, asal)
        pilihan = _pilihan("minat", aksi, opsi, judul)
        if tampak_bertanya(asli) and pilihan:
            raise PerluPilih(
                f"Ini pilihan **{judul.lower()}**. Pilih satu dari dropdown, lalu tekan **Pakai**.",
                pilihan,
            )
        nama = _nama_bebas(asli, (*_KATA_BAGIAN["minat"], *_TAMBAH, *_GANTI, *_KATA_SAMBUNG, "ke"))
        sebut = f"\"{nama}\"" if nama and len(nama) <= 40 else "Bidang minat itu"
        raise Ditolak(
            f"{sebut} tidak ada di daftar resmi bidang minat. "
            + (("Pilih yang mirip dari dropdown di bawah." if asal != "cadangan" else "Tidak ada yang mirip, tapi kamu bisa pilih dari dropdown di bawah.") if pilihan
               else "Tulis nama minat yang ada di daftar, misalnya \"Data Science\" atau \"Keamanan Siber\"."),
            pilihan,
        )
    baru = _ubah_daftar(lama, ditemukan, asli, _aksi(teks), "bidang minat")
    if len(baru) > MAKS_MINAT:
        raise Ditolak(
            f"Bidang minat maksimal {MAKS_MINAT}. Hapus salah satu dulu. "
            f"Sekarang: {_daftar(lama)}."
        )
    if not baru:
        raise Ditolak("Minimal harus ada 1 bidang minat.")
    return {"bagian": "minat", "sebelum": lama, "sesudah": baru}


def _pahami_jenjang(profil: StudentProfile, teks: str) -> dict[str, Any]:
    peta = {"s1": "S1", "sarjana": "S1", "s2": "S2", "magister": "S2", "master": "S2",
            "s3": "S3", "doktor": "S3", "phd": "S3"}
    pilihan = [v for k, v in peta.items() if _ada(teks, (k,))]
    if _ada(teks, ("otomatis", "auto")):
        baru = ""
    elif pilihan:
        baru = pilihan[-1]
    else:
        raise TidakPaham("Sebutkan jenjangnya: S1, S2, S3, atau otomatis.")
    return {"bagian": "jenjang", "sebelum": profil.target_degree or "", "sesudah": baru}


_RE_LEVEL = re.compile(
    r"\b(?:level|lv|tingkat|nilai)\s*(\d+)\b|\b(\d+)\s*/\s*5\b|"
    r"\blevel\b.*?\b(?:jadi|menjadi|ke)\s*(\d+)\b"
)


def _nama_bebas(teks: str, buang: tuple[str, ...]) -> str:
    """Ambil nama keterampilan/kegiatan dari sisa kalimat."""
    hasil = teks
    for kata in sorted(buang, key=len, reverse=True):
        hasil = re.sub(rf"(?<![\w]){re.escape(kata)}(?![\w])", " ", hasil, flags=re.I)
    hasil = re.sub(r"[\"'`]", "", hasil)
    return re.sub(r"\s+", " ", hasil).strip(" ,.:;-")


_KATA_SAMBUNG = ("saya", "aku", "ku", "tolong", "dong", "ya", "yang", "untuk", "di", "pada",
                 "profil", "profile", "baru", "punya", "mau", "ingin", "pengen", "pls", "please")


def _pahami_keterampilan(profil: StudentProfile, teks: str, asli: str) -> dict[str, Any]:
    lama = [s.model_dump() for s in profil.skills]
    aksi = _aksi(teks)
    m = _RE_LEVEL.search(teks)
    level = int(next(g for g in m.groups() if g)) if m else None
    if level is not None and not 1 <= level <= 5:
        raise Ditolak("Level keterampilan harus 1 sampai 5.")

    # Keterampilan yang sudah ada dan disebut di pesan.
    disebut = [s for s in lama if re.search(rf"(?<![\w]){re.escape(normalize(s['name']))}(?![\w])", teks)]

    if aksi == "hapus":
        if not disebut:
            raise Ditolak(f"Keterampilan itu tidak ada di profil. Sekarang: {_daftar(_ringkas_skill(lama))}.")
        nama = {s["name"] for s in disebut}
        return {"bagian": "keterampilan", "sebelum": lama, "sesudah": [s for s in lama if s["name"] not in nama]}

    if disebut and (aksi == "ganti" or level is not None):
        if level is None:
            raise TidakPaham("Mau diubah ke level berapa? Contoh: \"ubah level SQL jadi 4\".")
        baru = [{**s, "level": level} if s in disebut else s for s in lama]
        return {"bagian": "keterampilan", "sebelum": lama, "sesudah": baru}

    tanpa_level = _RE_LEVEL.sub(" ", asli)
    punya = [s["name"] for s in lama]
    opsi, rumpun, asal = saran_keterampilan(
        tanpa_level, rumpun_cadangan=rumpun_minat(list(profil.field_interest)), kecuali=punya
    )
    judul = _judul_saran("Keterampilan", rumpun, asal)
    pilihan = _pilihan("keterampilan", "tambah", opsi, judul)

    resmi = cari_keterampilan_dalam_teks(tanpa_level)
    if resmi:
        nama = resmi[0]
    else:
        if tampak_bertanya(asli) and pilihan:
            raise PerluPilih(
                f"Ini pilihan **{judul.lower()}**. Pilih satu dari dropdown, atur levelnya, "
                "lalu tekan **Pakai**.",
                pilihan,
            )
        nama = _nama_bebas(
            tanpa_level,
            (*_KATA_BAGIAN["keterampilan"], *_TAMBAH, *_GANTI, *_KATA_SAMBUNG, "dengan", "level"),
        )
        if not nama:
            raise TidakPaham(
                "Sebutkan nama keterampilannya. Contoh: \"tambah skill Python level 4\".", pilihan
            )
        alasan = periksa_format(nama)
        if alasan:
            raise Ditolak(
                alasan + (" Pilih yang ada di daftar lewat dropdown di bawah." if pilihan else ""), pilihan
            )
        nama = cocokkan_keterampilan(nama) or (nama.title() if nama.islower() else nama)
    if any(normalize(s["name"]) == normalize(nama) for s in lama):
        raise Ditolak(f"{nama} sudah ada. Untuk mengubah levelnya: \"ubah level {nama} jadi 4\".")
    if len(lama) >= MAKS_KETERAMPILAN:
        raise Ditolak(f"Keterampilan maksimal {MAKS_KETERAMPILAN}. Hapus salah satu dulu.")
    baru = [*lama, {"name": nama, "level": level or 3}]
    hasil: dict[str, Any] = {"bagian": "keterampilan", "sebelum": lama, "sesudah": baru}
    if not cocokkan_keterampilan(nama):
        # Di luar daftar: masih harus lolos penilaian "masuk akal" (lihat usulkan()).
        hasil["kustom"] = nama
        hasil["pilihan"] = pilihan
    return hasil


def _pahami_pengalaman(profil: StudentProfile, teks: str, asli: str) -> dict[str, Any]:
    lama = [e.model_dump() for e in profil.experiences]
    aksi = _aksi(teks)
    if aksi == "hapus":
        disebut = [e for e in lama if normalize(e["title"]) and normalize(e["title"]) in teks]
        if not disebut:
            raise Ditolak(f"Pengalaman itu tidak ditemukan. Sekarang: {_daftar(_ringkas_exp(lama))}.")
        return {"bagian": "pengalaman", "sebelum": lama, "sesudah": [e for e in lama if e not in disebut]}

    tahun_skrg = datetime.now().year
    tahun = None
    m = re.search(r"\b(19|20)\d{2}\b", asli)
    if m:
        tahun = int(m.group(0))
        if not 2000 <= tahun <= tahun_skrg:
            raise Ditolak(f"Tahun {tahun} tidak masuk akal (harus 2000 sampai {tahun_skrg}).")

    if _ada(teks, ("juara", "lomba", "prestasi", "penghargaan", "medali", "finalis")):
        jenis = "prestasi"
    elif _ada(teks, ("organisasi", "himpunan", "bem", "ukm", "ketua", "anggota")):
        jenis = "organisasi"
    elif _ada(teks, ("magang", "kerja", "internship", "part time")):
        jenis = "kerja"
    else:
        jenis = "kegiatan"
    level = next((t for t in _TINGKAT_PRESTASI if _ada(teks, (t,))), None)
    if level == "provinsi":
        level = "wilayah"
    if level == "kampus":
        level = "lokal"

    judul = _nama_bebas(
        re.sub(r"\b(19|20)\d{2}\b", " ", asli),
        (*_TAMBAH, *_GANTI, *_KATA_SAMBUNG, "pengalaman", "prestasi", "tingkat", "tahun",
         "kegiatan", "dengan"),
    )
    if len(judul) < 4 or not re.search(r"[A-Za-z]{3}", judul):
        raise TidakPaham(
            "Sebutkan nama kegiatannya. Contoh: \"tambah prestasi juara 2 lomba UI/UX nasional 2025\"."
        )
    if len(judul) > 80:
        raise Ditolak("Nama kegiatan terlalu panjang. Ringkas jadi maksimal 80 karakter.")
    if len(lama) >= MAKS_PENGALAMAN:
        raise Ditolak(f"Pengalaman maksimal {MAKS_PENGALAMAN}. Hapus salah satu dulu.")
    item = Experience(kind=jenis, title=judul[:1].upper() + judul[1:], year=tahun, level=level).model_dump()
    return {"bagian": "pengalaman", "sebelum": lama, "sesudah": [*lama, item]}


def pahami(profil: StudentProfile, pesan: str) -> dict[str, Any]:
    """Ubah pesan menjadi usulan {bagian, sebelum, sesudah} atau lempar Ditolak/TidakPaham."""
    teks = normalize(pesan)
    bagian = _tentukan_bagian(teks, pesan)
    if bagian is None:
        _cek_terkunci(teks)
        raise TidakPaham("Bagian profil yang ingin diubah belum jelas.")
    # Bagian yang boleh disebut, tetapi pesan juga minta ubah data terkunci
    # ("ubah IPK dan negara") -> tolak semuanya supaya tidak setengah jalan.
    _cek_terkunci(re.sub(r"\bnegara\b|\btujuan\b", " ", teks) if bagian != "negara" else teks)

    if bagian == "negara":
        return _pahami_negara(profil, teks, pesan)
    if bagian == "minat":
        return _pahami_minat(profil, teks, pesan)
    if bagian == "jenjang":
        return _pahami_jenjang(profil, teks)
    if bagian == "keterampilan":
        return _pahami_keterampilan(profil, teks, pesan)
    return _pahami_pengalaman(profil, teks, pesan)


# ─────────────────────────────────────────────────────────────────
# LLM: hanya untuk MEMAHAMI kalimat yang aturan tidak paham
# ─────────────────────────────────────────────────────────────────
SISTEM_EKSTRAK = """Kamu pengurai permintaan perubahan profil beasiswa.
Ubah pesan pengguna menjadi SATU kalimat perintah baku berbahasa Indonesia, salah satu pola:
- "tambah negara <nama negara>" / "hapus negara <nama>" / "ganti negara <lama> jadi <baru>"
- "tambah minat <nama minat>" / "hapus minat <nama>" / "ganti minat <lama> jadi <baru>"
- "ubah jenjang jadi <S1|S2|S3|otomatis>"
- "tambah skill <nama> level <1-5>" / "ubah level <nama> jadi <1-5>" / "hapus skill <nama>"
- "tambah prestasi <judul> <tingkat> <tahun>" / "tambah pengalaman <judul> <tahun>"
Jika pengguna ingin mengubah IPK, TOEFL/IELTS, nama, email, kampus, jurusan, atau semester,
balas persis: TERKUNCI <nama data>.
Jika bukan permintaan perubahan profil, balas persis: TIDAK.
Balas HANYA satu baris, tanpa penjelasan."""


async def _pahami_dengan_llm(profil: StudentProfile, pesan: str) -> dict[str, Any] | None:
    try:
        from shared.llm import get_llm

        llm = get_llm()
        if not llm.is_configured:
            return None
        balasan = (await llm.complete(system=SISTEM_EKSTRAK, user=pesan[:400]) or "").strip()
    except Exception:  # noqa: BLE001 - LLM tidak boleh menggagalkan chatbot
        logger.warning("LLM gagal menguraikan permintaan perubahan profil.", exc_info=True)
        return None
    baris = balasan.splitlines()[0].strip().strip('"') if balasan else ""
    if not baris or baris.upper().startswith("TIDAK"):
        return None
    if baris.upper().startswith("TERKUNCI"):
        _cek_terkunci(normalize(baris[8:]))
        raise Ditolak("Data itu tidak bisa diubah lewat chatbot karena merupakan data resmi.")
    try:
        # Hasil LLM diperiksa ulang oleh aturan yang sama.
        return pahami(profil, baris)
    except TidakPaham:
        return None


# ─────────────────────────────────────────────────────────────────
# API publik
# ─────────────────────────────────────────────────────────────────
def _bantuan(alasan: str | None = None) -> str:
    awal = f"{alasan} " if alasan else ""
    return (
        f"{awal}Yang bisa diubah lewat chat:\n"
        "- **Negara tujuan** (maks 3, dari daftar): \"ganti Amerika Serikat jadi Jepang\"\n"
        "- **Bidang minat** (maks 5, dari 106 daftar): \"tambah minat Data Science\"\n"
        "- **Jenjang dicari**: \"ubah jenjang jadi S2\"\n"
        "- **Keterampilan** (level 1-5, dari daftar atau tambahan sendiri yang masuk akal): "
        "\"tambah skill Python level 4\", \"ubah level SQL jadi 4\", \"skill apa yang cocok buat teknik?\"\n"
        "- **Pengalaman & prestasi**: \"tambah prestasi juara 2 lomba UI/UX nasional 2025\"\n\n"
        "IPK, skor TOEFL, nama, kampus, jurusan, dan semester **tidak bisa** diubah."
    )


def _teks_usulan(bagian: str, sebelum: Any, sesudah: Any) -> str:
    if bagian in {"negara", "minat"}:
        return f"{_daftar(sebelum)} → {_daftar(sesudah)}"
    if bagian == "jenjang":
        return f"{sebelum or 'Otomatis'} → {sesudah or 'Otomatis'}"
    if bagian == "keterampilan":
        return f"{_daftar(_ringkas_skill(sebelum))} → {_daftar(_ringkas_skill(sesudah))}"
    tambah = [e for e in sesudah if e not in sebelum]
    hapus = [e for e in sebelum if e not in sesudah]
    if tambah:
        return "tambah: " + _daftar(_ringkas_exp(tambah))
    return "hapus: " + _daftar(_ringkas_exp(hapus))


async def usulkan(pesan: str, student_id: str | None = None) -> dict[str, Any]:
    """Pahami pesan dan buat USULAN perubahan (belum disimpan ke profil)."""
    teks = (pesan or "").strip()
    try:
        profil = _profil(student_id)
    except Ditolak as exc:
        return {"status": "ditolak", "answer": str(exc)}
    jatah = kuota(profil.id or "")

    if not teks or re.search(r"^(halo|hai|hi|help|bantuan|bisa apa|aturan)\b", normalize(teks)):
        return {"status": "info", "answer": _bantuan(), "kuota": jatah}
    if re.search(r"riwayat|histori|history|log perubahan", normalize(teks)):
        daftar = repo.list_profile_changes(profil.id or "", limit=5)
        if not daftar:
            return {"status": "info", "answer": "Belum ada perubahan profil.", "kuota": jatah}
        baris = "\n".join(
            f"- {(d['diterapkan_at'] or '')[:16].replace('T', ' ')} · "
            f"**{LABEL_BAGIAN.get(d['bagian'], d['bagian'])}**: {d['ringkas']}"
            for d in daftar
        )
        return {"status": "info", "answer": f"Riwayat perubahan profil:\n{baris}", "kuota": jatah}

    if jatah["sisa"] <= 0:
        return {
            "status": "ditolak",
            "answer": f"Batas {BATAS_HARIAN} perubahan dalam 24 jam sudah habis. Coba lagi besok.",
            "kuota": jatah,
        }

    try:
        try:
            hasil = pahami(profil, teks)
        except TidakPaham:
            hasil = await _pahami_dengan_llm(profil, teks)
            if hasil is None:
                raise
    except PerluPilih as exc:
        return {"status": "info", "answer": str(exc), "pilihan": exc.pilihan, "kuota": jatah}
    except Ditolak as exc:
        return {"status": "ditolak", "answer": str(exc), "pilihan": exc.pilihan, "kuota": jatah}
    except TidakPaham as exc:
        return {
            "status": "info",
            "answer": _bantuan(f"Maaf, saya belum paham. {exc}"),
            "pilihan": exc.pilihan,
            "kuota": jatah,
        }

    kustom = hasil.pop("kustom", None)
    pilihan_kustom = hasil.pop("pilihan", None)
    if kustom:
        cek = await nilai_keterampilan(kustom)
        if not cek["ok"]:
            return {
                "status": "ditolak",
                "answer": str(cek["alasan"])
                + (" Pilih yang ada di daftar lewat dropdown di bawah." if pilihan_kustom else ""),
                "pilihan": pilihan_kustom,
                "kuota": jatah,
            }
        rapi = str(cek["nama"])
        hasil["sesudah"] = [
            {**s, "name": rapi} if s["name"] == kustom else s for s in hasil["sesudah"]
        ]
        if any(normalize(s["name"]) == normalize(rapi) for s in hasil["sebelum"]):
            return {"status": "info", "answer": f"{rapi} sudah ada di profilmu.", "kuota": jatah}

    if hasil["sebelum"] == hasil["sesudah"]:
        return {"status": "info", "answer": "Tidak ada yang berubah, datanya sudah seperti itu.", "kuota": jatah}

    ringkas = _teks_usulan(hasil["bagian"], hasil["sebelum"], hasil["sesudah"])
    usulan = repo.save_profile_change(
        profil.id or "", hasil["bagian"], teks, hasil["sebelum"], hasil["sesudah"], ringkas
    )
    label = LABEL_BAGIAN[hasil["bagian"]]
    return {
        "status": "usulan",
        "answer": (
            f"Saya akan mengubah **{label}**:\n\n{ringkas}\n\n"
            f"Tekan **Ya, ubah** untuk menyimpan. Sisa jatah hari ini: {jatah['sisa']} perubahan."
        ),
        "usulan": {
            "id": usulan["id"],
            "bagian": hasil["bagian"],
            "label": label,
            "ringkas": ringkas,
        },
        "kuota": jatah,
    }


def _terapkan(profil: StudentProfile, bagian: str, sesudah: Any) -> StudentProfile:
    data = profil.model_copy(deep=True)
    if bagian == "negara":
        data.destination_countries = [n for n in sesudah if cocokkan_negara(n)][:MAKS_NEGARA]
        data.destination_country = data.destination_countries[0] if data.destination_countries else None
    elif bagian == "minat":
        data.field_interest = [m for m in (cocokkan_minat(x) for x in sesudah) if m][:MAKS_MINAT]
    elif bagian == "jenjang":
        data.target_degree = sesudah or ""
    elif bagian == "keterampilan":
        data.skills = [Skill(**s) for s in sesudah][:MAKS_KETERAMPILAN]
    elif bagian == "pengalaman":
        data.experiences = [Experience(**e) for e in sesudah][:MAKS_PENGALAMAN]
    return data


def _nilai_sekarang(profil: StudentProfile, bagian: str) -> Any:
    if bagian == "negara":
        return _negara_profil(profil)
    if bagian == "minat":
        return list(profil.field_interest)
    if bagian == "jenjang":
        return profil.target_degree or ""
    if bagian == "keterampilan":
        return [s.model_dump() for s in profil.skills]
    return [e.model_dump() for e in profil.experiences]


def konfirmasi(change_id: str, student_id: str | None = None) -> dict[str, Any]:
    """Simpan usulan yang sudah disetujui pengguna."""
    usulan = repo.get_profile_change(change_id)
    if usulan is None:
        return {"status": "ditolak", "answer": "Usulan perubahan tidak ditemukan."}
    if usulan["status"] != "menunggu":
        return {"status": "ditolak", "answer": "Usulan ini sudah tidak berlaku. Ajukan lagi."}
    try:
        profil = _profil(student_id or usulan["student_id"])
    except Ditolak as exc:
        return {"status": "ditolak", "answer": str(exc)}
    if profil.id != usulan["student_id"]:
        return {"status": "ditolak", "answer": "Usulan ini bukan untuk profil yang aktif."}

    dibuat = datetime.fromisoformat(usulan["dibuat_at"])
    if datetime.now() - dibuat > timedelta(minutes=USULAN_BERLAKU_MENIT):
        repo.set_profile_change_status(change_id, "dibatalkan")
        return {"status": "ditolak", "answer": "Usulan sudah kedaluwarsa (lebih dari 30 menit). Ajukan lagi."}
    if _nilai_sekarang(profil, usulan["bagian"]) != usulan["sebelum"]:
        repo.set_profile_change_status(change_id, "dibatalkan")
        return {"status": "ditolak", "answer": "Profil sudah berubah sejak usulan dibuat. Ajukan lagi."}
    jatah = kuota(profil.id or "")
    if jatah["sisa"] <= 0:
        repo.set_profile_change_status(change_id, "dibatalkan")
        return {"status": "ditolak", "answer": f"Batas {BATAS_HARIAN} perubahan dalam 24 jam sudah habis."}

    baru = _terapkan(profil, usulan["bagian"], usulan["sesudah"])
    repo.upsert_student(baru)
    repo.set_profile_change_status(change_id, "diterapkan")
    tersimpan = repo.get_student(profil.id)
    jatah = kuota(profil.id or "")
    return {
        "status": "diterapkan",
        "answer": (
            f"✅ **{LABEL_BAGIAN[usulan['bagian']]}** sudah diubah. "
            f"Sisa jatah hari ini: {jatah['sisa']} perubahan. "
            "Jalankan **Analisis profil** lagi agar skor kesiapan ikut diperbarui."
        ),
        "student": tersimpan.model_dump() if tersimpan else None,
        "kuota": jatah,
    }


def batalkan(change_id: str) -> dict[str, Any]:
    repo.set_profile_change_status(change_id, "dibatalkan")
    return {"status": "dibatalkan", "answer": "Oke, perubahan dibatalkan. Profil tidak diubah."}


def riwayat(student_id: str | None = None, limit: int = 10) -> dict[str, Any]:
    profil = repo.get_student(student_id)
    if profil is None or not profil.id:
        return {"items": [], "kuota": {"batas": BATAS_HARIAN, "terpakai": 0, "sisa": BATAS_HARIAN}}
    return {"items": repo.list_profile_changes(profil.id, limit=limit), "kuota": kuota(profil.id)}


__all__ = ["usulkan", "konfirmasi", "batalkan", "riwayat", "kuota", "pahami"]
