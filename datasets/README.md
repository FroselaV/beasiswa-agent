# Dataset untuk EDA

Dihasilkan otomatis oleh `scripts/export_dataset.py` dari `storage/app.db`.
Semua angka adalah keluaran nyata sistem (bukan data karangan), tetapi
**bersifat simulasi skenario**: profil mahasiswa dibuat untuk menguji
algoritma rekomendasi, bukan data penerima beasiswa sesungguhnya.

## Berkas

| Berkas | Baris | Isi |
|---|---|---|
| `scholarships.csv` | 62 | katalog beasiswa: negara, jenjang, min IPK, dana, deadline, tautan |
| `recommendation_items.csv` | 2925 | **dataset utama**: skor tiap beasiswa per run + 6 komponen + snapshot profil |
| `programs.csv` | 40 | prodi per kampus: akreditasi, jumlah mata kuliah, SKS, jumlah prospek karier |
| `courses.csv` | 230 | mata kuliah per prodi (semester, SKS) |
| `careers.csv` | 72 | prospek karier per prodi |
| `sync_runs.csv` | 9 | log pengecekan katalog: halaman diperiksa, kandidat ditemukan |
| `scholarship_candidates.csv` | 37 | hasil ekstraksi web: status approved/rejected/pending |
| `development_resources.csv` | 86 | kursus/sertifikasi hasil pencarian Tavily |
| `profile_analyses.csv` | 103 | skor kesiapan + jumlah kekuatan/kelemahan/celah |

## Kolom penting di `recommendation_items.csv`

| Kolom | Arti |
|---|---|
| `score` | skor akhir 0-100 |
| `comp_gpa` .. `comp_deadline` | nilai 6 komponen (0-100) sebelum dibobot |
| `rank` | urutan dalam satu run (1 = paling cocok) |
| `profile_*` | snapshot profil saat skor dihitung (IPK, jurusan, negara tujuan, jumlah skill) |
| `n_reasons` / `n_gaps` | berapa alasan cocok & syarat yang belum terpenuhi |

## Cara membaca di Python

```python
import pandas as pd
df = pd.read_csv("datasets/recommendation_items.csv")
df[['comp_gpa','comp_field','comp_degree','comp_country',
    'comp_achievement','comp_deadline','score']].corr()['score']
```

## Cara membaca di Excel

Buka langsung file CSV-nya (UTF-8 dengan BOM, jadi terbaca di Excel Indonesia).
