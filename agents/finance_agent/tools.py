"""Tool Agent 6 — Perencanaan Keuangan Mahasiswa."""

from __future__ import annotations

import math
import re
from datetime import date, timedelta
from typing import Any

from agents.finance_agent import planning
from backend.db import repositories as repo
from shared.constants import FINANCE_CATEGORIES
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import batas_diminta, normalize

_RE_TANGGAL_ISO = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_RE_BULAN_ISO = re.compile(r"\b(20\d{2}-\d{2})\b")
_RE_JAM = re.compile(r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\b")
_RE_TAHUN_LABEL = re.compile(r"\btahun\s+20\d{2}\b", re.IGNORECASE)
_RE_DURASI = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:bulan|bln|minggu|mgg|hari|hr|tahun|thn)\b",
    re.IGNORECASE,
)
_RE_EXP_ID = re.compile(
    r"\b(?:exp[-_][a-z0-9-]+|(?=[0-9a-f-]*[a-f])[0-9a-f]{8,}(?:-[0-9a-f]{4,}){0,4})\b",
    re.IGNORECASE,
)
_RE_NOMINAL = re.compile(
    r"(?P<prefix>\b(?:rp\.?|idr|usd|gbp|aud|eur|jpy|krw|sgd|myr|cny)(?=\s|\d|$)|a\$|s\$|c\$|\$|£|€|¥|₩)?\s*"
    r"(?P<num>\d+(?:[.,]\d+)*)\s*"
    r"(?P<satuan>miliar|milyar|juta|jt|ribu|rb|k)?\s*"
    r"(?P<suffix>idr|usd|gbp|aud|eur|jpy|krw|sgd|myr|cny|rupiah|dolar|dollar|pound|euro|yen|won|ringgit)?\b",
    re.IGNORECASE,
)
_RE_KATEGORI_EKSPLISIT = re.compile(
    r"\b(?:kategori|pos)\s*(?:=|:|jadi|ke)?\s*(pokok|akademik|tabungan|pribadi)\b",
    re.IGNORECASE,
)
_RE_BULAN_ANGKA = re.compile(r"\b(\d{1,2})\s*(?:bulan|bln)\b", re.IGNORECASE)

_SIMBOL_MATA_UANG: dict[str, str] = {
    "IDR": "Rp ",
    "USD": "$",
    "GBP": "£",
    "AUD": "A$",
    "SGD": "S$",
    "CAD": "C$",
    "EUR": "€",
    "JPY": "¥",
    "CNY": "¥",
    "KRW": "₩",
    "MYR": "RM ",
}
_KODE_MATA_UANG_SAH = frozenset(_SIMBOL_MATA_UANG.keys())

_ALIAS_NEGARA: dict[str, tuple[str, ...]] = {
    "Indonesia": ("indonesia",),
    "Inggris": ("inggris", "uk", "united kingdom", "britania"),
    "Amerika Serikat": ("amerika serikat", "amerika", "usa", "united states"),
    "Australia": ("australia", "aussie"),
    "Jepang": ("jepang", "japan"),
    "Korea Selatan": ("korea selatan", "korsel", "south korea", "korea"),
    "Belanda": ("belanda", "netherlands", "holland"),
    "Jerman": ("jerman", "germany"),
    "Singapura": ("singapura", "singapore"),
    "Malaysia": ("malaysia",),
    "Kanada": ("kanada", "canada"),
    "Taiwan": ("taiwan",),
    "China": ("china", "tiongkok"),
    "Turki": ("turki", "turkey"),
    "Prancis": ("prancis", "perancis", "france"),
    "Swedia": ("swedia", "sweden"),
    "Finlandia": ("finlandia", "finland"),
    "Irlandia": ("irlandia", "ireland"),
    "Selandia Baru": ("selandia baru", "new zealand"),
    "Brunei Darussalam": ("brunei darussalam", "brunei"),
}

_STATUS_LABEL = {
    "belum_diatur": "Belum Diatur",
    "aman": "Aman",
    "waspada": "Waspada (>=80%)",
    "defisit": "Defisit (Melebihi Anggaran)",
}


def _resolve_student_id(student_id: str | None = None) -> str | None:
    if student_id:
        return student_id
    student = repo.get_student()
    return student.id if student else None


def _format_angka(nilai: float, mata_uang: str = "IDR") -> str:
    kode = (mata_uang or "IDR").upper()
    simbol = _SIMBOL_MATA_UANG.get(kode, f"{kode} ")
    try:
        angka = float(nilai)
    except (TypeError, ValueError):
        angka = 0.0
    tanda = "-" if angka < 0 else ""
    teks = f"{abs(angka):,.0f}".replace(",", ".")
    return f"{tanda}{simbol}{teks}"


def _validasi_angka(nilai: Any, label: str, minimal: float = 0.0, strict_gt: bool = False) -> tuple[float | None, str | None]:
    try:
        angka = float(nilai)
    except (TypeError, ValueError):
        return None, f"{label} harus berupa angka yang valid."
    if not math.isfinite(angka):
        return None, f"{label} harus berupa angka yang valid."
    if strict_gt and angka <= minimal:
        return None, f"{label} harus lebih dari {minimal:g}."
    if not strict_gt and angka < minimal:
        return None, f"{label} tidak boleh kurang dari {minimal:g}."
    return angka, None


def _validasi_tanggal(nilai: str | None, default_today: bool = False) -> tuple[str | None, str | None]:
    if nilai is None or not str(nilai).strip():
        return (date.today().isoformat() if default_today else None), None
    raw = str(nilai).strip()
    if len(raw) != 10:
        return None, (
            f"Format tanggal '{raw}' tidak valid. "
            "Gunakan format YYYY-MM-DD (contoh: 2026-12-17)."
        )
    try:
        return date.fromisoformat(raw).isoformat(), None
    except ValueError:
        return None, (
            f"Format tanggal '{raw}' tidak valid. "
            "Gunakan format YYYY-MM-DD (contoh: 2026-12-17)."
        )


def _validasi_bulan(nilai: str | None) -> tuple[str | None, str | None]:
    if nilai is None or not str(nilai).strip():
        return date.today().strftime("%Y-%m"), None
    raw = str(nilai).strip()
    if not re.fullmatch(r"20\d{2}-\d{2}", raw):
        return None, (
            f"Format bulan '{raw}' tidak valid. "
            "Gunakan format YYYY-MM (contoh: 2026-12)."
        )
    tahun, bulan = int(raw[:4]), int(raw[5:7])
    if not 1 <= bulan <= 12:
        return None, f"Bulan '{raw}' tidak valid (harus 01–12)."
    return f"{tahun:04d}-{bulan:02d}", None


def _validasi_mata_uang(nilai: str | None, fallback: str = "IDR") -> tuple[str | None, str | None]:
    if nilai is None or not str(nilai).strip():
        return fallback, None
    kode = str(nilai).strip().upper()
    if kode not in _KODE_MATA_UANG_SAH and not re.fullmatch(r"[A-Z]{3}", kode):
        return None, (
            f"Kode mata uang '{nilai}' tidak valid. "
            f"Contoh: {', '.join(sorted(_KODE_MATA_UANG_SAH))}."
        )
    return kode, None


