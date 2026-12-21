# Ringkasan EDA Rekomendasi Beasiswa

- Baris skor yang dianalisis: **2257**
- Jumlah sesi perhitungan (run): **115**
- Sumber: `datasets/recommendation_items.csv` dan `datasets/scholarships.csv`

## Temuan

1. **Skor akhir** — median **66.1**, rentang 22.6-89.9. Sebanyak **36.2%** melewati ambang layak 75.
2. **Komponen paling menentukan** secara rata-rata: **IPK**.
3. **Korelasi tertinggi dengan skor akhir**: **IPK** (r = 0.82).
4. **Negara tujuan** — median skor tertinggi pada tujuan **Indonesia** (68.6), terendah **Inggris** (64.5).
5. **Syarat IPK** — median skor 71.8 saat syarat terpenuhi vs 56.0 saat tidak (selisih 15.8 poin). **25.7%** baris berada di bawah syarat.
6. **Katalog** — 18 negara, didominasi **Indonesia** (11 beasiswa, 32% katalog).
7. **Pengecekan otomatis** — 4 kali, 33 kandidat ditemukan, 26 di antaranya baru.

## Catatan metode

Skor = 30% IPK + 25% bidang + 15% jenjang + 15% negara + 10% prestasi + 5% deadline.
Karena itu kontribusi tiap komponen di grafik 2 sudah dikalikan bobotnya.

Data berasal dari **simulasi skenario profil** (36 kombinasi IPK x jenjang x
negara tujuan), bukan data penerima beasiswa sesungguhnya.
