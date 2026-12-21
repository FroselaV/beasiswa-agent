"""Tool Agent 5 — Produktivitas & Manajemen Waktu."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from agents.productivity_agent import planning
from backend.db import repositories as repo
from shared.constants import ACTIVITY_TYPES, REMINDER_DAYS
from shared.schemas import Activity
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import batas_diminta, normalize

_BULAN_ID: dict[str, int] = {
    "jan": 1,
    "januari": 1,
    "feb": 2,
    "februari": 2,
    "mar": 3,
    "maret": 3,
    "apr": 4,
    "april": 4,
    "mei": 5,
    "jun": 6,
    "juni": 6,
    "jul": 7,
    "juli": 7,
    "agu": 8,
    "ags": 8,
    "agustus": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "okt": 10,
    "oktober": 10,
    "nov": 11,
    "november": 11,
    "des": 12,
    "desember": 12,
}
_BULAN_PATTERN = "|".join(sorted(_BULAN_ID, key=len, reverse=True))

_PLACEHOLDER_STUDENT_IDS = frozenset(
    {
        "none",
        "null",
        "undefined",
        "default",
        "me",
        "user",
        "self",
        "mahasiswa",
        "current_user",
    }
)

_RE_TANGGAL_ISO = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_RE_TANGGAL_DMY = re.compile(
    r"(?<!:)\b(?:tanggal\s+|tgl\.?\s*)?(\d{1,2})[/-](\d{1,2})(?:[/-](20\d{2}|\d{2}))?\b(?!:)",
    re.IGNORECASE,
)
_RE_TANGGAL_BULAN_ID = re.compile(
    rf"\b(?:tanggal\s+|tgl\.?\s*)?(\d{{1,2}})\s+({_BULAN_PATTERN})(?:\s+(20\d{{2}}|\d{{2}}))?\b",
    re.IGNORECASE,
)
_RE_TANGGAL_HARI_SAJA = re.compile(
    r"\b(?:tanggal|tgl\.?)\s+(\d{1,2})\b",
    re.IGNORECASE,
)
_RE_RELATIF_HARI = re.compile(
    r"\b(\d{1,3})\s*hari\s*(?:ke\s*depan|lagi|mendatang|berikutnya)\b",
    re.IGNORECASE,
)
_RE_RELATIF_MINGGU = re.compile(
    r"\b(\d{1,2})\s*minggu\s*(?:ke\s*depan|lagi|mendatang|berikutnya)\b",
    re.IGNORECASE,
)
_RE_SEMINGGU = re.compile(
    r"\b(?:seminggu\s*(?:lagi|ke\s*depan|mendatang)|minggu\s+depan)\b",
    re.IGNORECASE,
)
_RE_RENTANG_JAM = re.compile(
    r"\b(?:(?:jam|pukul)\s*)?([01]?\d|2[0-3])[:.]([0-5]\d)\s*"
    r"(?:-|–|—|s\.?d\.?|sampai|hingga)\s*"
    r"(?:(?:jam|pukul)\s*)?([01]?\d|2[0-3])[:.]([0-5]\d)\b",
    re.IGNORECASE,
)
_RE_JAM_TUNGGAL = re.compile(
    r"\b(?:jam|pukul)\s*([01]?\d|2[0-3])[:.]([0-5]\d)\b",
    re.IGNORECASE,
)
_RE_HARI_JUMLAH = re.compile(r"\b(\d{1,2})\s*hari\b", re.IGNORECASE)
_RE_KEPENTINGAN_ANGKA = re.compile(
    r"\b(?:kepentingan|prioritas)\s*(?:jadi|ke|menjadi|=|:)?\s*([1-5])\b",
    re.IGNORECASE,
)


def _sekarang() -> datetime:
    return datetime.now().replace(microsecond=0)


def _clean_student_id(student_id: str | None) -> str | None:
    if student_id is None:
        return None
    bersih = str(student_id).strip()
    if not bersih or bersih.lower() in _PLACEHOLDER_STUDENT_IDS:
        return None
    return bersih


def _daftar(student_id: str | None, limit: int = 100) -> list[Activity]:
    batas = max(1, min(int(limit or 100), 200))
    sid = _clean_student_id(student_id)
    hasil = repo.list_activities(student_id=sid, limit=batas)
    # Fallback bila chat mengirim student_id berbeda dari baris yang disimpan form dashboard.
    if not hasil and sid is not None:
        hasil = repo.list_activities(student_id=None, limit=batas)
    return hasil


def _validasi_jenis(jenis: str | None) -> tuple[str | None, str | None]:
    raw = normalize(jenis or "")
    valid_map = {normalize(item): item for item in ACTIVITY_TYPES}
    if not raw:
        return (ACTIVITY_TYPES[0] if ACTIVITY_TYPES else "akademik"), None
    if raw in valid_map:
        return valid_map[raw], None
    alias = {
        "kuliah": ("kuliah", "akademik"),
        "kelas": ("kuliah", "akademik"),
        "tugas": ("tugas", "akademik"),
        "rapat": ("organisasi",),
        "bem": ("organisasi",),
        "panitia": ("organisasi",),
    }
    for target in alias.get(raw, ()):
        if target in valid_map:
            return valid_map[target], None
    pilihan = ", ".join(ACTIVITY_TYPES)
    return None, f"Jenis kegiatan '{jenis}' tidak valid. Pilihan: {pilihan}."


def _validasi_tanggal(nilai: str | None) -> tuple[str | None, str | None]:
    if nilai is None or not str(nilai).strip():
        return None, None
    raw = str(nilai).strip()
    bagian_tgl = raw[:10] if len(raw) >= 10 else raw
    if len(bagian_tgl) != 10:
        return None, (
            f"Format tenggat '{raw}' tidak valid. "
            "Gunakan format YYYY-MM-DD (contoh: 2026-12-25)."
        )
    try:
        return date.fromisoformat(bagian_tgl).isoformat(), None
    except ValueError:
        return None, (
            f"Format tenggat '{raw}' tidak valid. "
            "Gunakan format YYYY-MM-DD (contoh: 2026-12-25)."
        )


def _validasi_waktu(nilai: str | None, label: str) -> tuple[str | None, str | None]:
    if nilai is None or not str(nilai).strip():
        return None, None
    raw = str(nilai).strip().replace(" ", "T")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None, (
            f"Format waktu {label} '{nilai}' tidak valid. "
            "Gunakan format ISO YYYY-MM-DDTHH:MM (contoh: 2026-12-20T09:00)."
        )
    return dt.isoformat(timespec="minutes"), None


def _validasi_rentang(mulai: str | None, selesai: str | None) -> str | None:
    if not mulai or not selesai:
        return None
    if datetime.fromisoformat(selesai.replace(" ", "T")) <= datetime.fromisoformat(
        mulai.replace(" ", "T")
    ):
        return "Waktu selesai harus lebih besar dari waktu mulai."
    return None


def _validasi_kepentingan(nilai: int | None, default: int = 3) -> tuple[int | None, str | None]:
    if nilai is None:
        return default, None
    try:
        angka = int(nilai)
    except (TypeError, ValueError):
        return None, "Tingkat kepentingan harus berupa angka 1 sampai 5."
    if not 1 <= angka <= 5:
        return None, "Tingkat kepentingan harus antara 1 dan 5."
    return angka, None


def _ringkas_dengan_id(akt: Activity, sekarang: datetime) -> dict[str, Any]:
    data = planning.ringkas(akt, sekarang)
    if akt.id and "id" not in data:
        data["id"] = akt.id
    return data


def _cek_bentrok_untuk(
    nama: str, student_id: str | None
) -> list[dict[str, Any]]:
    bentrok = planning.deteksi_bentrok(_daftar(student_id))
    return [
        item
        for item in bentrok
        if item.get("pertama") == nama or item.get("kedua") == nama
    ]


def _cari_di_daftar(
    daftar: list[Activity],
    kata: str,
    target: str,
    prefer_belum: bool,
) -> tuple[Activity | None, str | None]:
    if prefer_belum:
        belum = planning.belum_selesai(daftar)
        kolam_urut = [belum, daftar]
    else:
        kolam_urut = [daftar]

    for kolam in kolam_urut:
        # 1) Cocok ID persis.
        for akt in kolam:
            if akt.id and akt.id.lower() == target:
                return akt, None

        # 2) Cocok nama persis.
        persis = [akt for akt in kolam if normalize(akt.nama) == target]
        if len(persis) == 1:
            return persis[0], None
        if len(persis) > 1:
            opsi = ", ".join(
                f"{akt.nama} (`{akt.id}`)" if akt.id else akt.nama
                for akt in persis[:5]
            )
            return None, (
                f"Ada beberapa kegiatan bernama sama: {opsi}. "
                "Sebutkan ID kegiatannya."
            )

        # 3) Substring atau seluruh kata kunci cocok.
        kata_kunci = [w for w in target.split() if len(w) >= 2]
        cocok = [
            akt
            for akt in kolam
            if target in normalize(akt.nama)
            or (kata_kunci and all(w in normalize(akt.nama) for w in kata_kunci))
        ]
        if len(cocok) == 1:
            return cocok[0], None
        if len(cocok) > 1:
            opsi = ", ".join(
                f"{akt.nama} (`{akt.id}`)" if akt.id else akt.nama
                for akt in cocok[:5]
            )
            return None, (
                f"Ada beberapa kegiatan yang cocok dengan '{kata}': {opsi}. "
                "Sebutkan nama lebih spesifik atau ID-nya."
            )

        # 4) Fallback: nama kegiatan tersimpan muncul utuh di dalam query user.
        terkandung = [
            akt
            for akt in kolam
            if len(normalize(akt.nama)) >= 3 and normalize(akt.nama) in target
        ]
        if len(terkandung) == 1:
            return terkandung[0], None

    return None, f"Kegiatan '{kata}' tidak ditemukan."


def _resolve_aktivitas(
    kata: str,
    student_id: str | None = None,
    prefer_belum: bool = False,
) -> tuple[Activity | None, str | None]:
    target = normalize(kata)
    if not target:
        return None, "Sebutkan nama atau ID kegiatan terlebih dahulu."

    sid = _clean_student_id(student_id)
    daftar = repo.list_activities(student_id=sid, limit=150)
    ditemukan, error = _cari_di_daftar(daftar, kata, target, prefer_belum)
    if ditemukan is not None or error != f"Kegiatan '{kata}' tidak ditemukan.":
        return ditemukan, error

    # Fallback: cari juga tanpa filter student_id bila baris disimpan tanpa student_id.
    if sid is not None:
        semua = repo.list_activities(student_id=None, limit=150)
        if semua:
            return _cari_di_daftar(semua, kata, target, prefer_belum)

    return None, error


def _rakit_tanggal_aman(tahun: int, bulan: int, hari: int) -> str | None:
    try:
        return date(tahun, bulan, hari).isoformat()
    except ValueError:
        return None


def _ekstrak_tanggal(teks: str, sekarang: datetime | None = None) -> str | None:
    # Singkirkan pola jam dulu agar '00-11' di '10:00-11:30' tidak terbaca sebagai DMY.
    tanpa_jam = _RE_RENTANG_JAM.sub(" ", teks)
    tanpa_jam = _RE_JAM_TUNGGAL.sub(" ", tanpa_jam)

    cocok_iso = _RE_TANGGAL_ISO.search(tanpa_jam)
    if cocok_iso:
        return cocok_iso.group(1)

    ref = (sekarang or _sekarang()).date()
    norm = normalize(tanpa_jam)
    if re.search(r"\bhari\s+ini\b", norm):
        return ref.isoformat()
    if re.search(r"\blusa\b", norm):
        return (ref + timedelta(days=2)).isoformat()
    if re.search(r"\bbesok\b", norm):
        return (ref + timedelta(days=1)).isoformat()

    cocok_rel_hari = _RE_RELATIF_HARI.search(norm)
    if cocok_rel_hari:
        return (ref + timedelta(days=int(cocok_rel_hari.group(1)))).isoformat()

    cocok_rel_minggu = _RE_RELATIF_MINGGU.search(norm)
    if cocok_rel_minggu:
        return (ref + timedelta(days=int(cocok_rel_minggu.group(1)) * 7)).isoformat()

    if _RE_SEMINGGU.search(norm):
        return (ref + timedelta(days=7)).isoformat()

    cocok_bulan = _RE_TANGGAL_BULAN_ID.search(norm)
    if cocok_bulan:
        hari = int(cocok_bulan.group(1))
        bulan = _BULAN_ID[cocok_bulan.group(2).lower()]
        thn_raw = cocok_bulan.group(3)
        if thn_raw:
            tahun = int(thn_raw) if len(thn_raw) == 4 else 2000 + int(thn_raw)
        else:
            tahun = ref.year
            if (
                _rakit_tanggal_aman(tahun, bulan, hari)
                and date(tahun, bulan, hari) < ref - timedelta(days=180)
            ):
                tahun += 1
        return _rakit_tanggal_aman(tahun, bulan, hari)

    cocok_dmy = _RE_TANGGAL_DMY.search(norm)
    if cocok_dmy:
        hari = int(cocok_dmy.group(1))
        bulan = int(cocok_dmy.group(2))
        thn_raw = cocok_dmy.group(3)
        tahun = (
            int(thn_raw)
            if thn_raw and len(thn_raw) == 4
            else (2000 + int(thn_raw) if thn_raw else ref.year)
        )
        return _rakit_tanggal_aman(tahun, bulan, hari)

    cocok_hari = _RE_TANGGAL_HARI_SAJA.search(norm)
    if cocok_hari:
        hari = int(cocok_hari.group(1))
        bulan = ref.month
        tahun = ref.year
        calon = _rakit_tanggal_aman(tahun, bulan, hari)
        if calon is None and bulan < 12:
            calon = _rakit_tanggal_aman(tahun, bulan + 1, hari)
        return calon

    return None


def _ekstrak_jam(teks: str) -> tuple[str | None, str | None]:
    m_rentang = _RE_RENTANG_JAM.search(teks)
    if m_rentang:
        j1, m1, j2, m2 = m_rentang.groups()
        return f"{int(j1):02d}:{m1}", f"{int(j2):02d}:{m2}"
    m_tunggal = _RE_JAM_TUNGGAL.search(teks)
    if m_tunggal:
        j1, m1 = m_tunggal.groups()
        return f"{int(j1):02d}:{m1}", None
    return None, None


def _ekstrak_kepentingan(teks: str) -> int | None:
    cocok = _RE_KEPENTINGAN_ANGKA.search(teks)
    if cocok:
        return int(cocok.group(1))
    rendah = teks.lower()
    if any(k in rendah for k in ("sangat penting", "darurat", "urgent", "kritis")):
        return 5
    if any(k in rendah for k in ("tidak penting", "kurang penting", "santai")):
        return 2
    if "penting" in rendah:
        return 4
    return None


def _pilih_jenis(text: str) -> str:
    if any(w in text for w in ("rapat", "organisasi", "bem", "panitia", "ukm", "himpunan")):
        kandidat = ("organisasi", "kegiatan")
    elif any(w in text for w in ("pribadi", "olahraga", "keluarga", "istirahat", "belanja")):
        kandidat = ("pribadi",)
    elif any(w in text for w in ("tugas", "laporan", "makalah", "skripsi", "proyek")):
        kandidat = ("tugas", "akademik")
    elif any(w in text for w in ("kuliah", "kelas", "praktikum", "seminar", "akademik")):
        kandidat = ("kuliah", "akademik")
    else:
        kandidat = ("akademik",)

    valid_map = {normalize(item): item for item in ACTIVITY_TYPES}
    for k in kandidat:
        if k in valid_map:
            return valid_map[k]
    return ACTIVITY_TYPES[0] if ACTIVITY_TYPES else "akademik"


# ═══════════════════════════════════════════════════════════════════
# Tool
# ═══════════════════════════════════════════════════════════════════
async def tambah_aktivitas(
    nama: str,
    jenis: str = "akademik",
    mulai: str | None = None,
    selesai: str | None = None,
    tenggat: str | None = None,
    kepentingan: int = 3,
    catatan: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    bersih = " ".join(str(nama or "").split())
    if len(bersih) < 3:
        return {
            "action": "invalid",
            "error": "Nama kegiatan terlalu pendek (minimal 3 huruf).",
        }

    jenis_sah, err = _validasi_jenis(jenis)
    if err or jenis_sah is None:
        return {"action": "invalid", "error": err or "Jenis kegiatan tidak valid."}

    mulai_sah, err = _validasi_waktu(mulai, "mulai")
    if err:
        return {"action": "invalid", "error": err}

    selesai_sah, err = _validasi_waktu(selesai, "selesai")
    if err:
        return {"action": "invalid", "error": err}

    err = _validasi_rentang(mulai_sah, selesai_sah)
    if err:
        return {"action": "invalid", "error": err}

    tenggat_sah, err = _validasi_tanggal(tenggat)
    if err:
        return {"action": "invalid", "error": err}

    nilai_kepentingan, err = _validasi_kepentingan(kepentingan, default=3)
    if err or nilai_kepentingan is None:
        return {"action": "invalid", "error": err or "Kepentingan tidak valid."}

    sid = _clean_student_id(student_id)
    akt = Activity(
        nama=bersih[:160],
        jenis=jenis_sah,
        mulai=mulai_sah,
        selesai=selesai_sah,
        tenggat=tenggat_sah or (mulai_sah[:10] if mulai_sah else None),
        kepentingan=nilai_kepentingan,
        catatan=(catatan.strip() if catatan and catatan.strip() else None),
        student_id=sid,
    )
    akt.id = repo.save_activity(akt)
    bentrok_baru = _cek_bentrok_untuk(akt.nama, sid) if (mulai_sah and selesai_sah) else []
    return {
        "action": "activity_added",
        "activity": _ringkas_dengan_id(akt, _sekarang()),
        "bentrok_baru": bentrok_baru,
    }


def daftar_aktivitas(
    hari: int = 7,
    hanya_belum: bool = True,
    limit: int = 20,
    student_id: str | None = None,
) -> dict[str, Any]:
    sekarang = _sekarang()
    batas = max(1, min(int(limit or 20), 50))
    daftar = _daftar(student_id, limit=150)
    if hanya_belum:
        daftar = planning.belum_selesai(daftar)
    items = [_ringkas_dengan_id(akt, sekarang) for akt in daftar][:batas]
    return {
        "action": "activities",
        "count": len(items),
        "hari": max(1, min(int(hari or 7), 30)),
        "hanya_belum": bool(hanya_belum),
        "items": items,
    }


def prioritas_aktivitas(
    limit: int = 10,
    student_id: str | None = None,
) -> dict[str, Any]:
    sekarang = _sekarang()
    batas = max(1, min(int(limit or 10), 30))
    urut = planning.urutkan_prioritas(_daftar(student_id), sekarang, limit=batas)
    items = [
        {"peringkat": i + 1, **_ringkas_dengan_id(akt, sekarang)}
        for i, akt in enumerate(urut)
    ]
    return {
        "action": "priority",
        "count": len(items),
        "items": items,
        "aturan": (
            "skor = 50% kepentingan + 40% urgensi tenggat (+10% bonus bila terlambat); "
            "kuadran memakai Eisenhower (penting x mendesak)"
        ),
    }


def deteksi_bentrok_jadwal(student_id: str | None = None) -> dict[str, Any]:
    sekarang = _sekarang()
    daftar = _daftar(student_id)
    bentrok = planning.deteksi_bentrok(daftar)
    saran = planning.saran_jadwal_ulang(bentrok, daftar, sekarang)
    return {
        "action": "conflicts",
        "count": len(bentrok),
        "conflicts": bentrok,
        "saran": saran,
    }


def jadwal_mingguan(
    hari: int = 7,
    student_id: str | None = None,
) -> dict[str, Any]:
    sekarang = _sekarang()
    rentang = max(1, min(int(hari or 7), 30))
    daftar = _daftar(student_id)
    jadwal = planning.jadwal_per_hari(daftar, sekarang, hari=rentang)
    tanpa_waktu = [
        _ringkas_dengan_id(akt, sekarang)
        for akt in planning.belum_selesai(daftar)
        if not akt.mulai
    ]
    return {
        "action": "schedule",
        "hari": rentang,
        "count": sum(len(item["kegiatan"]) for item in jadwal),
        "jadwal": jadwal,
        "tanpa_waktu": tanpa_waktu[:10],
    }


def pengingat_tenggat(
    hari: int = REMINDER_DAYS,
    student_id: str | None = None,
) -> dict[str, Any]:
    rentang = max(1, min(int(hari or REMINDER_DAYS), 30))
    items = planning.pengingat(_daftar(student_id), _sekarang(), hari=rentang)
    return {
        "action": "reminders",
        "hari": rentang,
        "count": len(items),
        "items": items,
    }


def selesaikan_aktivitas(activity_id: str) -> dict[str, Any]:
    cid = (activity_id or "").strip()
    if not cid:
        return {"action": "invalid", "error": "Sebutkan ID kegiatan yang ingin ditandai selesai."}
    if not repo.finish_activity(cid):
        return {
            "action": "not_found",
            "error": f"Kegiatan `{cid}` tidak ditemukan atau sudah selesai.",
        }
    akt = repo.get_activity(cid)
    return {
        "action": "finished",
        "activity": _ringkas_dengan_id(akt, _sekarang()) if akt else {"id": cid},
    }


def selesaikan_by_nama(
    nama: str,
    student_id: str | None = None,
) -> dict[str, Any]:
    akt, err = _resolve_aktivitas(nama, student_id=student_id, prefer_belum=True)
    if err or akt is None:
        return {"action": "not_found", "error": err or f"Kegiatan '{nama}' tidak ditemukan."}
    return selesaikan_aktivitas(akt.id)


def hapus_aktivitas(activity_id: str) -> dict[str, Any]:
    cid = (activity_id or "").strip()
    if not cid:
        return {"action": "invalid", "error": "Sebutkan ID kegiatan yang ingin dihapus."}
    akt = repo.get_activity(cid)
    if not repo.delete_activity(cid):
        return {"action": "not_found", "error": f"Kegiatan `{cid}` tidak ditemukan."}
    return {
        "action": "deleted",
        "id": cid,
        "nama": akt.nama if akt else None,
    }


def hapus_by_nama(
    nama: str,
    student_id: str | None = None,
) -> dict[str, Any]:
    akt, err = _resolve_aktivitas(nama, student_id=student_id, prefer_belum=False)
    if err or akt is None:
        return {"action": "not_found", "error": err or f"Kegiatan '{nama}' tidak ditemukan."}
    repo.delete_activity(akt.id)
    return {"action": "deleted", "id": akt.id, "nama": akt.nama}


def ubah_aktivitas_by_nama(
    nama: str,
    nama_baru: str | None = None,
    tenggat: str | None = None,
    pindah_ke_tanggal: str | None = None,
    mulai: str | None = None,
    selesai: str | None = None,
    kepentingan: int | None = None,
    jenis: str | None = None,
    catatan: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Perbarui kegiatan melalui save baru + delete lama setelah semua input valid."""
    if all(
        val is None
        for val in (
            nama_baru,
            tenggat,
            pindah_ke_tanggal,
            mulai,
            selesai,
            kepentingan,
            jenis,
            catatan,
        )
    ):
        return {
            "action": "invalid",
            "error": (
                "Sebutkan perubahan yang diinginkan (nama baru, tanggal/tenggat YYYY-MM-DD, "
                "waktu mulai/selesai, tingkat kepentingan 1-5, jenis, atau catatan)."
            ),
        }

    lama, err = _resolve_aktivitas(nama, student_id=student_id, prefer_belum=True)
    if err or lama is None:
        return {
            "action": "not_found",
            "error": err or f"Kegiatan '{nama}' tidak ditemukan untuk diubah.",
        }

    nama_hasil = lama.nama
    if nama_baru is not None:
        bersih = " ".join(str(nama_baru).split())
        if len(bersih) < 3:
            return {
                "action": "invalid",
                "error": "Nama kegiatan baru terlalu pendek (minimal 3 huruf).",
            }
        nama_hasil = bersih[:160]

    jenis_hasil = lama.jenis
    if jenis is not None:
        jenis_sah, err = _validasi_jenis(jenis)
        if err or jenis_sah is None:
            return {"action": "invalid", "error": err or "Jenis kegiatan tidak valid."}
        jenis_hasil = jenis_sah

    mulai_hasil = lama.mulai
    if mulai is not None:
        mulai_hasil, err = _validasi_waktu(mulai, "mulai")
        if err:
            return {"action": "invalid", "error": err}

    selesai_hasil = lama.selesai
    if selesai is not None:
        selesai_hasil, err = _validasi_waktu(selesai, "selesai")
        if err:
            return {"action": "invalid", "error": err}
    elif mulai is not None and mulai_hasil and lama.mulai and lama.selesai:
        # Pertahankan durasi lama ketika menggeser waktu mulai saja.
        try:
            durasi = datetime.fromisoformat(
                lama.selesai.replace(" ", "T")
            ) - datetime.fromisoformat(lama.mulai.replace(" ", "T"))
            if durasi.total_seconds() > 0:
                selesai_hasil = (
                    datetime.fromisoformat(mulai_hasil) + durasi
                ).isoformat(timespec="minutes")
        except ValueError:
            pass

    pindah_sah, err = _validasi_tanggal(pindah_ke_tanggal)
    if err:
        return {"action": "invalid", "error": err}

    tenggat_hasil = lama.tenggat
    if tenggat is not None:
        tenggat_hasil, err = _validasi_tanggal(tenggat)
        if err:
            return {"action": "invalid", "error": err}

    if pindah_sah is not None:
        if lama.mulai and mulai is None:
            try:
                dt_mulai_lama = datetime.fromisoformat(lama.mulai.replace(" ", "T"))
                tgl_baru = date.fromisoformat(pindah_sah)
                dt_mulai_baru = datetime.combine(tgl_baru, dt_mulai_lama.time()).replace(
                    second=0, microsecond=0
                )
                mulai_hasil = dt_mulai_baru.isoformat(timespec="minutes")
                if selesai is None and lama.selesai:
                    dt_selesai_lama = datetime.fromisoformat(lama.selesai.replace(" ", "T"))
                    durasi = dt_selesai_lama - dt_mulai_lama
                    if durasi.total_seconds() > 0:
                        selesai_hasil = (dt_mulai_baru + durasi).isoformat(
                            timespec="minutes"
                        )
            except ValueError:
                pass
        if tenggat is None and (
            lama.tenggat is None
            or not lama.mulai
            or lama.tenggat[:10] == lama.mulai[:10]
        ):
            tenggat_hasil = pindah_sah
    elif (
        tenggat is None
        and mulai is not None
        and mulai_hasil
        and (
            lama.tenggat is None
            or (lama.mulai and lama.tenggat[:10] == lama.mulai[:10])
        )
    ):
        tenggat_hasil = mulai_hasil[:10]

    err = _validasi_rentang(mulai_hasil, selesai_hasil)
    if err:
        return {"action": "invalid", "error": err}

    kepentingan_hasil, err = _validasi_kepentingan(kepentingan, default=lama.kepentingan)
    if err or kepentingan_hasil is None:
        return {"action": "invalid", "error": err or "Kepentingan tidak valid."}

    catatan_hasil = (
        (catatan.strip() or None) if catatan is not None else lama.catatan
    )

    # Pertahankan student_id asli milik kegiatan agar tidak hilang dari tampilan dashboard.
    baru = Activity(
        nama=nama_hasil,
        jenis=jenis_hasil,
        mulai=mulai_hasil,
        selesai=selesai_hasil,
        tenggat=tenggat_hasil,
        kepentingan=kepentingan_hasil,
        catatan=catatan_hasil,
        student_id=lama.student_id,
    )
    try:
        baru.id = repo.save_activity(baru)
    except Exception as exc:  # noqa: BLE001 - kembalikan pesan ramah ke pengguna
        return {"action": "error", "error": f"Kegiatan gagal diperbarui: {exc}"}
    if lama.id:
        repo.delete_activity(lama.id)

    bentrok_baru = (
        _cek_bentrok_untuk(baru.nama, baru.student_id or student_id)
        if (mulai_hasil and selesai_hasil)
        else []
    )
    return {
        "action": "activity_updated",
        "activity": _ringkas_dengan_id(baru, _sekarang()),
        "bentrok_baru": bentrok_baru,
    }


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="tambah_aktivitas",
        description=(
            "Simpan kegiatan (kuliah, tugas, organisasi, pribadi) beserta waktu, "
            "tenggat, kepentingan 1-5, dan catatan. Jangan isi student_id secara manual."
        ),
        parameters=object_schema(
            {
                "nama": {"type": "string"},
                "jenis": {"type": "string", "enum": list(ACTIVITY_TYPES)},
                "mulai": {"type": "string", "description": "ISO, mis. 2026-12-20T08:00"},
                "selesai": {"type": "string", "description": "ISO, mis. 2026-12-20T10:00"},
                "tenggat": {"type": "string", "description": "ISO tanggal YYYY-MM-DD"},
                "kepentingan": {"type": "integer", "minimum": 1, "maximum": 5},
                "catatan": {"type": "string"},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            },
            required=["nama"],
        ),
        handler=tambah_aktivitas,
    ),
    Tool(
        name="ubah_aktivitas_by_nama",
        description=(
            "Ubah nama, tenggat, tanggal jadwal (pindah_ke_tanggal tanpa mengganti jam), "
            "jadwal mulai/selesai, jenis, tingkat kepentingan, atau catatan kegiatan. "
            "Jangan isi student_id secara manual."
        ),
        parameters=object_schema(
            {
                "nama": {"type": "string", "description": "Nama atau ID kegiatan lama"},
                "nama_baru": {"type": "string"},
                "tenggat": {"type": "string", "description": "YYYY-MM-DD untuk ubah tenggat saja"},
                "pindah_ke_tanggal": {
                    "type": "string",
                    "description": "YYYY-MM-DD untuk memindahkan tanggal jadwal mulai/selesai sambil mempertahankan jam lama",
                },
                "mulai": {"type": "string", "description": "ISO YYYY-MM-DDTHH:MM"},
                "selesai": {"type": "string", "description": "ISO YYYY-MM-DDTHH:MM"},
                "kepentingan": {"type": "integer", "minimum": 1, "maximum": 5},
                "jenis": {"type": "string", "enum": list(ACTIVITY_TYPES)},
                "catatan": {"type": "string"},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            },
            required=["nama"],
        ),
        handler=ubah_aktivitas_by_nama,
    ),
    Tool(
        name="daftar_aktivitas",
        description="Lihat daftar kegiatan yang tersimpan (aktif saja atau termasuk selesai).",
        parameters=object_schema(
            {
                "hari": {"type": "integer", "minimum": 1, "maximum": 30},
                "hanya_belum": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            }
        ),
        handler=daftar_aktivitas,
    ),
    Tool(
        name="prioritas_aktivitas",
        description="Daftar prioritas kegiatan (urgensi + kepentingan + tenggat).",
        parameters=object_schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            }
        ),
        handler=prioritas_aktivitas,
    ),
    Tool(
        name="deteksi_bentrok_jadwal",
        description="Temukan jadwal yang bertumpang tindih dan usulan penjadwalan ulang.",
        parameters=object_schema(
            {"student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."}}
        ),
        handler=deteksi_bentrok_jadwal,
    ),
    Tool(
        name="jadwal_mingguan",
        description="Jadwal kegiatan per hari untuk beberapa hari ke depan.",
        parameters=object_schema(
            {
                "hari": {"type": "integer", "minimum": 1, "maximum": 30},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            }
        ),
        handler=jadwal_mingguan,
    ),
    Tool(
        name="pengingat_tenggat",
        description="Kegiatan yang tenggatnya mendekat atau sudah terlewat.",
        parameters=object_schema(
            {
                "hari": {"type": "integer", "minimum": 1, "maximum": 30},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            }
        ),
        handler=pengingat_tenggat,
    ),
    Tool(
        name="selesaikan_aktivitas",
        description="Tandai satu kegiatan sebagai selesai berdasarkan ID.",
        parameters=object_schema(
            {"activity_id": {"type": "string"}},
            required=["activity_id"],
        ),
        handler=selesaikan_aktivitas,
    ),
    Tool(
        name="selesaikan_by_nama",
        description="Tandai satu kegiatan sebagai selesai berdasarkan nama atau ID.",
        parameters=object_schema(
            {
                "nama": {"type": "string"},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            },
            required=["nama"],
        ),
        handler=selesaikan_by_nama,
    ),
    Tool(
        name="hapus_aktivitas",
        description="Hapus satu kegiatan berdasarkan ID.",
        parameters=object_schema(
            {"activity_id": {"type": "string"}},
            required=["activity_id"],
        ),
        handler=hapus_aktivitas,
    ),
    Tool(
        name="hapus_by_nama",
        description="Hapus satu kegiatan berdasarkan nama atau ID.",
        parameters=object_schema(
            {
                "nama": {"type": "string"},
                "student_id": {"type": "string", "description": "Biarkan kosong kecuali diberikan sistem."},
            },
            required=["nama"],
        ),
        handler=hapus_by_nama,
    ),
)


