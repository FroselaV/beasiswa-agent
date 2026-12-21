from __future__ import annotations

import math
from typing import Any

SINONIM_KATEGORI: dict[str, str] = {
    "pokok": "pokok",
    "makan": "pokok",
    "konsumsi": "pokok",
    "kos": "pokok",
    "sewa": "pokok",
    "transport": "pokok",
    "gojek": "pokok",
    "grab": "pokok",
    "bensin": "pokok",
    "kuota": "pokok",
    "internet": "pokok",
    "listrik": "pokok",
    "akademik": "akademik",
    "kuliah": "akademik",
    "buku": "akademik",
    "kursus": "akademik",
    "sertifikasi": "akademik",
    "toefl": "akademik",
    "ielts": "akademik",
    "beasiswa": "akademik",
    "legalisir": "akademik",
    "tabungan": "tabungan",
    "nabung": "tabungan",
    "darurat": "tabungan",
    "investasi": "tabungan",
    "pribadi": "pribadi",
    "hiburan": "pribadi",
    "jajan": "pribadi",
    "kopi": "pribadi",
    "nongkrong": "pribadi",
    "belanja": "pribadi",
}

LABEL_KATEGORI: dict[str, str] = {
    "pokok": "Kebutuhan Pokok (Makan, Kos, Transport)",
    "akademik": "Akademik & Persiapan Beasiswa",
    "tabungan": "Tabungan & Dana Darurat",
    "pribadi": "Kebutuhan Pribadi & Fleksibel",
}

ESTIMASI_NEGARA: dict[str, dict[str, Any]] = {
    "indonesia": {
        "negara": "Indonesia",
        "mata_uang_lokal": "IDR",
        "biaya_hidup_bulanan": "Rp 1.800.000 – Rp 3.500.000",
        "dana_persiapan_awal": 2_500_000,
        "rincian": "Tes TOEFL ITP (~Rp600rb), cetak & legalisir berkas, transport seleksi.",
    },
    "inggris": {
        "negara": "Inggris (UK)",
        "mata_uang_lokal": "GBP",
        "biaya_hidup_bulanan": "£ 1.050 – £ 1.400",
        "dana_persiapan_awal": 12_000_000,
        "rincian": "IELTS UKVI (~Rp3,5jt), tes TB, penerjemah tersumpah, biaya pra-keberangkatan.",
    },
    "amerika serikat": {
        "negara": "Amerika Serikat",
        "mata_uang_lokal": "USD",
        "biaya_hidup_bulanan": "$ 1.200 – $ 1.800",
        "dana_persiapan_awal": 14_000_000,
        "rincian": "TOEFL iBT (~Rp3,3jt), GRE/GMAT opsional, SEVIS/administrasi, terjemahan transkrip.",
    },
    "australia": {
        "negara": "Australia",
        "mata_uang_lokal": "AUD",
        "biaya_hidup_bulanan": "A$ 1.600 – A$ 2.200",
        "dana_persiapan_awal": 11_500_000,
        "rincian": "IELTS Academic (~Rp3,2jt), medical check-up, dokumen tersumpah.",
    },
    "jepang": {
        "negara": "Jepang",
        "mata_uang_lokal": "JPY",
        "biaya_hidup_bulanan": "¥ 100.000 – ¥ 140.000",
        "dana_persiapan_awal": 9_500_000,
        "rincian": "JLPT/TOEFL, pengiriman dokumen pos internasional, dana cadangan bulan pertama.",
    },
    "korea selatan": {
        "negara": "Korea Selatan",
        "mata_uang_lokal": "KRW",
        "biaya_hidup_bulanan": "₩ 900.000 – ₩ 1.300.000",
        "dana_persiapan_awal": 10_000_000,
        "rincian": "TOPIK/IELTS, apostille ijazah & transkrip, pemeriksaan kesehatan.",
    },
    "belanda": {
        "negara": "Belanda",
        "mata_uang_lokal": "EUR",
        "biaya_hidup_bulanan": "€ 950 – € 1.250",
        "dana_persiapan_awal": 11_000_000,
        "rincian": "IELTS Academic (~Rp3,2jt), Nuffic/administrasi kampus, dokumen tersumpah.",
    },
    "india": {
        "negara": "India",
        "mata_uang_lokal": "INR",
        "biaya_hidup_bulanan": "₹ 18.000 – ₹ 30.000",
        "dana_persiapan_awal": 6_500_000,
        "rincian": "Tes kemampuan bahasa Inggris, visa pelajar, legalisir dokumen & tiket awal.",
    },
}