def _parse_angka_token(raw_num: str, satuan: str | None) -> float | None:
    if not raw_num:
        return None
    sat = (satuan or "").lower()
    try:
        if sat in ("miliar", "milyar", "juta", "jt", "ribu", "rb", "k"):
            pengali = {
                "miliar": 1_000_000_000,
                "milyar": 1_000_000_000,
                "juta": 1_000_000,
                "jt": 1_000_000,
                "ribu": 1_000,
                "rb": 1_000,
                "k": 1_000,
            }[sat]
            if "," in raw_num and "." in raw_num:
                bersih = raw_num.replace(".", "").replace(",", ".")
            elif re.fullmatch(r"\d{1,3}\.\d{3}", raw_num):
                bersih = raw_num.replace(".", "")
            else:
                bersih = raw_num.replace(",", ".")
            return float(bersih) * pengali

        # Tanpa satuan: tangani format ribuan/desimal Indonesia & internasional.
        if re.search(r"\.\d{3},\d{1,2}$", raw_num):
            bersih = raw_num.replace(".", "").replace(",", ".")
            return float(bersih)
        if re.search(r",\d{3}\.\d{1,2}$", raw_num):
            bersih = raw_num.replace(",", "")
            return float(bersih)
        if re.fullmatch(r"\d+,\d{1,2}", raw_num):
            return float(raw_num.replace(",", "."))
        if re.fullmatch(r"\d+\.\d{1,2}", raw_num):
            return float(raw_num)
        bersih = raw_num.replace(".", "").replace(",", "")
        return float(bersih)
    except ValueError:
        return None


def _pra_bersih_teks_nominal(teks: str) -> str:
    s = _RE_TANGGAL_ISO.sub(" ", teks)
    s = _RE_BULAN_ISO.sub(" ", s)
    s = _RE_JAM.sub(" ", s)
    s = _RE_TAHUN_LABEL.sub(" ", s)
    s = _RE_DURASI.sub(" ", s)
    s = _RE_EXP_ID.sub(" ", s)
    return s


def _ekstrak_nominal(teks: str) -> list[float]:
    hasil: list[float] = []
    bersih = _pra_bersih_teks_nominal(teks)
    for match in _RE_NOMINAL.finditer(bersih):
        raw_num = match.group("num")
        satuan = match.group("satuan")
        ada_cur = bool(match.group("prefix") or match.group("suffix"))
        val = _parse_angka_token(raw_num, satuan)
        if val is None or not math.isfinite(val):
            continue
        if ada_cur and val >= 1:
            hasil.append(val)
        elif val >= 100:
            hasil.append(val)
    return hasil


def _ekstrak_mata_uang(teks: str) -> str | None:
    rendah = teks.lower()
    if "a$" in rendah or re.search(r"\baud(?=\s|\d|$)", rendah):
        return "AUD"
    if "s$" in rendah or re.search(r"\bsgd(?=\s|\d|$)", rendah):
        return "SGD"
    if "c$" in rendah or re.search(r"\bcad(?=\s|\d|$)", rendah):
        return "CAD"
    if "$" in rendah or re.search(r"\b(?:usd|dolar|dollar)(?=\s|\d|$)", rendah):
        return "USD"
    if "£" in rendah or re.search(r"\b(?:gbp|pound)(?=\s|\d|$)", rendah):
        return "GBP"
    if "€" in rendah or re.search(r"\b(?:eur|euro)(?=\s|\d|$)", rendah):
        return "EUR"
    if "¥" in rendah or re.search(r"\b(?:jpy|yen)(?=\s|\d|$)", rendah):
        return "JPY"
    if "₩" in rendah or re.search(r"\b(?:krw|won)(?=\s|\d|$)", rendah):
        return "KRW"
    if re.search(r"\b(?:myr|ringgit|rm)(?=\s|\d|$)", rendah):
        return "MYR"
    if re.search(r"\b(?:cny|rmb|yuan)(?=\s|\d|$)", rendah):
        return "CNY"
    if re.search(r"\b(?:idr|rupiah|rp\.?)(?=\s|\d|$)", rendah):
        return "IDR"
    return None


def _ekstrak_bulan(teks: str) -> int | None:
    cocok = _RE_BULAN_ANGKA.search(teks)
    if not cocok:
        return None
    nilai = int(cocok.group(1))
    return max(1, min(60, nilai))


def _ekstrak_tanggal_input(teks: str) -> str | None:
    cocok = _RE_TANGGAL_ISO.search(teks)
    if cocok:
        return cocok.group(1)
    norm = normalize(teks)
    if re.search(r"\bkemarin\b", norm):
        return (date.today() - timedelta(days=1)).isoformat()
    if re.search(r"\bhari\s+ini\b", norm):
        return date.today().isoformat()
    return None


def _ekstrak_bulan_input(teks: str) -> str | None:
    cocok_tgl = _RE_TANGGAL_ISO.search(teks)
    if cocok_tgl:
        return cocok_tgl.group(1)[:7]
    cocok = _RE_BULAN_ISO.search(teks)
    if cocok:
        return cocok.group(1)
    norm = normalize(teks)
    if re.search(r"\bbulan\s+lalu\b", norm):
        awal_bulan = date.today().replace(day=1)
        return (awal_bulan - timedelta(days=1)).strftime("%Y-%m")
    return None


def _ekstrak_kategori_eksplisit(teks: str) -> str | None:
    cocok = _RE_KATEGORI_EKSPLISIT.search(teks)
    if cocok:
        return planning.normalisasi_kategori(cocok.group(1))
    return None


def _tebak_kategori(text: str) -> str:
    eksplisit = _ekstrak_kategori_eksplisit(text)
    if eksplisit:
        return eksplisit
    if any(
        k in text
        for k in (
            "buku",
            "kursus",
            "les",
            "ielts",
            "toefl",
            "kuliah",
            "kampus",
            "print",
            "fotokopi",
            "akademik",
            "beasiswa",
            "tryout",
            "seminar",
            "skripsi",
        )
    ):
        return "akademik"
    if any(k in text for k in ("tabung", "nabung", "darurat", "simpanan", "deposito")):
        return "tabungan"
    if any(
        k in text
        for k in (
            "nongkrong",
            "kopi",
            "game",
            "hiburan",
            "baju",
            "pribadi",
            "jajan",
            "bioskop",
            "hobi",
        )
    ):
        return "pribadi"
    return "pokok"


def _bersihkan_deskripsi(query: str) -> str:
    bersih = _RE_TANGGAL_ISO.sub(" ", query)
    bersih = _RE_EXP_ID.sub(" ", bersih)
    bersih = _RE_KATEGORI_EKSPLISIT.sub(" ", bersih)
    bersih = _RE_NOMINAL.sub(" ", bersih)
    bersih = re.sub(
        r"\b(?:tolong|catat|tambahkan|tambah|masukkan|pengeluaran|transaksi|beli|bayar|"
        r"keluar\s+uang|sebesar|senilai|tanggal|tgl|hari\s+ini|kemarin|pada|untuk|dong|ya|deh|aja|saja)\b",
        " ",
        bersih,
        flags=re.IGNORECASE,
    )
    bersih = re.sub(
        r"\b(?:pokok|akademik|tabungan|pribadi)\s*$",
        "",
        bersih.strip(),
        flags=re.IGNORECASE,
    )
    bersih = " ".join(bersih.split()).strip(" -:,.")
    return bersih[:120] if len(bersih) >= 2 else "Pengeluaran"