# ═══════════════════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════════════════
def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action in ("invalid", "not_found", "error"):
        return facts.get("error", "Data kegiatan tidak sah atau tidak ditemukan.")

    if action in ("activity_added", "activity_updated"):
        akt = facts.get("activity") or {}
        judul = "Kegiatan disimpan" if action == "activity_added" else "Kegiatan diperbarui"
        info_id = f" (`{akt['id']}`)" if akt.get("id") else ""
        baris = [
            f"{judul}: **{akt.get('nama')}**{info_id} ({akt.get('jenis')})",
            f"- Waktu: {akt.get('mulai') or '-'} s.d. {akt.get('selesai') or '-'}",
            f"- Tenggat: {akt.get('tenggat') or '-'}",
            f"- Kepentingan: {akt.get('label_kepentingan')} · urgensi {akt.get('urgensi')}/5",
            f"- Skor prioritas: **{akt.get('skor_prioritas')}/100** ({akt.get('kuadran')})",
        ]
        bentrok_baru = facts.get("bentrok_baru") or []
        if bentrok_baru:
            baris.append("")
            baris.append("**Peringatan bentrok jadwal:**")
            for item in bentrok_baru:
                baris.append(
                    f"- {item['pertama']} × {item['kedua']} — tumpang tindih "
                    f"{item['menit_tumpang_tindih']} menit (mulai {item['waktu']})"
                )
        return "\n".join(baris)

    if action == "activities":
        if not facts.get("items"):
            return (
                "Belum ada kegiatan tersimpan. Tambahkan langsung lewat prompt, misalnya: "
                "**tambah tugas Statistika tenggat 2026-12-25**."
            )
        judul = (
            "**Daftar kegiatan aktif**"
            if facts.get("hanya_belum", True)
            else "**Daftar semua kegiatan (termasuk selesai)**"
        )
        baris = [judul]
        for item in facts["items"]:
            info_id = f"`{item['id']}` " if item.get("id") else ""
            tanda = " · terlambat" if item.get("terlambat") else ""
            baris.append(
                f"- {info_id}{item['nama']} ({item['jenis']}) · "
                f"tenggat {item['tenggat'] or '-'} · skor {item['skor_prioritas']}{tanda}"
            )
        return "\n".join(baris)

    if action == "priority":
        if not facts.get("items"):
            return "Belum ada kegiatan untuk diprioritaskan."
        baris = ["**Prioritas kegiatan**"]
        for item in facts["items"]:
            tanda = " (terlambat)" if item.get("terlambat") else ""
            baris.append(
                f"{item['peringkat']}. **{item['nama']}** — skor {item['skor_prioritas']}/100 "
                f"· {item['kuadran']}{tanda}\n"
                f"   Tenggat: {item['tenggat'] or '-'} · kepentingan "
                f"{item['label_kepentingan']} · urgensi {item['urgensi']}/5"
            )
        baris.append(f"\nAturan: {facts.get('aturan')}")
        return "\n".join(baris)

    if action == "conflicts":
        if not facts.get("count"):
            return "Tidak ada bentrokan jadwal. Waktu kegiatanmu tidak bertumpang tindih."
        baris = ["**Bentrokan jadwal**"]
        for item in facts["conflicts"]:
            baris.append(
                f"- {item['pertama']} × {item['kedua']} — bertumpang tindih "
                f"{item['menit_tumpang_tindih']} menit (mulai {item['waktu']})"
            )
        if facts.get("saran"):
            baris.append("")
            baris.append("**Usulan penjadwalan ulang**")
            for item in facts["saran"]:
                baris.append(
                    f"- Geser **{item['geser']}** ke {item['waktu_baru']} "
                    f"(setelah {item['tetap']}). {item['alasan']}"
                )
        return "\n".join(baris)

    if action == "schedule":
        if not facts.get("jadwal"):
            tanpa_waktu = facts.get("tanpa_waktu") or []
            if tanpa_waktu:
                baris = [
                    f"Belum ada kegiatan berwaktu dalam {facts.get('hari', 7)} hari ke depan, "
                    "tetapi ada kegiatan aktif berikut yang belum diberi jam:"
                ]
                for item in tanpa_waktu:
                    baris.append(
                        f"- {item['nama']} ({item['jenis']}) · "
                        f"tenggat {item['tenggat'] or '-'} · skor {item['skor_prioritas']}"
                    )
                return "\n".join(baris)
            return f"Belum ada kegiatan berwaktu dalam {facts.get('hari', 7)} hari ke depan."
        baris = [f"**Jadwal kegiatan ({facts.get('hari', 7)} hari ke depan)**"]
        for hari in facts["jadwal"]:
            baris.append(f"\n**{hari['tanggal']}**")
            for item in hari["kegiatan"]:
                baris.append(
                    f"- {item['jam']}–{item['selesai']} {item['nama']} "
                    f"({item['jenis']}) · skor {item['skor_prioritas']}"
                )
        return "\n".join(baris)

    if action == "reminders":
        if not facts.get("items"):
            return (
                f"Tidak ada tenggat dalam {facts.get('hari')} hari ke depan. "
                "Jadwalmu sedang longgar."
            )
        baris = [f"**Pengingat {facts.get('hari')} hari ke depan**"]
        for item in facts["items"]:
            baris.append(f"- {item['nama']} — tenggat {item['tenggat']} ({item['pesan']})")
        return "\n".join(baris)

    if action == "finished":
        akt = facts.get("activity") or {}
        nama = f"**{akt['nama']}**" if akt.get("nama") else f"`{akt.get('id', '')}`"
        return f"Kegiatan {nama} ditandai selesai dan dashboard sudah diperbarui."

    if action == "deleted":
        ket = (
            f" **{facts['nama']}**"
            if facts.get("nama")
            else (f" `{facts['id']}`" if facts.get("id") else "")
        )
        return f"Kegiatan{ket} telah dihapus dan dashboard sudah diperbarui."

    return str(facts)