def normalisasi_kategori(raw: str) -> str:
    teks = (raw or "").strip().lower()
    for kata, target in SINONIM_KATEGORI.items():
        if kata in teks:
            return target
    return "pribadi"


def hitung_alokasi_anggaran(budget: dict[str, Any]) -> dict[str, float]:
    total = float(budget.get("anggaran_bulanan") or 0.0)
    return {
        "pokok": round(total * float(budget.get("persen_pokok", 50)) / 100.0, 2),
        "akademik": round(total * float(budget.get("persen_akademik", 20)) / 100.0, 2),
        "tabungan": round(total * float(budget.get("persen_tabungan", 20)) / 100.0, 2),
        "pribadi": round(total * float(budget.get("persen_pribadi", 10)) / 100.0, 2),
    }


def evaluasi_arus_kas(
    budget: dict[str, Any],
    expenses: list[dict[str, Any]],
) -> dict[str, Any]:
    total_anggaran = float(budget.get("anggaran_bulanan") or 0.0)
    alokasi = hitung_alokasi_anggaran(budget)

    terpakai = {"pokok": 0.0, "akademik": 0.0, "tabungan": 0.0, "pribadi": 0.0}
    for item in expenses:
        kat = normalisasi_kategori(str(item.get("kategori", "pribadi")))
        terpakai[kat] += float(item.get("jumlah") or 0.0)

    total_terpakai = round(sum(terpakai.values()), 2)
    sisa_anggaran = round(total_anggaran - total_terpakai, 2)
    rasio_pakai = round((total_terpakai / total_anggaran) * 100.0, 1) if total_anggaran > 0 else 0.0

    if total_anggaran <= 0:
        status = "belum_diatur"
    elif sisa_anggaran < 0:
        status = "defisit"
    elif rasio_pakai >= 80.0:
        status = "waspada"
    else:
        status = "aman"

    rincian_kategori: list[dict[str, Any]] = []
    rekomendasi: list[str] = []

    for kat in ("pokok", "akademik", "tabungan", "pribadi"):
        batas = alokasi[kat]
        pakai = round(terpakai[kat], 2)
        sisa_kat = round(batas - pakai, 2)
        persen_kat = round((pakai / batas) * 100.0, 1) if batas > 0 else 0.0

        rincian_kategori.append(
            {
                "kategori": kat,
                "label": LABEL_KATEGORI[kat],
                "alokasi": batas,
                "terpakai": pakai,
                "sisa": sisa_kat,
                "persen_terpakai": persen_kat,
            }
        )

        if batas > 0 and pakai > batas:
            selisih = round(pakai - batas, 2)
            rekomendasi.append(
                f"Pos {LABEL_KATEGORI[kat]} melewati batas alokasi sebesar {selisih:,.0f}."
            )

    if status == "belum_diatur":
        rekomendasi.append("Atur anggaran bulanan terlebih dahulu agar rasio pengeluaran bisa dipantau.")
    elif status == "defisit":
        rekomendasi.insert(
            0,
            f"Pengeluaran melebihi anggaran sebesar {abs(sisa_anggaran):,.0f}. Pangkas pos pribadi/jajan bulan ini.",
        )
    elif status == "aman" and not rekomendasi:
        rekomendasi.append(
            "Arus kas terkendali. Alokasikan minimal 20% untuk dana tes bahasa & persiapan beasiswa."
        )

    return {
        "mata_uang": budget.get("mata_uang", "IDR"),
        "anggaran_bulanan": total_anggaran,
        "total_terpakai": total_terpakai,
        "sisa_anggaran": sisa_anggaran,
        "rasio_terpakai_persen": rasio_pakai,
        "status": status,
        "rincian_kategori": rincian_kategori,
        "rekomendasi": rekomendasi,
    }