def _ekstrak_negara_tujuan(text: str) -> str | None:
    if re.search(r"\bbahasa\s+inggris\b", text) and not re.search(
        r"\b(?:di|ke|negara)\s+inggris\b", text
    ):
        kandidat_lewati_inggris = True
    else:
        kandidat_lewati_inggris = False

    for kanon, sinonim in _ALIAS_NEGARA.items():
        for kata in sinonim:
            if kata == "inggris" and kandidat_lewati_inggris:
                continue
            if re.search(rf"\b{re.escape(kata)}\b", text):
                return kanon
    return None


def _resolve_expense(
    kata: str,
    expenses: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None]:
    if not expenses:
        return None, "Belum ada catatan pengeluaran pada bulan tersebut."

    kunci = normalize(kata)
    if not kunci:
        return None, "Sebutkan deskripsi transaksi, `'terakhir'`, atau ID pengeluaran."

    if "terakhir" in kunci or "terbaru" in kunci:
        return expenses[0], None

    # 1) Cocok ID.
    m_id = _RE_EXP_ID.search(kata)
    id_target = m_id.group(0).lower() if m_id else kunci
    for item in expenses:
        item_id = str(item.get("id") or "").lower()
        if item_id and (item_id == id_target or item_id in kunci):
            return item, None

    # 2) Cocok deskripsi persis.
    persis = [
        item
        for item in expenses
        if normalize(str(item.get("deskripsi") or "")) == kunci
    ]
    if len(persis) == 1:
        return persis[0], None
    if len(persis) > 1:
        opsi = ", ".join(
            f"`{it.get('id')}` {it.get('deskripsi')} ({it.get('tanggal')})"
            for it in persis[:5]
        )
        return None, f"Ada beberapa transaksi bernama sama: {opsi}. Sebutkan ID transaksinya."

    # 3) Substring atau seluruh kata kunci cocok.
    kata_kunci = [w for w in kunci.split() if len(w) >= 2]
    cocok = [
        item
        for item in expenses
        if (
            kunci in normalize(str(item.get("deskripsi") or ""))
            or (
                kata_kunci
                and all(
                    w in normalize(str(item.get("deskripsi") or ""))
                    for w in kata_kunci
                )
            )
        )
    ]
    if len(cocok) == 1:
        return cocok[0], None
    if len(cocok) > 1:
        opsi = ", ".join(
            f"`{it.get('id')}` {it.get('deskripsi')} ({_format_angka(it.get('jumlah', 0))})"
            for it in cocok[:5]
        )
        return None, (
            f"Ada beberapa pengeluaran yang cocok dengan '{kata}': {opsi}. "
            "Sebutkan deskripsi lebih spesifik atau ID-nya."
        )

    return None, f"Pengeluaran yang cocok dengan '{kata}' tidak ditemukan pada bulan tersebut."


def _format_baris_transaksi(items: list[dict[str, Any]], cur: str) -> list[str]:
    baris: list[str] = []
    for item in items:
        info_id = f"`{item['id']}` " if item.get("id") else ""
        baris.append(
            f"- {info_id}[{item.get('tanggal') or '-'}] **{item.get('deskripsi')}** "
            f"({item.get('kategori')}) — **{_format_angka(item.get('jumlah', 0), cur)}**"
        )
    return baris


