"""EDA dataset rekomendasi beasiswa -> 7 grafik PNG + ringkasan temuan.

Sumber : datasets/*.csv (hasil scripts/export_dataset.py)
Output : laporan/grafik/*.png dan laporan/grafik/RINGKASAN.md

Cara pakai:
    python scripts/eda_rekomendasi.py
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # tanpa jendela, aman di server/CI

import matplotlib.pyplot as plt
import pandas as pd

AKAR = Path(__file__).resolve().parents[1]
DATA = AKAR / "datasets"
OUT = AKAR / "laporan" / "grafik"

BOBOT = {
    "gpa": 0.30,
    "field": 0.25,
    "degree": 0.15,
    "country": 0.15,
    "achievement": 0.10,
    "deadline": 0.05,
}
LABEL = {
    "gpa": "IPK",
    "field": "Bidang studi",
    "degree": "Jenjang",
    "country": "Negara tujuan",
    "achievement": "Prestasi & skill",
    "deadline": "Deadline",
}
KOMPONEN = list(BOBOT)

plt.rcParams.update(
    {
        "figure.dpi": 140,
        "savefig.bbox": "tight",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
    }
)

BIRU = "#2f6bff"
ORANYE = "#e2a13a"
HIJAU = "#35b573"
MERAH = "#d96a6a"
ABU = "#8b95a9"


def simpan(fig, nama: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / nama
    fig.savefig(path)
    plt.close(fig)
    print(f"  {nama}")
    return path


def muat() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    items = pd.read_csv(DATA / "recommendation_items.csv")
    katalog = pd.read_csv(DATA / "scholarships.csv")
    sinkron = pd.read_csv(DATA / "sync_runs.csv")

    items["score"] = pd.to_numeric(items["score"], errors="coerce")
    for kunci in KOMPONEN:
        items[f"comp_{kunci}"] = pd.to_numeric(items[f"comp_{kunci}"], errors="coerce")
    items["profile_gpa"] = pd.to_numeric(items["profile_gpa"], errors="coerce")
    items["min_gpa"] = pd.to_numeric(items["min_gpa"], errors="coerce")

    # Kelompok negara tujuan utama (kolom berisi "Inggris | Belanda")
    items["negara_utama"] = (
        items["profile_countries"].fillna("(tanpa profil)").astype(str).str.split("|").str[0].str.strip()
    )
    # Apakah IPK memenuhi syarat minimal beasiswa
    items["ipk_memenuhi"] = items["profile_gpa"] >= items["min_gpa"]
    return items, katalog, sinkron


# ── 1. distribusi skor akhir ────────────────────────────────────────
def grafik_distribusi(items: pd.DataFrame) -> dict:
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.hist(items["score"].dropna(), bins=28, color=BIRU, alpha=0.85, edgecolor="white")
    median = items["score"].median()
    ax.axvline(median, color=MERAH, linestyle="--", linewidth=1.8)
    ax.text(median + 1, ax.get_ylim()[1] * 0.9, f"median {median:.1f}", color=MERAH, fontsize=9)
    ax.axvline(75, color=ORANYE, linestyle=":", linewidth=1.8)
    ax.text(75 + 1, ax.get_ylim()[1] * 0.72, "ambang layak 75", color=ORANYE, fontsize=9)
    ax.set_title("Sebaran skor kecocokan beasiswa")
    ax.set_xlabel("Skor (0-100)")
    ax.set_ylabel("Jumlah baris (beasiswa x run)")
    simpan(fig, "01_distribusi_skor.png")
    return {
        "median_skor": median,
        "persen_layak": (items["score"] >= 75).mean() * 100,
        "skor_min": items["score"].min(),
        "skor_maks": items["score"].max(),
    }


# ── 2. kontribusi rata-rata per komponen ───────────────────────────
def grafik_kontribusi(items: pd.DataFrame) -> dict:
    kontribusi = {
        kunci: (items[f"comp_{kunci}"].mean() * BOBOT[kunci]) for kunci in KOMPONEN
    }
    seri = pd.Series(kontribusi).sort_values()

    fig, ax = plt.subplots(figsize=(8, 4.6))
    batang = ax.barh(
        [LABEL[k] for k in seri.index], seri.values, color=BIRU, alpha=0.85
    )
    for batang_i, nilai in zip(batang, seri.values):
        ax.text(nilai + 0.4, batang_i.get_y() + batang_i.get_height() / 2, f"{nilai:.1f}", va="center", fontsize=9)
    ax.set_title("Kontribusi rata-rata tiap komponen terhadap skor akhir")
    ax.set_xlabel("Poin kontribusi (komponen x bobot)")
    simpan(fig, "02_kontribusi_komponen.png")
    return {"komponen_terbesar": LABEL[seri.index[-1]], "kontribusi": seri.to_dict()}


# ── 3. korelasi komponen vs skor ───────────────────────────────────
def grafik_korelasi(items: pd.DataFrame) -> dict:
    kolom = [f"comp_{k}" for k in KOMPONEN] + ["score"]
    kor = items[kolom].corr()

    fig, ax = plt.subplots(figsize=(7.4, 6))
    citra = ax.imshow(kor.values, cmap="RdBu_r", vmin=-1, vmax=1)
    label = [LABEL[k] if k != "score" else "Skor akhir" for k in KOMPONEN] + ["Skor akhir"]
    ax.set_xticks(range(len(label)), label, rotation=35, ha="right")
    ax.set_yticks(range(len(label)), label)
    for i in range(len(label)):
        for j in range(len(label)):
            ax.text(
                j, i, f"{kor.values[i, j]:.2f}", ha="center", va="center",
                color="white" if abs(kor.values[i, j]) > 0.55 else "#22304d", fontsize=8.5,
            )
    fig.colorbar(citra, ax=ax, shrink=0.82, label="Koefisien korelasi")
    ax.set_title("Korelasi antar komponen dan skor akhir")
    ax.grid(False)
    simpan(fig, "03_korelasi_komponen.png")

    korelasi_skor = kor["score"].drop("score").sort_values(ascending=False)
    return {
        "korelasi_terkuat": LABEL[korelasi_skor.index[0].replace("comp_", "")],
        "nilai_korelasi_terkuat": korelasi_skor.iloc[0],
        "korelasi": korelasi_skor.to_dict(),
    }


# ── 4. skor per negara tujuan utama ────────────────────────────────
def grafik_negara(items: pd.DataFrame) -> dict:
    data = items[items["profile_countries"].notna()]
    urut = data.groupby("negara_utama")["score"].median().sort_values(ascending=False).index
    kelompok = [data.loc[data["negara_utama"] == nama, "score"].dropna() for nama in urut]

    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.boxplot(kelompok, tick_labels=list(urut), patch_artist=True,
               boxprops=dict(facecolor="#eaf1ff", edgecolor=BIRU),
               medianprops=dict(color=MERAH, linewidth=2),
               whiskerprops=dict(color=ABU), capprops=dict(color=ABU),
               flierprops=dict(marker="o", markersize=3, markerfacecolor=ABU, markeredgecolor="none"))
    ax.set_title("Sebaran skor menurut negara tujuan mahasiswa")
    ax.set_xlabel("Negara tujuan utama di profil")
    ax.set_ylabel("Skor (0-100)")
    plt.setp(ax.get_xticklabels(), rotation=15)
    simpan(fig, "04_skor_per_negara.png")

    median = data.groupby("negara_utama")["score"].median().sort_values(ascending=False)
    return {
        "negara_median_tertinggi": median.index[0],
        "median_tertinggi": median.iloc[0],
        "negara_median_terendah": median.index[-1],
        "median_terendah": median.iloc[-1],
    }


# ── 5. syarat IPK vs skor ──────────────────────────────────────────
def grafik_syarat_ipk(items: pd.DataFrame) -> dict:
    data = items.dropna(subset=["min_gpa", "profile_gpa", "score"])

    fig, ax = plt.subplots(figsize=(8, 4.8))
    for memenuhi, warna, label in (
        (True, HIJAU, "IPK memenuhi syarat"),
        (False, MERAH, "IPK di bawah syarat"),
    ):
        bagian = data[data["ipk_memenuhi"] == memenuhi]
        ax.scatter(
            bagian["min_gpa"], bagian["score"], s=14, alpha=0.45, color=warna, label=label
        )
    ax.set_title("Pengaruh syarat IPK terhadap skor")
    ax.set_xlabel("Syarat IPK minimal beasiswa")
    ax.set_ylabel("Skor (0-100)")
    ax.legend(loc="lower left", fontsize=9)
    simpan(fig, "05_syarat_ipk_vs_skor.png")

    median_memenuhi = data.loc[data["ipk_memenuhi"], "score"].median()
    median_tidak = data.loc[~data["ipk_memenuhi"], "score"].median()
    return {
        "median_memenuhi": median_memenuhi,
        "median_tidak_memenuhi": median_tidak,
        "selisih": median_memenuhi - median_tidak,
        "persen_tidak_memenuhi": (~data["ipk_memenuhi"]).mean() * 100,
    }


# ── 6. sebaran katalog ─────────────────────────────────────────────
def grafik_katalog(katalog: pd.DataFrame) -> dict:
    per_negara = katalog["country"].value_counts()
    per_jenjang = pd.Series(
        [j.strip().strip('"[]') for teks in katalog["degree_levels_text"].fillna("[]")
         for j in str(teks).replace("[", "").replace("]", "").replace('"', "").split(",")
         if j.strip()]
    ).value_counts()

    fig, (kiri, kanan) = plt.subplots(1, 2, figsize=(11, 4.4))
    kiri.barh(per_negara.index[::-1], per_negara.values[::-1], color=BIRU, alpha=0.85)
    for i, nilai in enumerate(per_negara.values[::-1]):
        kiri.text(nilai + 0.1, i, str(nilai), va="center", fontsize=8.5)
    kiri.set_title("Jumlah beasiswa per negara")
    kiri.set_xlabel("Jumlah beasiswa")

    kanan.bar(per_jenjang.index, per_jenjang.values, color=ORANYE, alpha=0.9)
    for i, nilai in enumerate(per_jenjang.values):
        kanan.text(i, nilai + 0.1, str(nilai), ha="center", fontsize=8.5)
    kanan.set_title("Beasiswa yang membuka jenjang tertentu")
    kanan.set_xlabel("Jenjang")
    kanan.set_ylabel("Jumlah beasiswa")
    simpan(fig, "06_sebaran_katalog.png")

    return {
        "negara_dominan": per_negara.index[0],
        "jumlah_negara_dominan": int(per_negara.iloc[0]),
        "pangsa_dominan": per_negara.iloc[0] / per_negara.sum() * 100,
        "jumlah_negara": int(per_negara.size),
    }


# ── 7. hasil pengecekan katalog (scraping/Tavily) ──────────────────
def grafik_sinkron(sinkron: pd.DataFrame) -> dict:
    if sinkron.empty:
        return {"catatan": "belum ada data sinkronisasi"}

    data = sinkron.dropna(subset=["started_at"]).copy()
    data["label"] = data["started_at"].astype(str).str[5:16]

    fig, ax = plt.subplots(figsize=(8, 4.4))
    x = range(len(data))
    ax.bar([i - 0.2 for i in x], data["candidates_found"], width=0.4,
           color=ABU, label="kandidat ditemukan")
    ax.bar([i + 0.2 for i in x], data["candidates_new"], width=0.4,
           color=HIJAU, label="kandidat baru (lolos dedupe)")
    ax.set_xticks(list(x), data["label"], rotation=15)
    ax.set_title("Hasil pengecekan katalog otomatis")
    ax.set_ylabel("Jumlah kandidat beasiswa")
    ax.set_xlabel("Waktu pengecekan")
    ax.legend(fontsize=9)
    simpan(fig, "07_hasil_sinkronisasi.png")

    return {
        "jumlah_pengecekan": len(data),
        "total_kandidat": int(data["candidates_found"].sum()),
        "total_baru": int(data["candidates_new"].sum()),
    }


def tulis_ringkasan(hasil: dict, jumlah_baris: int, jumlah_run: int) -> None:
    baris = [
        "# Ringkasan EDA Rekomendasi Beasiswa",
        "",
        f"- Baris skor yang dianalisis: **{jumlah_baris}**",
        f"- Jumlah sesi perhitungan (run): **{jumlah_run}**",
        "- Sumber: `datasets/recommendation_items.csv` dan `datasets/scholarships.csv`",
        "",
        "## Temuan",
        "",
        f"1. **Skor akhir** — median **{hasil['distribusi']['median_skor']:.1f}**, "
        f"rentang {hasil['distribusi']['skor_min']:.1f}-{hasil['distribusi']['skor_maks']:.1f}. "
        f"Sebanyak **{hasil['distribusi']['persen_layak']:.1f}%** melewati ambang layak 75.",
        f"2. **Komponen paling menentukan** secara rata-rata: "
        f"**{hasil['kontribusi']['komponen_terbesar']}**.",
        f"3. **Korelasi tertinggi dengan skor akhir**: "
        f"**{hasil['korelasi']['korelasi_terkuat']}** (r = "
        f"{hasil['korelasi']['nilai_korelasi_terkuat']:.2f}).",
        f"4. **Negara tujuan** — median skor tertinggi pada tujuan "
        f"**{hasil['negara']['negara_median_tertinggi']}** "
        f"({hasil['negara']['median_tertinggi']:.1f}), terendah "
        f"**{hasil['negara']['negara_median_terendah']}** "
        f"({hasil['negara']['median_terendah']:.1f}).",
        f"5. **Syarat IPK** — median skor {hasil['ipk']['median_memenuhi']:.1f} saat syarat "
        f"terpenuhi vs {hasil['ipk']['median_tidak_memenuhi']:.1f} saat tidak "
        f"(selisih {hasil['ipk']['selisih']:.1f} poin). "
        f"**{hasil['ipk']['persen_tidak_memenuhi']:.1f}%** baris berada di bawah syarat.",
        f"6. **Katalog** — {hasil['katalog']['jumlah_negara']} negara, didominasi "
        f"**{hasil['katalog']['negara_dominan']}** "
        f"({hasil['katalog']['jumlah_negara_dominan']} beasiswa, "
        f"{hasil['katalog']['pangsa_dominan']:.0f}% katalog).",
    ]
    if "sinkron" in hasil and hasil["sinkron"].get("jumlah_pengecekan"):
        baris.append(
            f"7. **Pengecekan otomatis** — {hasil['sinkron']['jumlah_pengecekan']} kali, "
            f"{hasil['sinkron']['total_kandidat']} kandidat ditemukan, "
            f"{hasil['sinkron']['total_baru']} di antaranya baru."
        )
    baris += [
        "",
        "## Catatan metode",
        "",
        "Skor = 30% IPK + 25% bidang + 15% jenjang + 15% negara + 10% prestasi + 5% deadline.",
        "Karena itu kontribusi tiap komponen di grafik 2 sudah dikalikan bobotnya.",
        "",
        "Data berasal dari **simulasi skenario profil** (36 kombinasi IPK x jenjang x",
        "negara tujuan), bukan data penerima beasiswa sesungguhnya.",
        "",
    ]
    (OUT / "RINGKASAN.md").write_text("\n".join(baris), encoding="utf-8")


def main() -> None:
    print("EDA rekomendasi beasiswa")
    items, katalog, sinkron = muat()
    print(f"  baris skor: {len(items)} | run: {items['run_id'].nunique()} | katalog: {len(katalog)}")
    print("\nmembuat grafik:")

    hasil = {
        "distribusi": grafik_distribusi(items),
        "kontribusi": grafik_kontribusi(items),
        "korelasi": grafik_korelasi(items),
        "negara": grafik_negara(items),
        "ipk": grafik_syarat_ipk(items),
        "katalog": grafik_katalog(katalog),
        "sinkron": grafik_sinkron(sinkron),
    }
    tulis_ringkasan(hasil, len(items), items["run_id"].nunique())
    print(f"\nringkasan: {OUT / 'RINGKASAN.md'}")


if __name__ == "__main__":
    main()