# ═══════════════════════════════════════════════════════════════════
# Deteksi intent
# ═══════════════════════════════════════════════════════════════════
def _bersihkan_teks_pinggir(teks: str) -> str:
    bersih = " ".join((teks or "").strip().split())
    bersih = re.sub(
        r"\s+(?:dong|ya|deh|aja|saja|tolong|please)\s*[.!]*$",
        "",
        bersih,
        flags=re.IGNORECASE,
    )
    bersih = re.sub(r"^(?:ke|di|pada|jadi|menjadi|=|:)\s+", "", bersih, flags=re.IGNORECASE)
    bersih = re.sub(
        r"\s+(?:ke|di|pada|jadi|menjadi|jam|pukul|nya|=|:)$",
        "",
        bersih,
        flags=re.IGNORECASE,
    )
    return bersih.strip(" -:,.")


def _bersihkan_metadata_waktu(query: str) -> str:
    teks = _RE_RENTANG_JAM.sub(" ", query)
    teks = _RE_JAM_TUNGGAL.sub(" ", teks)
    teks = _RE_TANGGAL_ISO.sub(" ", teks)
    teks = _RE_RELATIF_HARI.sub(" ", teks)
    teks = _RE_RELATIF_MINGGU.sub(" ", teks)
    teks = _RE_SEMINGGU.sub(" ", teks)
    teks = _RE_TANGGAL_BULAN_ID.sub(" ", teks)
    teks = _RE_TANGGAL_DMY.sub(" ", teks)
    teks = _RE_TANGGAL_HARI_SAJA.sub(" ", teks)
    teks = _RE_KEPENTINGAN_ANGKA.sub(" ", teks)
    teks = re.sub(
        r"\b(?:hari\s+ini|besok|lusa|tenggat|deadline|tanggal|tgl|waktu|jam|pukul|"
        r"sangat\s+penting|tidak\s+penting|kurang\s+penting|penting|"
        r"darurat|urgent|kritis|kepentingan|prioritas)\b",
        " ",
        teks,
        flags=re.IGNORECASE,
    )
    return " ".join(teks.split())


