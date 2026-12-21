"""Test Agent 5 — Produktivitas & Manajemen Waktu."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from agents.productivity_agent import planning
from agents.productivity_agent import tools as prod
from shared.schemas import Activity

SEKARANG = datetime(2026, 12, 1, 9, 0)


def _iso(hari: int, jam: int = 0, menit: int = 0) -> str:
    return (SEKARANG + timedelta(days=hari)).replace(
        hour=jam, minute=menit, second=0
    ).isoformat()


def _akt(**overrides) -> Activity:
    data = {"nama": "Kegiatan Uji", "jenis": "akademik", "kepentingan": 3}
    data.update(overrides)
    # id harus unik: saran penjadwalan ulang memetakan kegiatan lewat id
    data.setdefault("id", f"act-{data['nama'].lower().replace(' ', '-')}")
    return Activity(**data)


def _jalankan(coro):
    return asyncio.run(coro)


# ── 1. skor prioritas & kuadran ──────────────────────────────────
def test_urgensi_meningkat_saat_tenggat_dekat() -> None:
    assert planning.urgensi(_akt(tenggat=_iso(-1)), SEKARANG) == 5  # terlambat
    assert planning.urgensi(_akt(tenggat=_iso(1)), SEKARANG) == 5
    assert planning.urgensi(_akt(tenggat=_iso(3)), SEKARANG) == 4
    assert planning.urgensi(_akt(tenggat=_iso(7)), SEKARANG) == 3
    assert planning.urgensi(_akt(tenggat=_iso(14)), SEKARANG) == 2
    assert planning.urgensi(_akt(tenggat=_iso(30)), SEKARANG) == 1
    assert planning.urgensi(_akt(), SEKARANG) == 1  # tanpa tenggat


def test_skor_menggabungkan_kepentingan_dan_urgensi() -> None:
    penting_mendesak = _akt(kepentingan=5, tenggat=_iso(1))
    remeh_longgar = _akt(kepentingan=1, tenggat=_iso(30))

    skor_tinggi = planning.skor_prioritas(penting_mendesak, SEKARANG)
    skor_rendah = planning.skor_prioritas(remeh_longgar, SEKARANG)

    assert skor_tinggi > skor_rendah
    assert 0 <= skor_rendah <= skor_tinggi <= 100


def test_kuadran_eisenhower() -> None:
    assert planning.kuadran(_akt(kepentingan=5, tenggat=_iso(1)), SEKARANG) == (
        "kerjakan sekarang"
    )
    assert planning.kuadran(_akt(kepentingan=5, tenggat=_iso(20)), SEKARANG) == "jadwalkan"
    assert planning.kuadran(_akt(kepentingan=2, tenggat=_iso(1)), SEKARANG) == (
        "selesaikan cepat"
    )
    assert planning.kuadran(_akt(kepentingan=2, tenggat=_iso(30)), SEKARANG) == "tunda"


def test_urutan_prioritas_terlambat_di_atas() -> None:
    daftar = [
        _akt(nama="Santai", kepentingan=1, tenggat=_iso(30)),
        _akt(nama="Terlambat", kepentingan=5, tenggat=_iso(-2)),
        _akt(nama="Mendesak", kepentingan=4, tenggat=_iso(1)),
    ]

    urut = [akt.nama for akt in planning.urutkan_prioritas(daftar, SEKARANG)]

    assert urut[0] in {"Terlambat", "Mendesak"}
    assert urut[-1] == "Santai"


# ── 2. deteksi bentrok & saran ───────────────────────────────────
def test_deteksi_bentrok_menemukan_tumpang_tindih() -> None:
    daftar = [
        _akt(nama="Kuliah", mulai=_iso(0, 8), selesai=_iso(0, 10), kepentingan=5),
        _akt(nama="Rapat", mulai=_iso(0, 9), selesai=_iso(0, 11), kepentingan=3),
        _akt(nama="Olahraga", mulai=_iso(0, 16), selesai=_iso(0, 17)),
    ]

    bentrok = planning.deteksi_bentrok(daftar)

    assert len(bentrok) == 1
    assert bentrok[0]["menit_tumpang_tindih"] == 60
    assert {bentrok[0]["pertama"], bentrok[0]["kedua"]} == {"Kuliah", "Rapat"}


def test_tidak_bentrok_bila_waktu_terpisah() -> None:
    daftar = [
        _akt(nama="A", mulai=_iso(0, 8), selesai=_iso(0, 9)),
        _akt(nama="B", mulai=_iso(0, 9), selesai=_iso(0, 10)),
    ]

    assert planning.deteksi_bentrok(daftar) == []


def test_saran_menggeser_yang_prioritasnya_lebih_rendah() -> None:
    daftar = [
        _akt(nama="Kuliah", mulai=_iso(0, 8), selesai=_iso(0, 10), kepentingan=5,
             tenggat=_iso(1)),
        _akt(nama="Rapat", mulai=_iso(0, 9), selesai=_iso(0, 11), kepentingan=2,
             tenggat=_iso(10)),
    ]
    bentrok = planning.deteksi_bentrok(daftar)

    saran = planning.saran_jadwal_ulang(bentrok, daftar, SEKARANG)

    assert saran
    assert saran[0]["geser"] == "Rapat"
    assert saran[0]["tetap"] == "Kuliah"
    assert "10:00" in saran[0]["waktu_baru"]


# ── 3. pengingat & jadwal ────────────────────────────────────────
def test_pengingat_hanya_dalam_jendela() -> None:
    daftar = [
        _akt(nama="Dekat", tenggat=_iso(2)),
        _akt(nama="Jauh", tenggat=_iso(30)),
        _akt(nama="Lewat", tenggat=_iso(-1)),
    ]

    hasil = planning.pengingat(daftar, SEKARANG, hari=7)

    nama = [item["nama"] for item in hasil]
    assert "Jauh" not in nama
    assert "Dekat" in nama
    assert "Lewat" in nama
    assert "TERLAMBAT" in next(i["pesan"] for i in hasil if i["nama"] == "Lewat")


def test_jadwal_dikelompokkan_per_hari() -> None:
    daftar = [
        _akt(nama="Senin pagi", mulai=_iso(0, 8), selesai=_iso(0, 9)),
        _akt(nama="Senin sore", mulai=_iso(0, 15), selesai=_iso(0, 16)),
        _akt(nama="Besok", mulai=_iso(1, 10), selesai=_iso(1, 11)),
    ]

    jadwal = planning.jadwal_per_hari(daftar, SEKARANG, hari=7)

    assert len(jadwal) == 2
    assert [k["nama"] for k in jadwal[0]["kegiatan"]] == ["Senin pagi", "Senin sore"]


def test_kegiatan_selesai_tidak_masuk_prioritas() -> None:
    daftar = [
        _akt(nama="Sudah", selesai_dikerjakan=True),
        _akt(nama="Belum"),
    ]

    urut = planning.urutkan_prioritas(daftar, SEKARANG)

    assert [akt.nama for akt in urut] == ["Belum"]


# ── 4. tool (dengan database) ───────────────────────────────────
def test_tambah_dan_daftar_kegiatan(siapkan_database) -> None:
    hasil = _jalankan(
        prod.tambah_aktivitas(
            nama="Tugas Statistika",
            jenis="tugas",
            mulai=_iso(1, 8),
            selesai=_iso(1, 10),
            tenggat=_iso(2),
            kepentingan=5,
        )
    )

    assert hasil["action"] == "activity_added"
    assert hasil["activity"]["jenis"] == "akademik"  # alias "tugas"
    assert hasil["activity"]["skor_prioritas"] > 0

    daftar = prod.daftar_aktivitas(limit=10)
    assert daftar["count"] >= 1
    assert any(item["nama"] == "Tugas Statistika" for item in daftar["items"])


def test_tambah_kegiatan_nama_terlalu_pendek(siapkan_database) -> None:
    hasil = _jalankan(prod.tambah_aktivitas(nama="ab"))

    assert hasil["action"] == "invalid"


def test_prioritas_bentrok_dan_pengingat_via_tool(siapkan_database) -> None:
    _jalankan(
        prod.tambah_aktivitas(
            nama="Kuliah", mulai=_iso(1, 8), selesai=_iso(1, 10), kepentingan=5,
            tenggat=_iso(1),
        )
    )
    _jalankan(
        prod.tambah_aktivitas(
            nama="Rapat", mulai=_iso(1, 9), selesai=_iso(1, 11), kepentingan=2,
            tenggat=_iso(5),
        )
    )

    prioritas = prod.prioritas_aktivitas(limit=5)
    assert prioritas["action"] == "priority"
    assert prioritas["items"]
    assert prioritas["items"][0]["peringkat"] == 1

    bentrok = prod.deteksi_bentrok_jadwal()
    assert bentrok["count"] >= 1
    assert bentrok["saran"]

    pengingat = prod.pengingat_tenggat(hari=7)
    assert pengingat["count"] >= 1


def test_selesaikan_dan_hapus_kegiatan(siapkan_database) -> None:
    buat = _jalankan(prod.tambah_aktivitas(nama="Kegiatan Selesai", kepentingan=4))
    activity_id = buat["activity"]["id"]

    selesai = prod.selesaikan_aktivitas(activity_id)
    assert selesai["action"] == "finished"
    assert prod.selesaikan_aktivitas(activity_id)["action"] == "not_found"

    buat2 = _jalankan(prod.tambah_aktivitas(nama="Kegiatan Hapus"))
    assert prod.hapus_aktivitas(buat2["activity"]["id"])["action"] == "deleted"
    assert prod.hapus_aktivitas("act-tidak-ada")["action"] == "not_found"


# ── 5. render & deteksi niat ────────────────────────────────────
def test_render_prioritas_dan_bentrok(siapkan_database) -> None:
    _jalankan(prod.tambah_aktivitas(nama="Tugas A", tenggat=_iso(1), kepentingan=5))
    teks = prod.render(prod.prioritas_aktivitas(limit=3))

    assert "Prioritas kegiatan" in teks
    assert "skor" in teks.lower()

    kosong = prod.render({"action": "conflicts", "count": 0, "conflicts": [], "saran": []})
    assert "Tidak ada bentrokan" in kosong


@pytest.mark.parametrize(
    ("kalimat", "tool"),
    [
        ("cek bentrok jadwal saya", "deteksi_bentrok_jadwal"),
        ("ada pengingat tenggat?", "pengingat_tenggat"),
        ("mana yang harus dikerjakan dulu, prioritas apa", "prioritas_aktivitas"),
        ("tampilkan jadwal minggu ini", "jadwal_mingguan"),
    ],
)
def test_detect_intent(kalimat: str, tool: str) -> None:
    call = prod.detect_intent(kalimat)

    assert call is not None
    assert call.name == tool


def test_agent_terdaftar(siapkan_database) -> None:
    from agents.registry import available_agents

    assert "productivity_agent" in available_agents()


# ── 6. endpoint ─────────────────────────────────────────────────
def test_endpoint_kegiatan(client, siapkan_database) -> None:
    buat = client.post(
        "/api/activities",
        json={
            "nama": "Ujian Tengah Semester",
            "jenis": "akademik",
            "mulai": _iso(2, 8),
            "selesai": _iso(2, 10),
            "tenggat": _iso(2),
            "kepentingan": 5,
        },
    ).json()
    assert buat["action"] == "activity_added"

    daftar = client.get("/api/activities?limit=10").json()
    assert daftar["count"] >= 1

    prioritas = client.get("/api/activities/priority?limit=5").json()
    assert prioritas["items"]

    assert client.get("/api/activities/schedule?hari=7").json()["action"] == "schedule"
    assert client.get("/api/activities/reminders?hari=7").json()["action"] == "reminders"
    assert client.get("/api/activities/conflicts").json()["action"] == "conflicts"

    activity_id = buat["activity"]["id"]
    assert client.post(f"/api/activities/{activity_id}/done").json()["action"] == "finished"
    assert client.delete(f"/api/activities/{activity_id}").json()["action"] == "deleted"


def test_alias_jenis_kegiatan_diterjemahkan(siapkan_database) -> None:
    rapat = _jalankan(prod.tambah_aktivitas(nama="Rapat Divisi", jenis="rapat"))
    kuliah = _jalankan(prod.tambah_aktivitas(nama="Kuliah Pagi", jenis="kuliah"))
    pribadi = _jalankan(prod.tambah_aktivitas(nama="Olahraga Sore", jenis="olahraga"))

    assert rapat["activity"]["jenis"] == "organisasi"
    assert kuliah["activity"]["jenis"] == "akademik"
    assert pribadi["activity"]["jenis"] == "pribadi"  # olahraga -> pribadi
