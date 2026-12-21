"""Layanan notifikasi email: deadline beasiswa & pengingat kegiatan.

Aturan pengiriman:
  - Ambang bawaan H-7 dan H-3.
  - Sebuah beasiswa/kegiatan dinotifikasi bila sisanya 0..ambang hari (bukan hanya
    tepat 7/3) supaya pengingat tetap terkirim walau server sempat mati.
  - Setiap (jenis, ref_id, ambang) hanya dikirim SEKALI (dijaga tabel
    notification_log), jadi tidak ada email dobel.
  - Bila SMTP belum diisi, status dicatat "simulasi" agar fitur tetap bisa
    didemokan tanpa akun email.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Iterable

from backend.core.config import get_settings
from backend.db import repositories as repo
from backend.integrations.email_sender import EmailError, buat_sender
from shared.utils import normalize

logger = logging.getLogger(__name__)

#: Ambang hari pengingat: H-7 dan H-3.
AMBANG_BAWAAN: tuple[int, ...] = (7, 3)


def _sisa_hari(tanggal: str | None, sekarang: date) -> int | None:
    if not tanggal:
        return None
    try:
        nilai = date.fromisoformat(str(tanggal)[:10])
    except ValueError:
        return None
    return (nilai - sekarang).days


def kandidat_beasiswa(
    ambang: Iterable[int] = AMBANG_BAWAAN,
    *,
    student_id: str | None = None,
    sekarang: date | None = None,
) -> list[dict[str, Any]]:
    """Beasiswa yang deadline-nya mendekati ambang dan belum dinotifikasi."""
    hari_ini = sekarang or date.today()
    # Menaik: H-3 dicek dulu. Bila sisa 5 hari, H-3 tidak cocok sehingga
    # dipakai H-7; bila sisa 2 hari, tercatat sebagai H-3.
    daftar_ambang = sorted({int(nilai) for nilai in ambang if int(nilai) > 0})

    hasil: list[dict[str, Any]] = []
    for beasiswa in repo.list_scholarships():
        sisa = _sisa_hari(beasiswa.deadline, hari_ini)
        if sisa is None or sisa < 0:
            continue

        for batas in daftar_ambang:
            if sisa > batas:
                continue
            if repo.notifikasi_sudah("beasiswa", beasiswa.id, batas):
                continue
            hasil.append(
                {
                    "id": beasiswa.id,
                    "nama": beasiswa.name,
                    "penyedia": beasiswa.provider,
                    "negara": beasiswa.country,
                    "deadline": beasiswa.deadline,
                    "sisa_hari": sisa,
                    "ambang": batas,
                    "tautan": beasiswa.apply_url or beasiswa.source_url,
                }
            )
            break  # cukup satu pengingat terdekat per beasiswa

    return sorted(hasil, key=lambda item: (item["sisa_hari"], item["nama"]))


def kandidat_kegiatan(
    ambang: Iterable[int] = AMBANG_BAWAAN,
    *,
    student_id: str | None = None,
    sekarang: date | None = None,
    harian: bool | None = None,
) -> list[dict[str, Any]]:
    """Kegiatan yang tenggatnya mendekati ambang dan belum dinotifikasi.

    Mode HARIAN (bawaan dari settings): pengingat dikirim SETIAP HARI selama
    sisa <= notifikasi_harian_kegiatan, sampai hari-H. Kuncinya memakai sisa hari,
    jadi besok (sisa berkurang) terkirim lagi, tetapi hari yang sama tidak dobel.
    """
    hari_ini = sekarang or date.today()
    settings = get_settings()

    if harian is None:
        harian = int(settings.notifikasi_harian_kegiatan) > 0

    if harian:
        daftar_ambang = [max(int(settings.notifikasi_harian_kegiatan), 1)]
    else:
        # Menaik: H-3 dicek dulu, baru H-7.
        daftar_ambang = sorted({int(nilai) for nilai in ambang if int(nilai) > 0})

    hasil: list[dict[str, Any]] = []
    for kegiatan in repo.list_activities(student_id=student_id, hanya_belum=True, limit=200):
        sisa = _sisa_hari(kegiatan.tenggat, hari_ini)
        if sisa is None or sisa < 0:
            continue

        for batas in daftar_ambang:
            if sisa > batas:
                continue
            kunci = sisa if harian else batas
            if repo.notifikasi_sudah("kegiatan", kegiatan.id, kunci):
                continue
            hasil.append(
                {
                    "id": kegiatan.id,
                    "nama": kegiatan.nama,
                    "tenggat": kegiatan.tenggat,
                    "sisa_hari": sisa,
                    "ambang": kunci,
                    "harian": bool(harian),
                }
            )
            break

    return sorted(hasil, key=lambda item: (item["sisa_hari"], item["nama"]))


def _penerima(student_id: str | None = None) -> str | None:
    profil = repo.get_student(student_id)
    email = (profil.email or "").strip() if profil else ""
    return email if "@" in email else None


def _render_beasiswa(items: list[dict[str, Any]], nama: str) -> tuple[str, str, str]:
    subjek = (
        f"[Beasiswa Agent] {len(items)} beasiswa akan tutup dalam "
        f"{min(item['sisa_hari'] for item in items)}-"
        f"{max(item['sisa_hari'] for item in items)} hari"
    )

    baris_teks = [f"Halo {nama},", "", "Beasiswa berikut segera ditutup:", ""]
    baris_html = [
        f"<p>Halo <strong>{nama}</strong>,</p>",
        "<p>Beasiswa berikut segera ditutup:</p><ul>",
    ]

    for item in items:
        sisa = item["sisa_hari"]
        keterangan = "TUTUP HARI INI" if sisa == 0 else f"{sisa} hari lagi"
        tautan = item.get("tautan") or "-"
        baris_teks.append(
            f"- {item['nama']} ({item['penyedia']} · {item['negara']})\n"
            f"  Deadline: {item['deadline']} — {keterangan}\n"
            f"  Pendaftaran: {tautan}"
        )
        baris_html.append(
            f"<li><strong>{item['nama']}</strong> ({item['penyedia']} · "
            f"{item['negara']})<br>Deadline: {item['deadline']} — "
            f"<strong>{keterangan}</strong><br>"
            f"<a href=\"{tautan}\">Buka halaman pendaftaran</a></li>"
        )

    baris_teks += ["", "Semangat, jangan sampai terlewat!", "— Beasiswa Agent"]
    baris_html.append("</ul><p>Semangat, jangan sampai terlewat!</p>")
    return subjek, "\n".join(baris_teks), "".join(baris_html)


def _render_kegiatan(items: list[dict[str, Any]], nama: str) -> tuple[str, str, str]:
    subjek = f"[Beasiswa Agent] {len(items)} kegiatan mendekati tenggat"
    baris_teks = [f"Halo {nama},", "", "Kegiatan dengan tenggat terdekat:", ""]
    baris_html = [
        f"<p>Halo <strong>{nama}</strong>,</p>",
        "<p>Kegiatan dengan tenggat terdekat:</p><ul>",
    ]

    for item in items:
        sisa = item["sisa_hari"]
        keterangan = "TENGGAT HARI INI" if sisa == 0 else f"{sisa} hari lagi"
        baris_teks.append(f"- {item['nama']} — {item['tenggat']} ({keterangan})")
        baris_html.append(
            f"<li>{item['nama']} — {item['tenggat']} (<strong>{keterangan}</strong>)</li>"
        )

    baris_teks += ["", "Atur jadwalnya di tab Jadwal.", "— Beasiswa Agent"]
    baris_html.append("</ul><p>Atur jadwalnya di tab Jadwal.</p>")
    return subjek, "\n".join(baris_teks), "".join(baris_html)


def _kirim_dan_catat(
    *,
    jenis: str,
    items: list[dict[str, Any]],
    subjek: str,
    teks: str,
    html: str,
    penerima: str,
    sender: Any,
) -> dict[str, int]:
    settings = get_settings()
    terkirim = gagal = simulasi = 0
    pesan_error: str | None = None

    if not settings.notifikasi_email_aktif or not sender.siap:
        status = "simulasi"
        keterangan = (
            "SMTP belum dikonfigurasi" if not sender.siap else "notifikasi dimatikan"
        )
    else:
        try:
            sender.kirim(penerima, subjek, teks, html)
            status, keterangan = "terkirim", None
        except EmailError as exc:
            status, keterangan = "gagal", exc.message
            pesan_error = exc.message

    if status == "simulasi":
        # Jangan dicatat: kalau SMTP baru diisi nanti, notifikasi ini masih harus
        # terkirim (kalau dicatat, sistem menganggapnya sudah terkirim).
        return {"terkirim": 0, "gagal": 0, "simulasi": len(items), "_error": None}

    for item in items:
        ok = repo.notifikasi_catat(
            jenis=jenis,
            ref_id=item["id"],
            ambang=int(item["ambang"]),
            penerima=penerima,
            status=status,
            keterangan=keterangan,
        )
        if not ok:
            continue
        if status == "terkirim":
            terkirim += 1
        elif status == "simulasi":
            simulasi += 1
        else:
            gagal += 1

    return {
        "terkirim": terkirim,
        "gagal": gagal,
        "simulasi": simulasi,
        "_error": pesan_error,
    }


def kirim_notifikasi_beasiswa(
    ambang: Iterable[int] = AMBANG_BAWAAN,
    *,
    student_id: str | None = None,
    sekarang: date | None = None,
    sender: Any = None,
) -> dict[str, Any]:
    """Kirim email pengingat deadline beasiswa."""
    items = kandidat_beasiswa(ambang, student_id=student_id, sekarang=sekarang)
    if not items:
        return {
            "action": "no_candidates",
            "pesan": "Tidak ada beasiswa yang masuk jendela pengingat saat ini.",
            "items": [],
        }

    penerima = _penerima(student_id)
    if penerima is None:
        return {
            "action": "no_email",
            "pesan": "Email mahasiswa belum diisi di profil, jadi notifikasi tidak bisa dikirim.",
            "items": items,
        }

    profil = repo.get_student(student_id)
    subjek, teks, html = _render_beasiswa(items, (profil.name if profil else "Mahasiswa"))
    klien = sender or buat_sender()

    hasil = _kirim_dan_catat(
        jenis="beasiswa",
        items=items,
        subjek=subjek,
        teks=teks,
        html=html,
        penerima=penerima,
        sender=klien,
    )

    return {
        "action": "sent" if hasil["terkirim"] else "not_sent",
        "penerima": penerima,
        "jumlah": len(items),
        "status_smtp": "aktif" if klien.siap else "belum_dikonfigurasi",
        "items": items,
        **{k: v for k, v in hasil.items() if not k.startswith("_")},
        "error": hasil.get("_error"),
    }


def kirim_pengingat_kegiatan(
    ambang: Iterable[int] = AMBANG_BAWAAN,
    *,
    student_id: str | None = None,
    sekarang: date | None = None,
    sender: Any = None,
    harian: bool | None = None,
) -> dict[str, Any]:
    """Kirim email pengingat tenggat kegiatan (harian sampai hari-H)."""
    items = kandidat_kegiatan(
        ambang, student_id=student_id, sekarang=sekarang, harian=harian
    )
    if not items:
        return {
            "action": "no_candidates",
            "pesan": "Tidak ada kegiatan yang masuk jendela pengingat saat ini.",
            "items": [],
        }

    penerima = _penerima(student_id)
    if penerima is None:
        return {
            "action": "no_email",
            "pesan": "Email mahasiswa belum diisi di profil.",
            "items": items,
        }

    profil = repo.get_student(student_id)
    subjek, teks, html = _render_kegiatan(items, (profil.name if profil else "Mahasiswa"))
    klien = sender or buat_sender()

    hasil = _kirim_dan_catat(
        jenis="kegiatan",
        items=items,
        subjek=subjek,
        teks=teks,
        html=html,
        penerima=penerima,
        sender=klien,
    )

    return {
        "action": "sent" if hasil["terkirim"] else "not_sent",
        "penerima": penerima,
        "jumlah": len(items),
        "status_smtp": "aktif" if klien.siap else "belum_dikonfigurasi",
        "items": items,
        **{k: v for k, v in hasil.items() if not k.startswith("_")},
        "error": hasil.get("_error"),
    }


def status_notifikasi() -> dict[str, Any]:
    """Ringkasan konfigurasi & riwayat pengiriman."""
    settings = get_settings()
    sender = buat_sender()
    profil = repo.get_student()
    email = (profil.email or "").strip() if profil else ""

    return {
        "smtp_ready": sender.siap,
        "aktif": settings.notifikasi_email_aktif,
        "host": settings.smtp_host or None,
        "pengirim": settings.alamat_pengirim or None,
        "penerima": email if "@" in email else None,
        "ambang_hari": list(AMBANG_BAWAAN),
        "beasiswa_menunggu": len(kandidat_beasiswa()),
        "kegiatan_menunggu": len(kandidat_kegiatan()),
        "riwayat": repo.notifikasi_terakhir(limit=10),
        "waktu_server": datetime.now().isoformat(timespec="seconds"),
    }