# ═══════════════════════════════════════════════════════════════════
# Tool
# ═══════════════════════════════════════════════════════════════════
def atur_anggaran_bulanan(
    anggaran_bulanan: float,
    mata_uang: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    nominal, err = _validasi_angka(anggaran_bulanan, "Anggaran bulanan", minimal=0.0)
    if err or nominal is None:
        return {"action": "invalid", "error": err or "Anggaran tidak valid."}

    sid = _resolve_student_id(student_id)
    budget_lama = repo.get_financial_budget(sid)
    cur_default = (
        str(budget_lama.get("mata_uang") or "IDR").upper()
        if isinstance(budget_lama, dict)
        else (getattr(budget_lama, "mata_uang", None) or "IDR").upper()
    )
    cur_sah, err = _validasi_mata_uang(mata_uang, fallback=cur_default)
    if err or cur_sah is None:
        return {"action": "invalid", "error": err or "Mata uang tidak valid."}

    budget = repo.upsert_financial_budget(
        anggaran_bulanan=nominal,
        mata_uang=cur_sah,
        student_id=sid,
    )
    bulan_ini = date.today().strftime("%Y-%m")
    expenses = repo.list_financial_expenses(sid, bulan_prefix=bulan_ini, limit=200)
    evaluasi = planning.evaluasi_arus_kas(budget, expenses)
    return {"action": "budget_set", "bulan": bulan_ini, **evaluasi}


def catat_pengeluaran(
    deskripsi: str,
    jumlah: float,
    kategori: str = "pokok",
    tanggal: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    bersih = " ".join(str(deskripsi or "").split())
    if len(bersih) < 2:
        return {"action": "invalid", "error": "Deskripsi pengeluaran terlalu pendek (minimal 2 huruf)."}

    nominal, err = _validasi_angka(jumlah, "Jumlah pengeluaran", minimal=0.0, strict_gt=True)
    if err or nominal is None:
        return {"action": "invalid", "error": err or "Jumlah tidak valid."}

    tgl_valid, err = _validasi_tanggal(tanggal, default_today=True)
    if err or tgl_valid is None:
        return {"action": "invalid", "error": err or "Tanggal tidak valid."}

    sid = _resolve_student_id(student_id)
    kat_valid = planning.normalisasi_kategori(kategori)

    item = repo.save_financial_expense(
        deskripsi=bersih[:160],
        kategori=kat_valid,
        jumlah=nominal,
        tanggal=tgl_valid,
        student_id=sid,
    )
    budget = repo.get_financial_budget(sid)
    evaluasi = planning.evaluasi_arus_kas(
        budget,
        repo.list_financial_expenses(sid, bulan_prefix=tgl_valid[:7], limit=200),
    )
    return {
        "action": "expense_added",
        "bulan": tgl_valid[:7],
        "expense": item,
        "evaluasi": evaluasi,
    }


def ubah_pengeluaran_by_query(
    target: str,
    deskripsi_baru: str | None = None,
    jumlah_baru: float | None = None,
    kategori_baru: str | None = None,
    tanggal_baru: str | None = None,
    bulan: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Perbarui satu pengeluaran lewat save baru + delete lama setelah semua input valid."""
    if all(
        val is None
        for val in (deskripsi_baru, jumlah_baru, kategori_baru, tanggal_baru)
    ):
        return {
            "action": "clarify",
            "error": (
                "Sebutkan perubahan yang diinginkan (deskripsi baru, nominal baru, "
                "kategori baru, atau tanggal YYYY-MM-DD)."
            ),
        }

    bulan_target, err = _validasi_bulan(bulan)
    if err or bulan_target is None:
        return {"action": "invalid", "error": err or "Bulan tidak valid."}

    sid = _resolve_student_id(student_id)
    expenses = repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200)
    lama, err = _resolve_expense(target, expenses)
    if err or lama is None:
        return {"action": "not_found", "error": err or f"Pengeluaran '{target}' tidak ditemukan."}

    desk_hasil = str(lama.get("deskripsi") or "Pengeluaran")
    if deskripsi_baru is not None:
        bersih = " ".join(str(deskripsi_baru).split())
        if len(bersih) < 2:
            return {"action": "invalid", "error": "Deskripsi baru terlalu pendek (minimal 2 huruf)."}
        desk_hasil = bersih[:160]

    jumlah_hasil = float(lama.get("jumlah") or 0.0)
    if jumlah_baru is not None:
        val, err = _validasi_angka(jumlah_baru, "Jumlah baru", minimal=0.0, strict_gt=True)
        if err or val is None:
            return {"action": "invalid", "error": err or "Jumlah baru tidak valid."}
        jumlah_hasil = val

    kat_hasil = (
        planning.normalisasi_kategori(kategori_baru)
        if kategori_baru is not None
        else str(lama.get("kategori") or "pokok")
    )

    tgl_hasil = str(lama.get("tanggal") or date.today().isoformat())[:10]
    if tanggal_baru is not None:
        tgl_valid, err = _validasi_tanggal(tanggal_baru, default_today=False)
        if err or tgl_valid is None:
            return {"action": "invalid", "error": err or "Tanggal baru tidak valid."}
        tgl_hasil = tgl_valid

    try:
        baru = repo.save_financial_expense(
            deskripsi=desk_hasil,
            kategori=kat_hasil,
            jumlah=jumlah_hasil,
            tanggal=tgl_hasil,
            student_id=sid,
        )
    except Exception as exc:  # noqa: BLE001 - kembalikan pesan ramah ke pengguna
        return {"action": "error", "error": f"Pengeluaran gagal diperbarui: {exc}"}

    repo.delete_financial_expense(str(lama["id"]))
    budget = repo.get_financial_budget(sid)
    bulan_ev = tgl_hasil[:7]
    evaluasi = planning.evaluasi_arus_kas(
        budget,
        repo.list_financial_expenses(sid, bulan_prefix=bulan_ev, limit=200),
    )
    return {
        "action": "expense_updated",
        "bulan": bulan_ev,
        "old_id": lama.get("id"),
        "expense": baru,
        "evaluasi": evaluasi,
    }


def daftar_pengeluaran(
    bulan: str | None = None,
    kategori: str | None = None,
    limit: int = 30,
    student_id: str | None = None,
) -> dict[str, Any]:
    bulan_target, err = _validasi_bulan(bulan)
    if err or bulan_target is None:
        return {"action": "invalid", "error": err or "Bulan tidak valid."}

    batas = max(1, min(int(limit or 30), 100))
    sid = _resolve_student_id(student_id)
    semua = repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200)
    budget = repo.get_financial_budget(sid)
    evaluasi = planning.evaluasi_arus_kas(budget, semua)

    filter_kat: str | None = None
    tampil = semua
    if kategori and str(kategori).strip():
        filter_kat = planning.normalisasi_kategori(kategori)
        tampil = [
            item
            for item in semua
            if planning.normalisasi_kategori(str(item.get("kategori") or "")) == filter_kat
        ]

    tampil = tampil[:batas]
    subtotal = sum(float(item.get("jumlah") or 0.0) for item in tampil)
    return {
        "action": "expenses",
        "bulan": bulan_target,
        "kategori_filter": filter_kat,
        "count": len(tampil),
        "subtotal": subtotal,
        "items": tampil,
        "evaluasi": evaluasi,
    }


def ringkasan_keuangan(
    bulan: str | None = None,
    limit: int = 10,
    student_id: str | None = None,
) -> dict[str, Any]:
    bulan_target, err = _validasi_bulan(bulan)
    if err or bulan_target is None:
        return {"action": "invalid", "error": err or "Bulan tidak valid."}

    batas = max(1, min(int(limit or 10), 50))
    sid = _resolve_student_id(student_id)
    budget = repo.get_financial_budget(sid)
    semua = repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200)
    evaluasi = planning.evaluasi_arus_kas(budget, semua)
    return {
        "action": "summary",
        "bulan": bulan_target,
        "daftar_pengeluaran": semua[:batas],
        "total_transaksi": len(semua),
        **evaluasi,
    }


def simulasi_dana_beasiswa(
    nama_target: str,
    target_biaya: float,
    dana_terkumpul: float = 0.0,
    nabung_per_bulan: float = 0.0,
    deadline_bulan: int | None = None,
) -> dict[str, Any]:
    target_val, err = _validasi_angka(target_biaya, "Target biaya", minimal=0.0, strict_gt=True)
    if err or target_val is None:
        return {"action": "invalid", "error": err or "Target biaya tidak valid."}

    terkumpul_val, err = _validasi_angka(dana_terkumpul or 0.0, "Dana terkumpul", minimal=0.0)
    if err or terkumpul_val is None:
        return {"action": "invalid", "error": err or "Dana terkumpul tidak valid."}

    nabung_val, err = _validasi_angka(nabung_per_bulan or 0.0, "Tabungan per bulan", minimal=0.0)
    if err or nabung_val is None:
        return {"action": "invalid", "error": err or "Tabungan per bulan tidak valid."}

    bulan_val: int | None = None
    if deadline_bulan is not None:
        try:
            bulan_val = int(deadline_bulan)
        except (TypeError, ValueError):
            return {"action": "invalid", "error": "Deadline bulan harus berupa angka 1–60."}
        if not 1 <= bulan_val <= 60:
            return {"action": "invalid", "error": "Deadline bulan harus antara 1 dan 60."}

    hasil = planning.simulasi_target_dana(
        nama_target=(nama_target or "").strip() or "Persiapan Beasiswa",
        target_biaya=target_val,
        dana_terkumpul=terkumpul_val,
        nabung_per_bulan=nabung_val,
        deadline_bulan=bulan_val,
    )
    return {"action": "simulation", **hasil}


def estimasi_biaya_negara(
    negara: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    tujuan = (negara or "").strip()
    if not tujuan:
        student = repo.get_student(student_id)
        if student and student.destination_countries:
            tujuan = student.destination_countries[0]
        elif student and student.destination_country:
            tujuan = student.destination_country
        else:
            tujuan = "Inggris"

    return {"action": "country_cost", **planning.cek_estimasi_negara(tujuan)}


def hapus_pengeluaran(
    expense_id: str,
    student_id: str | None = None,
) -> dict[str, Any]:
    eid = (expense_id or "").strip()
    if not eid:
        return {"action": "invalid", "error": "Sebutkan ID catatan pengeluaran yang ingin dihapus."}
    if not repo.delete_financial_expense(eid):
        return {
            "action": "not_found",
            "error": f"Catatan pengeluaran `{eid}` tidak ditemukan.",
        }
    sid = _resolve_student_id(student_id)
    bulan_ini = date.today().strftime("%Y-%m")
    budget = repo.get_financial_budget(sid)
    evaluasi = planning.evaluasi_arus_kas(
        budget,
        repo.list_financial_expenses(sid, bulan_prefix=bulan_ini, limit=200),
    )
    return {"action": "deleted", "id": eid, "evaluasi": evaluasi}


def hapus_pengeluaran_by_query(
    kata: str,
    bulan: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Hapus pengeluaran lewat deskripsi akurat, 'terakhir', atau ID."""
    bulan_target, err = _validasi_bulan(bulan)
    if err or bulan_target is None:
        return {"action": "invalid", "error": err or "Bulan tidak valid."}

    sid = _resolve_student_id(student_id)
    expenses = repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200)
    target, err = _resolve_expense(kata, expenses)
    if err or target is None:
        return {"action": "not_found", "error": err or "Pengeluaran tidak ditemukan."}

    repo.delete_financial_expense(str(target["id"]))
    budget = repo.get_financial_budget(sid)
    evaluasi = planning.evaluasi_arus_kas(
        budget,
        repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200),
    )
    return {
        "action": "deleted",
        "id": target["id"],
        "deskripsi": target.get("deskripsi"),
        "bulan": bulan_target,
        "evaluasi": evaluasi,
    }


def reset_pengeluaran_bulan(
    bulan: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Hapus seluruh catatan pengeluaran pada satu bulan (default bulan ini)."""
    bulan_target, err = _validasi_bulan(bulan)
    if err or bulan_target is None:
        return {"action": "invalid", "error": err or "Bulan tidak valid."}

    sid = _resolve_student_id(student_id)
    terhapus = 0
    for _ in range(5):
        batch = repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200)
        if not batch:
            break
        hapus_putaran = 0
        for item in batch:
            eid = item.get("id")
            if eid and repo.delete_financial_expense(str(eid)):
                hapus_putaran += 1
        terhapus += hapus_putaran
        if hapus_putaran == 0:
            break

    budget = repo.get_financial_budget(sid)
    evaluasi = planning.evaluasi_arus_kas(
        budget,
        repo.list_financial_expenses(sid, bulan_prefix=bulan_target, limit=200),
    )
    return {
        "action": "expenses_reset",
        "bulan": bulan_target,
        "deleted_count": terhapus,
        "evaluasi": evaluasi,
    }


def minta_klarifikasi(pesan: str) -> dict[str, Any]:
    return {"action": "clarify", "error": pesan}


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="atur_anggaran_bulanan",
        description="Tetapkan total anggaran bulanan mahasiswa dan hitung pembagian pos 50/20/20/10.",
        parameters=object_schema(
            {
                "anggaran_bulanan": {"type": "number", "minimum": 0},
                "mata_uang": {"type": "string", "description": "Kode mata uang, mis. IDR, USD, GBP"},
                "student_id": {"type": "string"},
            },
            required=["anggaran_bulanan"],
        ),
        handler=atur_anggaran_bulanan,
    ),
    Tool(
        name="catat_pengeluaran",
        description="Catat transaksi pengeluaran mahasiswa (makan, kos, buku, kursus, tes bahasa, pribadi).",
        parameters=object_schema(
            {
                "deskripsi": {"type": "string"},
                "jumlah": {"type": "number", "minimum": 1},
                "kategori": {"type": "string", "enum": list(FINANCE_CATEGORIES)},
                "tanggal": {"type": "string", "description": "Format ISO YYYY-MM-DD"},
                "student_id": {"type": "string"},
            },
            required=["deskripsi", "jumlah"],
        ),
        handler=catat_pengeluaran,
    ),
    Tool(
        name="ubah_pengeluaran_by_query",
        description="Ubah deskripsi, nominal, kategori, atau tanggal pengeluaran yang sudah ada (ID, 'terakhir', atau kata kunci deskripsi).",
        parameters=object_schema(
            {
                "target": {"type": "string", "description": "ID transaksi, 'terakhir', atau deskripsi lama"},
                "deskripsi_baru": {"type": "string"},
                "jumlah_baru": {"type": "number", "minimum": 1},
                "kategori_baru": {"type": "string", "enum": list(FINANCE_CATEGORIES)},
                "tanggal_baru": {"type": "string", "description": "Format ISO YYYY-MM-DD"},
                "bulan": {"type": "string", "description": "Bulan pencarian YYYY-MM (opsional)"},
                "student_id": {"type": "string"},
            },
            required=["target"],
        ),
        handler=ubah_pengeluaran_by_query,
    ),
    Tool(
        name="daftar_pengeluaran",
        description="Tampilkan daftar catatan pengeluaran per bulan beserta ID transaksi (opsional filter kategori).",
        parameters=object_schema(
            {
                "bulan": {"type": "string", "description": "Format YYYY-MM (default bulan ini)"},
                "kategori": {"type": "string", "enum": list(FINANCE_CATEGORIES)},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "student_id": {"type": "string"},
            }
        ),
        handler=daftar_pengeluaran,
    ),
    Tool(
        name="ringkasan_keuangan",
        description="Lihat ringkasan anggaran bulanan, total pengeluaran, transaksi terbaru, sisa dana, dan evaluasi.",
        parameters=object_schema(
            {
                "bulan": {"type": "string", "description": "Format YYYY-MM (default bulan ini)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "student_id": {"type": "string"},
            }
        ),
        handler=ringkasan_keuangan,
    ),
    Tool(
        name="simulasi_dana_beasiswa",
        description="Hitung rencana tabungan untuk target biaya tes TOEFL/IELTS atau persiapan beasiswa.",
        parameters=object_schema(
            {
                "nama_target": {"type": "string"},
                "target_biaya": {"type": "number", "minimum": 1},
                "dana_terkumpul": {"type": "number", "minimum": 0},
                "nabung_per_bulan": {"type": "number", "minimum": 0},
                "deadline_bulan": {"type": "integer", "minimum": 1, "maximum": 60},
            },
            required=["nama_target", "target_biaya"],
        ),
        handler=simulasi_dana_beasiswa,
    ),
    Tool(
        name="estimasi_biaya_negara",
        description="Cek estimasi biaya hidup bulanan dan dana persiapan awal untuk negara tujuan studi.",
        parameters=object_schema({"negara": {"type": "string"}, "student_id": {"type": "string"}}),
        handler=estimasi_biaya_negara,
    ),
    Tool(
        name="hapus_pengeluaran",
        description="Hapus satu catatan pengeluaran berdasarkan ID.",
        parameters=object_schema(
            {"expense_id": {"type": "string"}, "student_id": {"type": "string"}},
            required=["expense_id"],
        ),
        handler=hapus_pengeluaran,
    ),
    Tool(
        name="hapus_pengeluaran_by_query",
        description="Hapus pengeluaran terakhir atau berdasarkan deskripsi/ID transaksi.",
        parameters=object_schema(
            {
                "kata": {"type": "string"},
                "bulan": {"type": "string", "description": "Format YYYY-MM (opsional)"},
                "student_id": {"type": "string"},
            },
            required=["kata"],
        ),
        handler=hapus_pengeluaran_by_query,
    ),
    Tool(
        name="reset_pengeluaran_bulan",
        description="Hapus seluruh catatan pengeluaran pada satu bulan (default bulan ini).",
        parameters=object_schema(
            {
                "bulan": {"type": "string", "description": "Format YYYY-MM (default bulan ini)"},
                "student_id": {"type": "string"},
            }
        ),
        handler=reset_pengeluaran_bulan,
    ),
    Tool(
        name="minta_klarifikasi",
        description="Minta nominal/detail yang belum lengkap sebelum menyimpan perubahan keuangan.",
        parameters=object_schema({"pesan": {"type": "string"}}, required=["pesan"]),
        handler=minta_klarifikasi,
    ),
)


# ═══════════════════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════════════════
def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action in ("invalid", "not_found", "clarify", "error"):
        return facts.get("error", "Data keuangan belum lengkap atau tidak valid.")

    if action == "budget_set":
        cur = facts.get("mata_uang", "IDR")
        baris = [
            f"Anggaran bulanan diatur ke **{_format_angka(facts.get('anggaran_bulanan', 0), cur)}** "
            f"(bulan {facts.get('bulan')})",
            f"- Sisa anggaran saat ini: **{_format_angka(facts.get('sisa_anggaran', 0), cur)}** "
            f"(terpakai {facts.get('rasio_terpakai_persen', 0)}%)",
            "",
            "**Pembagian Alokasi (50/20/20/10)**",
        ]
        for kat in facts.get("rincian_kategori", []):
            baris.append(
                f"- {kat['label']}: **{_format_angka(kat['alokasi'], cur)}** "
                f"(terpakai {_format_angka(kat['terpakai'], cur)})"
            )
        return "\n".join(baris)

    if action in ("expense_added", "expense_updated"):
        exp = facts.get("expense") or {}
        ev = facts.get("evaluasi") or {}
        cur = ev.get("mata_uang", "IDR")
        judul = "Pengeluaran dicatat" if action == "expense_added" else "Pengeluaran diperbarui"
        info_id = f" (`{exp['id']}`)" if exp.get("id") else ""
        baris = [
            f"{judul}: **{exp.get('deskripsi')}**{info_id} ({exp.get('kategori')})",
            f"- Nominal: **{_format_angka(exp.get('jumlah', 0), cur)}** ({exp.get('tanggal')})",
            f"- Sisa anggaran ({facts.get('bulan')}): **{_format_angka(ev.get('sisa_anggaran', 0), cur)}** "
            f"(terpakai {ev.get('rasio_terpakai_persen', 0)}%)",
        ]
        for saran in ev.get("rekomendasi") or []:
            baris.append(f"- Catatan: {saran}")
        return "\n".join(baris)

    if action == "expenses":
        ev = facts.get("evaluasi") or {}
        cur = ev.get("mata_uang", "IDR")
        items = facts.get("items") or []
        label_kat = (
            f" · kategori **{facts['kategori_filter']}**"
            if facts.get("kategori_filter")
            else ""
        )
        if not items:
            return f"Belum ada catatan pengeluaran untuk bulan **{facts.get('bulan')}**{label_kat}."
        baris = [
            f"**Daftar Pengeluaran ({facts.get('bulan')}{label_kat}) — {facts.get('count')} transaksi**",
            *_format_baris_transaksi(items, cur),
            "",
            f"Subtotal tampil: **{_format_angka(facts.get('subtotal', 0), cur)}** · "
            f"Sisa anggaran bulan ini: **{_format_angka(ev.get('sisa_anggaran', 0), cur)}**",
        ]
        return "\n".join(baris)

    if action == "summary":
        cur = facts.get("mata_uang", "IDR")
        status_label = _STATUS_LABEL.get(facts.get("status", ""), facts.get("status", ""))
        baris = [
            f"**Ringkasan Keuangan ({facts.get('bulan')}) — Status: {status_label}**",
            f"- Anggaran bulanan: **{_format_angka(facts.get('anggaran_bulanan', 0), cur)}**",
            f"- Total terpakai: **{_format_angka(facts.get('total_terpakai', 0), cur)}** "
            f"({facts.get('rasio_terpakai_persen', 0)}%)",
            f"- Sisa anggaran: **{_format_angka(facts.get('sisa_anggaran', 0), cur)}**",
            "",
            "**Rincian per Pos**",
        ]
        for kat in facts.get("rincian_kategori", []):
            baris.append(
                f"- {kat['label']}: {_format_angka(kat['terpakai'], cur)} / "
                f"{_format_angka(kat['alokasi'], cur)} ({kat['persen_terpakai']}%)"
            )
        daftar = facts.get("daftar_pengeluaran") or []
        if daftar:
            baris.append("")
            baris.append(
                f"**Transaksi Terbaru ({len(daftar)} dari {facts.get('total_transaksi', len(daftar))})**"
            )
            baris.extend(_format_baris_transaksi(daftar, cur))
        if facts.get("rekomendasi"):
            baris.append("")
            baris.append("**Evaluasi & Saran**")
            for saran in facts["rekomendasi"]:
                baris.append(f"- {saran}")
        return "\n".join(baris)

    if action == "simulation":
        baris = [
            f"**Simulasi Dana: {facts.get('nama_target')}**",
            f"- Target biaya: **{_format_angka(facts.get('target_biaya', 0))}**",
            f"- Dana terkumpul: **{_format_angka(facts.get('dana_terkumpul', 0))}**",
            f"- Kekurangan dana: **{_format_angka(facts.get('kekurangan', 0))}**",
            f"- Saran tabungan: **{_format_angka(facts.get('saran_nabung_bulanan', 0))}/bulan**",
        ]
        if facts.get("estimasi_bulan"):
            baris.append(f"- Estimasi tercapai: **{facts['estimasi_bulan']} bulan**")
        baris.append(f"- Keterangan: {facts.get('catatan')}")
        return "\n".join(baris)

    if action == "country_cost":
        return (
            f"**Estimasi Biaya Studi — {facts.get('negara')}**\n"
            f"- Perkiraan biaya hidup: **{facts.get('biaya_hidup_bulanan')}/bulan**\n"
            f"- Dana persiapan awal: **{_format_angka(facts.get('dana_persiapan_awal', 0))}**\n"
            f"- Komponen persiapan: {facts.get('rincian')}"
        )

    if action == "deleted":
        ket = (
            f" (**{facts['deskripsi']}**)"
            if facts.get("deskripsi")
            else (f" (`{facts['id']}`)" if facts.get("id") else "")
        )
        ev = facts.get("evaluasi") or {}
        if ev:
            cur = ev.get("mata_uang", "IDR")
            return (
                f"Catatan pengeluaran{ket} berhasil dihapus.\n"
                f"- Sisa anggaran sekarang: **{_format_angka(ev.get('sisa_anggaran', 0), cur)}** "
                f"(terpakai {ev.get('rasio_terpakai_persen', 0)}%)"
            )
        return f"Catatan pengeluaran{ket} berhasil dihapus dan dashboard sudah diperbarui."

    if action == "expenses_reset":
        ev = facts.get("evaluasi") or {}
        cur = ev.get("mata_uang", "IDR")
        return (
            f"Sebanyak **{facts.get('deleted_count', 0)} catatan pengeluaran** bulan "
            f"**{facts.get('bulan')}** telah dihapus.\n"
            f"- Sisa anggaran sekarang: **{_format_angka(ev.get('sisa_anggaran', 0), cur)}**"
        )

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
    return bersih.strip(" -:,.")


def _ekstrak_simulasi(query: str, text: str) -> ToolCall:
    sisa = _pra_bersih_teks_nominal(query)
    nabung_per_bulan = 0.0
    dana_terkumpul = 0.0

    pola_nabung = (
        r"(?:nabung|menabung|sisihkan|simpan)\s+(?:rp\.?\s*)?"
        r"(?P<num>\d+(?:[.,]\d+)*)\s*(?P<satuan>miliar|milyar|juta|jt|ribu|rb|k)?"
        r"(?:\s*(?:per\s*bulan|/\s*bulan|sebulan))?",
        r"(?P<num>\d+(?:[.,]\d+)*)\s*(?P<satuan>miliar|milyar|juta|jt|ribu|rb|k)?"
        r"\s*(?:per\s*bulan|/\s*bulan|sebulan)",
    )
    for pola in pola_nabung:
        m = re.search(pola, sisa, flags=re.IGNORECASE)
        if m:
            val = _parse_angka_token(m.group("num"), m.group("satuan"))
            if val is not None and val >= 100:
                nabung_per_bulan = val
                sisa = (sisa[: m.start()] + " " + sisa[m.end() :]).strip()
                break

    m_terkumpul = re.search(
        r"(?:sudah\s+(?:terkumpul|punya|ada)|dana\s+terkumpul|tabungan\s+(?:sekarang|saat\s+ini)|modal(?:\s+awal)?)"
        r"\s+(?:rp\.?\s*)?(?P<num>\d+(?:[.,]\d+)*)\s*(?P<satuan>miliar|milyar|juta|jt|ribu|rb|k)?",
        sisa,
        flags=re.IGNORECASE,
    )
    if m_terkumpul:
        val = _parse_angka_token(m_terkumpul.group("num"), m_terkumpul.group("satuan"))
        if val is not None and val >= 0:
            dana_terkumpul = val
            sisa = (sisa[: m_terkumpul.start()] + " " + sisa[m_terkumpul.end() :]).strip()

    sisa_angka = _ekstrak_nominal(sisa)
    nama_target = (
        "Tes IELTS"
        if "ielts" in text
        else ("Tes TOEFL iBT" if "toefl" in text else "Persiapan Beasiswa")
    )

    target: float | None = sisa_angka[0] if sisa_angka else None
    if target is None:
        if "ielts" in text:
            target = 3_200_000.0
        else:
            return ToolCall(
                name="minta_klarifikasi",
                arguments={
                    "pesan": (
                        "Sebutkan target biaya yang ingin disimulasikan, misalnya: "
                        "**simulasi tabungan 5 juta dalam 10 bulan** atau "
                        "**simulasi nabung 500 ribu per bulan untuk IELTS 3.2 juta**."
                    )
                },
            )

    if dana_terkumpul == 0.0 and len(sisa_angka) > 1:
        dana_terkumpul = sisa_angka[1]

    bulan = _ekstrak_bulan(query)
    args: dict[str, Any] = {
        "nama_target": nama_target,
        "target_biaya": target,
        "dana_terkumpul": dana_terkumpul,
    }
    if nabung_per_bulan > 0:
        args["nabung_per_bulan"] = nabung_per_bulan
    if bulan is not None:
        args["deadline_bulan"] = bulan
    return ToolCall(name="simulasi_dana_beasiswa", arguments=args)


def _ekstrak_ubah_pengeluaran(raw: str, bulan: str | None) -> ToolCall:
    m_rename = re.search(
        r"\b(?:ubah|ganti|edit)\s+deskripsi\s+(?:pengeluaran|transaksi|catatan)?\s*(.+?)\s+"
        r"(?:menjadi|jadi|ke)\s+(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_rename:
        args: dict[str, Any] = {
            "target": _bersihkan_teks_pinggir(m_rename.group(1)),
            "deskripsi_baru": _bersihkan_teks_pinggir(m_rename.group(2)),
        }
        if bulan:
            args["bulan"] = bulan
        return ToolCall(name="ubah_pengeluaran_by_query", arguments=args)

    isi = re.sub(
        r"^(?:tolong\s+)?(?:ubah|edit|ganti|koreksi)\s+(?:pengeluaran|transaksi|catatan)\s+",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip()

    bagian = re.split(r"\s+(?:menjadi|jadi|ke)\s+", isi, maxsplit=1, flags=re.IGNORECASE)
    args_ubah: dict[str, Any] = {}
    if bulan:
        args_ubah["bulan"] = bulan

    if len(bagian) == 2:
        target_raw, nilai_raw = bagian[0], bagian[1]
        tgl_baru = _ekstrak_tanggal_input(nilai_raw)
        kat_baru = _ekstrak_kategori_eksplisit(nilai_raw)
        angka_baru = _ekstrak_nominal(nilai_raw)

        sisa_desk = _RE_TANGGAL_ISO.sub(" ", nilai_raw)
        sisa_desk = _RE_KATEGORI_EKSPLISIT.sub(" ", sisa_desk)
        sisa_desk = _RE_NOMINAL.sub(" ", sisa_desk)
        sisa_desk = re.sub(
            r"\b(?:tanggal|tgl|nominal|jumlah|rp\.?|idr|usd|gbp|aud|eur|jpy|hari\s+ini|kemarin)\b",
            " ",
            sisa_desk,
            flags=re.IGNORECASE,
        )
        sisa_desk = _bersihkan_teks_pinggir(sisa_desk)

        if kat_baru is None and normalize(sisa_desk) in {
            "pokok",
            "akademik",
            "tabungan",
            "pribadi",
        }:
            kat_baru = planning.normalisasi_kategori(sisa_desk)
            sisa_desk = ""

        args_ubah["target"] = _bersihkan_teks_pinggir(target_raw)
        if angka_baru:
            args_ubah["jumlah_baru"] = angka_baru[0]
        if kat_baru:
            args_ubah["kategori_baru"] = kat_baru
        if tgl_baru:
            args_ubah["tanggal_baru"] = tgl_baru
        if len(sisa_desk) >= 2:
            args_ubah["deskripsi_baru"] = sisa_desk
    else:
        tgl_baru = _ekstrak_tanggal_input(isi)
        kat_baru = _ekstrak_kategori_eksplisit(isi)
        angka_baru = _ekstrak_nominal(isi)
        sisa_target = _RE_TANGGAL_ISO.sub(" ", isi)
        sisa_target = _RE_KATEGORI_EKSPLISIT.sub(" ", sisa_target)
        sisa_target = _RE_NOMINAL.sub(" ", sisa_target)
        sisa_target = re.sub(r"\b(?:tanggal|tgl|nominal|jumlah)\b", " ", sisa_target, flags=re.IGNORECASE)
        args_ubah["target"] = _bersihkan_teks_pinggir(sisa_target)
        if angka_baru:
            args_ubah["jumlah_baru"] = angka_baru[0]
        if kat_baru:
            args_ubah["kategori_baru"] = kat_baru
        if tgl_baru:
            args_ubah["tanggal_baru"] = tgl_baru

    if not any(
        k in args_ubah
        for k in ("deskripsi_baru", "jumlah_baru", "kategori_baru", "tanggal_baru")
    ):
        return ToolCall(
            name="minta_klarifikasi",
            arguments={
                "pesan": (
                    "Sebutkan perubahan yang diinginkan, misalnya: "
                    "**ubah pengeluaran makan siang jadi 35000** atau "
                    "**ubah pengeluaran kopi jadi kategori pribadi 20000**."
                )
            },
        )
    return ToolCall(name="ubah_pengeluaran_by_query", arguments=args_ubah)


def detect_intent(query: str) -> ToolCall | None:
    raw = " ".join((query or "").strip().split())
    text = normalize(query)
    angka = _ekstrak_nominal(raw)
    bulan_filter = _ekstrak_bulan_input(raw)
    batas = batas_diminta(raw)

    # 1. Reset seluruh pengeluaran bulan.
    if any(
        k in text
        for k in (
            "reset pengeluaran",
            "hapus semua pengeluaran",
            "kosongkan pengeluaran",
            "reset transaksi",
            "hapus semua transaksi",
        )
    ):
        args_reset: dict[str, Any] = {}
        if bulan_filter:
            args_reset["bulan"] = bulan_filter
        return ToolCall(name="reset_pengeluaran_bulan", arguments=args_reset)

    # 2. Hapus satu pengeluaran.
    if any(
        k in text
        for k in (
            "hapus pengeluaran",
            "batalkan pengeluaran",
            "hapus transaksi",
            "hapus catatan pengeluaran",
            "hapus catatan",
        )
    ):
        kata = re.sub(
            r"\b(?:tolong|hapus|batalkan|pengeluaran|transaksi|catatan|bulan\s+lalu)\b",
            " ",
            raw,
            flags=re.IGNORECASE,
        )
        kata = _RE_BULAN_ISO.sub(" ", kata)
        kata = _bersihkan_teks_pinggir(kata) or "terakhir"
        args_hapus: dict[str, Any] = {"kata": kata}
        if bulan_filter:
            args_hapus["bulan"] = bulan_filter
        return ToolCall(name="hapus_pengeluaran_by_query", arguments=args_hapus)

    # 3. Ubah satu pengeluaran.
    if any(
        k in text
        for k in (
            "ubah pengeluaran",
            "edit pengeluaran",
            "ganti pengeluaran",
            "koreksi pengeluaran",
            "ubah transaksi",
            "edit transaksi",
            "ubah deskripsi pengeluaran",
        )
    ):
        return _ekstrak_ubah_pengeluaran(raw, bulan_filter)

    # 4. Atur / ubah anggaran bulanan.
    kata_set_budget = (
        "atur anggaran",
        "set anggaran",
        "ubah anggaran",
        "ganti anggaran",
        "edit anggaran",
        "buat anggaran",
        "atur budget",
        "set budget",
        "ubah budget",
        "ganti budget",
    )
    if any(k in text for k in kata_set_budget) or (
        ("anggaran bulanan" in text or "budget bulanan" in text) and bool(angka)
    ):
        if not angka:
            if any(k in text for k in ("buat anggaran", "evaluasi", "cek", "lihat", "sisa")):
                return ToolCall(
                    name="ringkasan_keuangan",
                    arguments={"bulan": bulan_filter} if bulan_filter else {},
                )
            return ToolCall(
                name="minta_klarifikasi",
                arguments={
                    "pesan": (
                        "Sebutkan nominal anggaran bulanan yang ingin diatur, misalnya: "
                        "**atur anggaran 2.500.000 IDR**."
                    )
                },
            )
        cur = _ekstrak_mata_uang(raw)
        args_budget: dict[str, Any] = {"anggaran_bulanan": angka[0]}
        if cur:
            args_budget["mata_uang"] = cur
        return ToolCall(name="atur_anggaran_bulanan", arguments=args_budget)

    # 5. Daftar pengeluaran per bulan / kategori.
    if any(
        k in text
        for k in (
            "daftar pengeluaran",
            "riwayat pengeluaran",
            "list pengeluaran",
            "lihat pengeluaran",
            "semua pengeluaran",
            "daftar transaksi",
            "riwayat transaksi",
        )
    ):
        args_list: dict[str, Any] = {"limit": batas if batas is not None else 30}
        if bulan_filter:
            args_list["bulan"] = bulan_filter
        for kat in ("pokok", "akademik", "tabungan", "pribadi"):
            if re.search(rf"\b{kat}\b", text):
                args_list["kategori"] = kat
                break
        return ToolCall(name="daftar_pengeluaran", arguments=args_list)

    # 6. Catat pengeluaran baru (hindari tabrakan dengan "catat kegiatan/tugas").
    if any(
        k in text
        for k in ("catat", "tambah pengeluaran", "beli ", "bayar ", "keluar uang")
    ) and not any(k in text for k in ("kegiatan", "tugas", "jadwal", "agenda")):
        if not angka:
            return ToolCall(
                name="minta_klarifikasi",
                arguments={
                    "pesan": (
                        "Sebutkan nominal pengeluarannya, misalnya: "
                        "**catat makan siang 25000 pokok**."
                    )
                },
            )
        tgl = _ekstrak_tanggal_input(raw)
        args_catat: dict[str, Any] = {
            "deskripsi": _bersihkan_deskripsi(raw),
            "jumlah": angka[0],
            "kategori": _tebak_kategori(text),
        }
        if tgl:
            args_catat["tanggal"] = tgl
        return ToolCall(name="catat_pengeluaran", arguments=args_catat)

    # 7. Simulasi tabungan / target dana beasiswa.
    if any(
        k in text
        for k in (
            "simulasi",
            "target dana",
            "tabungan",
            "nabung",
            "biaya ielts",
            "biaya toefl",
        )
    ):
        return _ekstrak_simulasi(raw, text)

    # 8. Estimasi biaya hidup negara tujuan.
    if any(
        k in text for k in ("biaya hidup", "estimasi biaya", "biaya studi", "dana awal")
    ):
        negara_target = _ekstrak_negara_tujuan(text)
        return ToolCall(
            name="estimasi_biaya_negara",
            arguments={"negara": negara_target} if negara_target else {},
        )

    # 9. Evaluasi / ringkasan keuangan.
    if any(
        k in text
        for k in (
            "keuangan",
            "anggaran",
            "budget",
            "saldo",
            "sisa uang",
            "hemat",
            "defisit",
            "surplus",
            "arus kas",
            "cashflow",
            "evaluasi pengeluaran",
            "pengeluaran",
        )
    ):
        args_sum: dict[str, Any] = {}
        if bulan_filter:
            args_sum["bulan"] = bulan_filter
        if batas is not None:
            args_sum["limit"] = batas
        return ToolCall(name="ringkasan_keuangan", arguments=args_sum)

    return None