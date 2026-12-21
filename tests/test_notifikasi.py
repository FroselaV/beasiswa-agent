"""Test notifikasi email: jendela deadline, anti-dobel, dan mode simulasi."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.notifications import service
from shared.schemas import Scholarship, StudentProfile


def _beasiswa(id_: str, tenggat: date) -> Scholarship:
    return Scholarship(
        id=id_,
        name=f"Beasiswa {id_}",
        provider="Penyedia",
        country="Indonesia",
        degree_levels=["S1"],
        deadline=tenggat.isoformat(),
        source_url="https://contoh.test",
    )


class SenderPalsu:
    """Pengirim email palsu yang mencatat panggilan."""

    def __init__(self, siap: bool = True) -> None:
        self.siap = siap
        self.terkirim: list[tuple[str, str]] = []

    def kirim(self, ke, subjek, teks, html=None):  # noqa: ANN001
        if not self.siap:
            raise AssertionError("tidak boleh dipanggil saat SMTP belum siap")
        self.terkirim.append((ke, subjek))


@pytest.fixture(autouse=True)
def bersihkan_log_notifikasi(siapkan_database):
    """Log notifikasi bersih di setiap test agar tidak saling mengganggu."""
    from backend.db.database import connection

    with connection() as conn:
        conn.execute("DELETE FROM notification_log")
    yield


@pytest.fixture()
def profil_email(siapkan_database) -> StudentProfile:
    from backend.db import repositories as repo

    return repo.upsert_student(
        StudentProfile(name="Rani", email="rani@contoh.test", major="Ilmu Hukum")
    )


# ── 1. jendela ambang ────────────────────────────────────────────
def test_jendela_h7_dan_h3(siapkan_database, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    katalog = [
        _beasiswa("tujuh", hari_ini + timedelta(days=7)),
        _beasiswa("tiga", hari_ini + timedelta(days=3)),
        _beasiswa("jauh", hari_ini + timedelta(days=20)),
        _beasiswa("lewat", hari_ini - timedelta(days=1)),
    ]
    monkeypatch.setattr(service.repo, "list_scholarships", lambda: katalog)

    hasil = service.kandidat_beasiswa(sekarang=hari_ini)

    ambang = {item["id"]: item["ambang"] for item in hasil}
    assert ambang == {"tujuh": 7, "tiga": 3}, ambang


def test_sisa_dua_hari_masuk_ambang_tiga(siapkan_database, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("dua", hari_ini + timedelta(days=2))],
    )

    hasil = service.kandidat_beasiswa(sekarang=hari_ini)

    assert hasil[0]["ambang"] == 3


def test_hari_ini_masuk_ambang_terkecil(siapkan_database, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("sekarang", hari_ini)],
    )

    hasil = service.kandidat_beasiswa(sekarang=hari_ini)

    assert hasil[0]["ambang"] == 3
    assert hasil[0]["sisa_hari"] == 0


# ── 2. anti-dobel ────────────────────────────────────────────────
def test_setelah_dicatat_tidak_muncul_lagi(siapkan_database, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("satu", hari_ini + timedelta(days=6))],
    )

    pertama = service.kandidat_beasiswa(sekarang=hari_ini)
    assert len(pertama) == 1

    service.repo.notifikasi_catat(
        jenis="beasiswa",
        ref_id="satu",
        ambang=pertama[0]["ambang"],
        penerima="rani@contoh.test",
        status="terkirim",
    )

    assert service.kandidat_beasiswa(sekarang=hari_ini) == []


# ── 3. pengiriman ────────────────────────────────────────────────
def test_kirim_berhasil_dan_dicatat(profil_email, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [
            _beasiswa("a", hari_ini + timedelta(days=5)),
            _beasiswa("b", hari_ini + timedelta(days=2)),
        ],
    )
    sender = SenderPalsu(siap=True)

    hasil = service.kirim_notifikasi_beasiswa(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )

    assert hasil["action"] == "sent"
    assert hasil["terkirim"] == 2
    assert hasil["penerima"] == "rani@contoh.test"
    assert len(sender.terkirim) == 1, "satu email berisi semua beasiswa"
    assert "Beasiswa Agent" in sender.terkirim[0][1]

    riwayat = service.repo.notifikasi_terakhir(5)
    assert {item["ref_id"] for item in riwayat} == {"a", "b"}
    assert all(item["status"] == "terkirim" for item in riwayat)


def test_kirim_kedua_kali_tidak_mengirim_lagi(profil_email, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("a", hari_ini + timedelta(days=5))],
    )
    sender = SenderPalsu()

    service.kirim_notifikasi_beasiswa(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )
    kedua = service.kirim_notifikasi_beasiswa(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )

    assert kedua["action"] == "no_candidates"
    assert len(sender.terkirim) == 1


def test_tanpa_email_profil_tidak_mengirim(siapkan_database, monkeypatch) -> None:
    from backend.db import repositories as repo

    profil = repo.upsert_student(StudentProfile(name="Tanpa Email", major="Hukum"))
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("a", hari_ini + timedelta(days=5))],
    )

    hasil = service.kirim_notifikasi_beasiswa(
        student_id=profil.id, sekarang=hari_ini, sender=SenderPalsu()
    )

    assert hasil["action"] == "no_email"
    assert "email" in hasil["pesan"].lower()


def test_smtp_belum_dikonfigurasi_mode_simulasi(profil_email, monkeypatch) -> None:
    hari_ini = date(2026, 12, 1)
    monkeypatch.setattr(
        service.repo,
        "list_scholarships",
        lambda: [_beasiswa("a", hari_ini + timedelta(days=5))],
    )

    hasil = service.kirim_notifikasi_beasiswa(
        student_id=profil_email.id, sekarang=hari_ini, sender=SenderPalsu(siap=False)
    )

    assert hasil["action"] == "not_sent"
    assert hasil["simulasi"] == 1
    # mode simulasi TIDAK dicatat, supaya nanti tetap bisa terkirim
    assert service.repo.notifikasi_sudah("beasiswa", "a", hasil["items"][0]["ambang"]) is False


# ── 4. kegiatan ──────────────────────────────────────────────────
def test_pengingat_kegiatan(profil_email) -> None:
    from backend.db import repositories as repo

    hari_ini = date(2026, 12, 1)
    repo.save_activity(
        __import__("shared.schemas", fromlist=["Activity"]).Activity(
            nama="Tugas Akhir",
            tenggat=(hari_ini + timedelta(days=2)).isoformat(),
            student_id=profil_email.id,
        )
    )
    sender = SenderPalsu()

    hasil = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )

    assert hasil["action"] == "sent"
    assert hasil["terkirim"] == 1
    assert "kegiatan" in sender.terkirim[0][1].lower()


# ── 5. status & endpoint ────────────────────────────────────────
def test_status_notifikasi(profil_email) -> None:
    status = service.status_notifikasi()

    assert "smtp_ready" in status
    assert status["ambang_hari"] == [7, 3]
    assert status["penerima"] == "rani@contoh.test"


def test_endpoint_status_dan_kandidat(client) -> None:
    status = client.get("/api/notifications/status").json()
    assert "smtp_ready" in status

    kandidat = client.get("/api/notifications/candidates?jenis=beasiswa&ambang=7,3").json()
    assert kandidat["jenis"] == "beasiswa"
    assert kandidat["ambang"] == [7, 3]
    assert isinstance(kandidat["items"], list)


def test_endpoint_kirim_tanpa_smtp_tidak_error(client) -> None:
    hasil = client.post("/api/notifications/scholarship").json()

    assert hasil["action"] in {"no_candidates", "no_email", "not_sent", "sent"}
    assert "action" in hasil


# ── 6. pengingat HARIAN sampai hari-H ───────────────────────────
def _kegiatan(hari_ini: date, sisa: int, student_id: str | None = None) -> str:
    from backend.db import repositories as repo
    from shared.schemas import Activity

    return repo.save_activity(
        Activity(
            nama=f"Tugas H-{sisa}",
            tenggat=(hari_ini + timedelta(days=sisa)).isoformat(),
            student_id=student_id,
        )
    )


def test_harian_mengirim_tiap_hari_sampai_hari_h(profil_email) -> None:
    hari_ini = date(2026, 12, 1)
    activity_id = _kegiatan(hari_ini, 3, profil_email.id)
    sender = SenderPalsu()

    # Hari 1: sisa 3
    pertama = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )
    assert pertama["action"] == "sent"
    assert pertama["items"][0]["ambang"] == 3
    assert pertama["items"][0]["harian"] is True

    # Hari yang sama: tidak dobel
    lagi = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini, sender=sender
    )
    assert lagi["action"] == "no_candidates"

    # Hari 2: sisa 2 -> terkirim lagi
    kedua = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini + timedelta(days=1), sender=sender
    )
    assert kedua["action"] == "sent"
    assert kedua["items"][0]["ambang"] == 2

    # Hari 3: sisa 1
    ketiga = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini + timedelta(days=2), sender=sender
    )
    assert ketiga["items"][0]["ambang"] == 1

    # Hari-H: sisa 0 tetap diingatkan
    hari_h = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini + timedelta(days=3), sender=sender
    )
    assert hari_h["action"] == "sent"
    assert hari_h["items"][0]["ambang"] == 0

    assert len(sender.terkirim) == 4, "empat email harian (H-3..H)"


def test_di_luar_jendela_harian_tidak_dikirim(profil_email) -> None:
    hari_ini = date(2026, 12, 1)
    _kegiatan(hari_ini, 12, profil_email.id)

    hasil = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini, sender=SenderPalsu()
    )

    assert hasil["action"] == "no_candidates"


def test_mode_bukan_harian_memakai_ambang_7_dan_3(profil_email) -> None:
    hari_ini = date(2026, 12, 1)
    _kegiatan(hari_ini, 5, profil_email.id)

    hasil = service.kirim_pengingat_kegiatan(
        student_id=profil_email.id, sekarang=hari_ini, sender=SenderPalsu(), harian=False
    )

    assert hasil["action"] == "sent"
    assert hasil["items"][0]["ambang"] == 7


# ── 7. penjadwal otomatis ───────────────────────────────────────
def test_penjadwal_jalankan_sekali(profil_email, monkeypatch) -> None:
    from backend.notifications import scheduler

    dipanggil: list[str] = []

    monkeypatch.setattr(
        scheduler, "kirim_notifikasi_beasiswa", lambda *a, **k: (
            dipanggil.append("beasiswa") or {"action": "no_candidates", "jumlah": 0}
        )
    )
    monkeypatch.setattr(
        scheduler, "kirim_pengingat_kegiatan", lambda *a, **k: (
            dipanggil.append("kegiatan") or {"action": "no_candidates", "jumlah": 0}
        )
    )

    ringkasan = scheduler.jalankan_sekali()

    assert dipanggil == ["beasiswa", "kegiatan"]
    assert ringkasan["beasiswa"]["action"] == "no_candidates"
    assert ringkasan["kegiatan"]["harian"] is True


def test_penjadwal_aman_saat_layanan_error(profil_email, monkeypatch) -> None:
    from backend.notifications import scheduler

    def meledak(*args, **kwargs):
        raise RuntimeError("smtp mati")

    monkeypatch.setattr(scheduler, "kirim_notifikasi_beasiswa", meledak)
    monkeypatch.setattr(scheduler, "kirim_pengingat_kegiatan", meledak)

    ringkasan = scheduler.jalankan_sekali()

    assert ringkasan["beasiswa"]["action"] == "error"
    assert ringkasan["kegiatan"]["action"] == "error"