def simulasi_target_dana(
    nama_target: str,
    target_biaya: float,
    dana_terkumpul: float = 0.0,
    nabung_per_bulan: float = 0.0,
    deadline_bulan: int | None = None,
) -> dict[str, Any]:
    target = max(0.0, float(target_biaya))
    terkumpul = max(0.0, float(dana_terkumpul))
    kekurangan = max(0.0, round(target - terkumpul, 2))

    if kekurangan == 0:
        return {
            "nama_target": nama_target,
            "target_biaya": target,
            "dana_terkumpul": terkumpul,
            "kekurangan": 0.0,
            "estimasi_bulan": 0,
            "saran_nabung_bulanan": 0.0,
            "status": "tercapai",
            "catatan": f"Dana untuk '{nama_target}' sudah mencukupi.",
        }

    if deadline_bulan and deadline_bulan > 0:
        wajib_per_bulan = round(kekurangan / deadline_bulan, 2)
        cukup = nabung_per_bulan >= wajib_per_bulan if nabung_per_bulan > 0 else False
        return {
            "nama_target": nama_target,
            "target_biaya": target,
            "dana_terkumpul": terkumpul,
            "kekurangan": kekurangan,
            "deadline_bulan": deadline_bulan,
            "saran_nabung_bulanan": wajib_per_bulan,
            "kemampuan_saat_ini": nabung_per_bulan,
            "status": "on_track" if cukup else "perlu_penyesuaian",
            "catatan": (
                f"Untuk mencapai '{nama_target}' dalam {deadline_bulan} bulan, "
                f"sisihkan minimal {wajib_per_bulan:,.0f}/bulan."
            ),
        }

    if nabung_per_bulan > 0:
        bulan = math.ceil(kekurangan / nabung_per_bulan)
        return {
            "nama_target": nama_target,
            "target_biaya": target,
            "dana_terkumpul": terkumpul,
            "kekurangan": kekurangan,
            "estimasi_bulan": bulan,
            "saran_nabung_bulanan": nabung_per_bulan,
            "status": "terjadwal",
            "catatan": (
                f"Dengan menabung {nabung_per_bulan:,.0f}/bulan, target '{nama_target}' "
                f"terkumpul dalam {bulan} bulan."
            ),
        }

    saran_6_bulan = round(kekurangan / 6.0, 2)
    return {
        "nama_target": nama_target,
        "target_biaya": target,
        "dana_terkumpul": terkumpul,
        "kekurangan": kekurangan,
        "estimasi_bulan": 6,
        "saran_nabung_bulanan": saran_6_bulan,
        "status": "estimasi_6_bulan",
        "catatan": (
            f"Kekurangan dana {kekurangan:,.0f}. Disarankan menabung {saran_6_bulan:,.0f}/bulan selama 6 bulan."
        ),
    }


def cek_estimasi_negara(negara: str) -> dict[str, Any]:
    kunci = (negara or "indonesia").strip().lower()
    for k, info in ESTIMASI_NEGARA.items():
        if k in kunci or kunci in k:
            return info
    return {
        "negara": negara.title(),
        "mata_uang_lokal": "USD",
        "biaya_hidup_bulanan": "$ 1.000 – $ 1.600 (estimasi umum)",
        "dana_persiapan_awal": 11_000_000,
        "rincian": "Tes IELTS/TOEFL (~Rp3,2jt), penerjemahan dokumen resmi, administrasi & cadangan awal.",
    }