def _ekstrak_hari(text: str, default: int) -> int:
    m = _RE_HARI_JUMLAH.search(text)
    if m:
        return max(1, min(int(m.group(1)), 30))
    if "hari ini" in text:
        return 1
    if "besok" in text:
        return 2
    if "minggu depan" in text or "2 minggu" in text:
        return 14
    return default


def detect_intent(query: str) -> ToolCall | None:
    raw = " ".join((query or "").strip().split())
    text = normalize(query)
    batas = batas_diminta(query)

    # 1. Baca daftar kegiatan selesai / belum selesai (sebelum matcher "selesaikan").
    if any(
        k in text
        for k in (
            "daftar kegiatan",
            "semua kegiatan",
            "kegiatan saya",
            "daftar tugas",
            "semua tugas",
            "tugas saya",
            "daftar aktivitas",
            "semua aktivitas",
            "riwayat kegiatan",
            "yang sudah selesai",
            "kegiatan selesai",
            "tugas selesai",
            "belum selesai",
        )
    ):
        semua = any(
            k in text
            for k in (
                "semua kegiatan",
                "semua tugas",
                "semua aktivitas",
                "riwayat kegiatan",
                "yang sudah selesai",
                "kegiatan selesai",
                "tugas selesai",
                "termasuk selesai",
            )
        ) and "belum selesai" not in text
        return ToolCall(
            name="daftar_aktivitas",
            arguments={
                "hanya_belum": not semua,
                "limit": batas if batas is not None else 20,
            },
        )

    # 2. Hapus kegiatan / tugas / jadwal.
    m_hapus = re.match(
        r"^(?:tolong\s+)?hapus(?:\s+(?:kegiatan|tugas|jadwal|agenda))?\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_hapus and any(
        k in text for k in ("hapus kegiatan", "hapus tugas", "hapus jadwal", "hapus agenda")
    ):
        return ToolCall(
            name="hapus_by_nama",
            arguments={"nama": _bersihkan_teks_pinggir(m_hapus.group(1))},
        )

    # 3. Tandai selesai.
    m_selesai = re.match(
        r"^(?:tolong\s+)?(?:selesaikan|tandai\s+selesai)"
        r"(?:\s+(?:kegiatan|tugas|jadwal|agenda))?\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_selesai:
        return ToolCall(
            name="selesaikan_by_nama",
            arguments={"nama": _bersihkan_teks_pinggir(m_selesai.group(1))},
        )
    m_sudah = re.match(
        r"^(?:tolong\s+)?(.+?)\s+sudah\s+selesai\s*[.!]*$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_sudah and not any(w in text for w in ("yang sudah selesai", "apa saja", "daftar", "cek")):
        kandidat = re.sub(
            r"^(?:kegiatan|tugas|jadwal|agenda)\s+",
            "",
            m_sudah.group(1).strip(),
            flags=re.IGNORECASE,
        )
        return ToolCall(
            name="selesaikan_by_nama",
            arguments={"nama": _bersihkan_teks_pinggir(kandidat)},
        )

    # 4. Ubah nama kegiatan.
    m_rename = re.search(
        r"\b(?:ubah|ganti)\s+nama\s+(?:kegiatan|tugas|jadwal|agenda)\s+(.+?)\s+"
        r"(?:menjadi|jadi|ke)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_rename:
        return ToolCall(
            name="ubah_aktivitas_by_nama",
            arguments={
                "nama": _bersihkan_teks_pinggir(m_rename.group(1)),
                "nama_baru": _bersihkan_teks_pinggir(m_rename.group(2)),
            },
        )

    # 5. Ubah tenggat / jadwal / waktu / kepentingan kegiatan.
    if any(
        k in text
        for k in (
            "ubah kegiatan",
            "ubah tugas",
            "ubah jadwal",
            "ganti jadwal",
            "geser jadwal",
            "ubah tenggat",
            "ganti tenggat",
            "ubah deadline",
            "ganti deadline",
            "ubah waktu",
            "ganti waktu",
            "geser waktu",
            "ubah kepentingan",
            "ganti kepentingan",
            "ubah prioritas",
            "ganti prioritas",
        )
    ):
        nama_sisa = re.sub(
            r"^(?:tolong\s+)?(?:ubah|ganti|geser)\s+"
            r"(?:kegiatan|tugas|jadwal|agenda|tenggat|deadline|waktu|kepentingan|prioritas)"
            r"(?:\s+(?:kegiatan|tugas|jadwal|agenda|tenggat|deadline|waktu))?\s*",
            "",
            raw,
            flags=re.IGNORECASE,
        )
        nama_sisa = re.sub(
            r"\b(?:ubah|ganti|geser)\s+(?:tenggat|deadline|waktu|jadwal)(?:\s+nya)?\b.*$",
            "",
            nama_sisa,
            flags=re.IGNORECASE,
        )
        tgl = _ekstrak_tanggal(raw)
        jam_mulai, jam_selesai = _ekstrak_jam(raw)
        kepentingan = _ekstrak_kepentingan(raw)

        nama_sisa = _bersihkan_metadata_waktu(nama_sisa)
        if kepentingan is not None:
            nama_sisa = re.sub(
                r"\s+(?:jadi|ke|menjadi|=|:)\s*[1-5]\s*$",
                "",
                nama_sisa,
                flags=re.IGNORECASE,
            )
        nama_sisa = _bersihkan_teks_pinggir(nama_sisa)

        args: dict[str, Any] = {"nama": nama_sisa}
        if tgl and jam_mulai:
            args["mulai"] = f"{tgl}T{jam_mulai}"
            if jam_selesai:
                args["selesai"] = f"{tgl}T{jam_selesai}"
            if "tenggat" in text or "deadline" in text:
                args["tenggat"] = tgl
        elif tgl:
            if "tenggat" in text or "deadline" in text:
                args["tenggat"] = tgl
            else:
                args["pindah_ke_tanggal"] = tgl
        if kepentingan is not None:
            args["kepentingan"] = kepentingan
        return ToolCall(name="ubah_aktivitas_by_nama", arguments=args)

    # 6. Tambah kegiatan / tugas / jadwal / agenda.
    m_tambah = re.match(
        r"^(?:tolong\s+)?(?:tambah(?:kan)?|catat|buat)\s+"
        r"(?:kegiatan|tugas|jadwal|agenda)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_tambah:
        isi = m_tambah.group(1)
        tgl = _ekstrak_tanggal(isi)
        jam_mulai, jam_selesai = _ekstrak_jam(isi)
        kepentingan = _ekstrak_kepentingan(isi)
        nama_bersih = _bersihkan_teks_pinggir(_bersihkan_metadata_waktu(isi))

        mulai_iso = f"{tgl}T{jam_mulai}" if (tgl and jam_mulai) else None
        selesai_iso = f"{tgl}T{jam_selesai}" if (tgl and jam_selesai) else None
        return ToolCall(
            name="tambah_aktivitas",
            arguments={
                "nama": (nama_bersih or isi)[:120],
                "jenis": _pilih_jenis(text),
                "mulai": mulai_iso,
                "selesai": selesai_iso,
                "tenggat": tgl,
                "kepentingan": kepentingan if kepentingan is not None else 3,
            },
        )

    # 7. Query baca lainnya.
    if any(k in text for k in ("bentrok", "bentrokan", "tabrakan jadwal", "tumpang tindih")):
        return ToolCall(name="deteksi_bentrok_jadwal", arguments={})
    if any(k in text for k in ("pengingat", "reminder", "ingatkan", "tenggat dekat")):
        return ToolCall(
            name="pengingat_tenggat",
            arguments={"hari": _ekstrak_hari(text, REMINDER_DAYS)},
        )
    if any(k in text for k in ("prioritas", "mana dulu", "urutkan kegiatan", "urutkan tugas")):
        return ToolCall(
            name="prioritas_aktivitas",
            arguments={"limit": batas if batas is not None else 10},
        )
    if any(k in text for k in ("jadwal", "agenda", "schedule")):
        return ToolCall(
            name="jadwal_mingguan",
            arguments={"hari": _ekstrak_hari(text, 7)},
        )

    return None