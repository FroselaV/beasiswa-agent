# Beasiswa Agent — Multi-Agent berbasis LangGraph

Sistem **multi-agent** untuk membantu mahasiswa: menganalisis profil & merencanakan
pengembangan diri, merekomendasikan beasiswa berdasarkan tingkat kecocokan, serta
memberi informasi universitas & program studi.

> **Wajib LangGraph.** Seluruh orkestrasi dijalankan sebagai graph
> (`backend/orchestration/graph.py`). Agent **tidak** punya `handle()`/`run()`, dan
> `Orchestrator` **tidak** punya jalur eksekusi sendiri — lihat
> `tests/test_graph.py::test_tidak_ada_handle_di_agent`.

---

## 1. Tiga agent

| # | Agent | Tugas | Tool |
|---|-------|-------|------|
| 1 | **Student Profile & Development** (`profile_agent`) | Mengumpulkan profil (latar belakang, organisasi, prestasi, keterampilan), mengidentifikasi kekuatan & kelemahan, menghitung skor kesiapan, menyusun rencana pengembangan (kursus/pelatihan/sertifikasi/aktivitas) | `get_profile`, `update_profile`, `add_experience`, `add_skill`, `analyze_profile` |
| 2 | **Scholarship Recommendation** (`scholarship_agent`) | Mengklasifikasikan katalog beasiswa, mencocokkan syarat dengan profil, menghitung skor kecocokan (content-based filtering + weighted scoring), menampilkan peringkat + alasan | `recommend_scholarships`, `scholarship_detail`, `scholarship_deadlines`, `catalog_summary` |
| 3 | **University & Program Insight** (`campus_agent`) | Profil universitas, persyaratan penerimaan, struktur kurikulum, kompetensi lulusan, prospek karier — **prodi disaring mengikuti jurusan di profil** | `programs_for_profile`, `list_universities`, `university_detail`, `program_detail`, `career_prospects` |

### Apakah Agent 2 harus menunggu Agent 1 selesai?

**Tidak.** Ketiganya berjalan sebagai node di graph yang sama dan hanya terhubung
lewat data (state), bukan urutan pembangunan:

```
        StudentProfile (kontrak data)
                  │
      ┌───────────┼───────────┐
      ▼           ▼           ▼
   Agent 1     Agent 2     Agent 3
   Profil      Beasiswa    Kampus
```

- **Skema profil** yang harus dibuat lebih dulu — bukan Agent 1.
- Agent 2 sudah bisa bekerja dengan 4 field minimum: `gpa`, `degree`, `major`,
  `destination_country`.
- Keluaran Agent 1 (`prestasi`, `skill`) **meningkatkan** akurasi skor Agent 2
  (komponen prestasi 10%), dan `skill_gaps` dipakai untuk menjelaskan kenapa skor
  sebuah beasiswa rendah.
- Bila profil belum lengkap, Agent 2 tetap jalan dengan degradasi anggun, bukan error.

---

## 2. Kenapa LangGraph (dan bagaimana bentuknya)

```
        START
          │
       router ──(tidak ada agent cocok)──▶ help ──▶ END
          │
        agent ──(tidak ada tool)──┐
          │                       │
        tools ──────────────────▶ advance ──(masih ada agent)──▶ agent
                                    │
                                  END
```

| Node | Tanggung jawab |
|------|----------------|
| `router` | Menghitung `match_score` tiap agent dari kata kunci, memilih maksimal 2 agent (ambang 0.45) |
| `agent` | Memilih tool: lewat LLM (`tool_choice`) bila dikonfigurasi, jika tidak lewat aturan deterministik |
| `tools` | Mengeksekusi tool, menyusun jawaban, menyimpan hasil terstruktur |
| `advance` | Menaikkan indeks; memutuskan lanjut ke agent berikutnya atau `END` |
| `help` | Jawaban bantuan bila tidak ada agent yang cocok (tidak dicatat sebagai agent) |

- Siklus `advance → agent` inilah bukti orkestrasi berupa graph, bukan `if`/`for`.
- `RECURSION_LIMIT = 25` mencegah loop tak berujung.
- Checkpointer `InMemorySaver` menyimpan state per `thread_id = chat-<session>`.
- Struktur graph bisa dilihat langsung: `GET /api/graph` dan `GET /api/graph/mermaid`
  (tempel ke <https://mermaid.live> untuk gambar diagram di laporan).

---

## 3. Metode rekomendasi (Agent 2)

**Content-based filtering**: atribut beasiswa dibandingkan dengan isi profil
(bidang studi, minat, negara tujuan). Pencocokan bidang memakai **awalan kata**
(5 huruf) sehingga "Sistem Informasi" tetap cocok dengan "Teknik Informatika".

**Weighted scoring**: tiap komponen bernilai 0–100, lalu dijumlahkan berbobot.

```
skor = 100 × Σ ( bobot_i × komponen_i / 100 )
```

| Komponen | Bobot | Cara menilai |
|---|---|---|
| `gpa` | 30% | 100 bila jauh di atas syarat, 70 tepat di syarat, turun bila di bawah |
| `field` | 25% | 70 untuk bidang "semua"; 40–100 dari irisan kata; 25 bila tidak cocok |
| `degree` | 15% | 100 bila jenjang ada di daftar, 0 bila tidak |
| `country` | 15% | Diambil **yang terbaik** dari semua negara tujuan; 100 bila cocok/"Luar Negeri", 40 bila berbeda, 35 bila salah arah (LN vs dalam negeri) |
| `achievement` | 10% | Poin prestasi (internasional 100, nasional 80, wilayah 60, lokal 40) + bonus keterampilan |
| `deadline` | 5% | 100 bila 46–120 hari, 90 bila ≤45 hari, 60 bila ≤14 hari, 0 bila sudah tutup |

Contoh perhitungan (komponen: 100, 80, 100, 100, 70, 90):

```
0.30×100 + 0.25×80 + 0.15×100 + 0.15×100 + 0.10×70 + 0.05×90
= 30 + 20 + 15 + 15 + 7 + 4.5 = 91.5
```

Setiap hasil menyertakan `breakdown` (nilai per komponen), `reasons` (alasan cocok),
dan `gaps` (syarat yang belum terpenuhi) — sehingga rekomendasi bisa dipertanggungjawabkan,
bukan kotak hitam.

Hasil setiap perhitungan disimpan ke `recommendation_runs` + `recommendation_items`
supaya **bisa direproduksi** dan dibandingkan antar waktu.

---

## 4. Agent 1: skor kesiapan

```
kesiapan = 0.35 × IPK/4×100
         + 0.25 × poin prestasi tertinggi
         + 0.20 × min(100, Σ level keterampilan × 8)
         + 0.10 × konversi TOEFL ITP → IELTS → 0-100
         + 0.10 × min(100, jumlah organisasi × 40)
```

Dari skor itu diturunkan: kekuatan, kelemahan, **celah keterampilan** (dibandingkan
dengan daftar keterampilan per bidang studi), dan **rencana pengembangan** berprioritas.

---

## 4b. Agent 4 - Persiapan Ujian Beasiswa

Latihan ujian tertulis seleksi beasiswa: bahasa Inggris, numerik, logika, dan
kemampuan akademik.

Alur:

    mulai_latihan(kategori, tingkat, jumlah)
        -> soal dibuat LLM (temperature 0.6), divalidasi kode
        -> bila LLM tidak ada/balasannya tidak sah: BANK_SOAL bawaan
        -> sesi disimpan (kunci jawaban TIDAK dikirim ke klien)
    kumpulkan_jawaban(session_id, jawaban)
        -> penilaian otomatis, skor, benar/salah per soal
        -> pembahasan dibuka
        -> kategori terlemah + rekomendasi materi belajar
    riwayat_latihan(limit)
        -> progres skor sebelumnya

| Berkas | Isi |
|---|---|
| agents/exam_agent/quiz.py | bank soal cadangan, validasi soal LLM, pembuat soal |
| agents/exam_agent/tools.py | mulai_latihan, kumpulkan_jawaban, riwayat_latihan, render |
| agents/exam_agent/agent.py | ExamAgent (pakai_narasi_llm = False) |
| backend/api/routes/exam.py | POST /api/exam/start, POST /api/exam/{id}/submit, GET /api/exam/history, GET /api/exam/options |
| frontend/components/ExamPanel.tsx | kuis berbatas waktu, penilaian, pembahasan |

Keamanan ujian: kunci jawaban dan pembahasan hanya dikirim setelah jawaban
dikumpulkan, sehingga tidak bisa dibaca dari jaringan sebelum waktu habis.

Batas waktu bawaan: 90 detik per soal (mis. 5 soal = 450 detik) dan penilaian
otomatis berjalan di server.

## 4c. Agent 5 - Produktivitas & Manajemen Waktu

Mengelola kegiatan akademik dan non-akademik, menentukan prioritas dengan aturan,
mendeteksi bentrokan jadwal, dan mengingatkan tenggat.

Alur:

    tambah_aktivitas(nama, jenis, mulai, selesai, tenggat, kepentingan)
        -> disimpan, langsung diberi skor prioritas & kuadran
    prioritas_aktivitas(limit)
        -> urut berdasarkan skor; terlambat naik peringkat
    deteksi_bentrok_jadwal()
        -> pasangan kegiatan yang waktunya bertumpang tindih + usulan geser
    jadwal_mingguan(hari)
        -> jadwal terstruktur per tanggal
    pengingat_tenggat(hari)
        -> kegiatan yang mendekati / melewati tenggat

Aturan penjadwalan (agents/productivity_agent/planning.py, murni tanpa LLM):

| Komponen | Nilai |
|---|---|
| Urgensi | 5 = terlambat / <=1 hari, 4 = <=3 hari, 3 = <=7 hari, 2 = <=14 hari, 1 = lainnya |
| Skor prioritas | 50% kepentingan (1-5) + 40% urgensi + 10% bonus bila terlambat, diskala 0-100 |
| Kuadran | penting x mendesak: kerjakan sekarang / jadwalkan / selesaikan cepat / tunda |
| Bentrok | dua kegiatan dengan irisan waktu lebih dari 0 menit |
| Saran | yang skor prioritasnya lebih rendah digeser ke setelah kegiatan prioritas tinggi selesai |

Jenis kegiatan menerima sinonim: rapat -> organisasi, tugas/kuliah ->
akademik, olahraga -> pribadi.

| Berkas | Isi |
|---|---|
| agents/productivity_agent/planning.py | seluruh aturan prioritas, bentrok, pengingat |
| agents/productivity_agent/tools.py | tambah/daftar/prioritas/bentrok/jadwal/pengingat/selesai/hapus |
| agents/productivity_agent/agent.py | ProductivityAgent (pakai_narasi_llm = False) |
| backend/api/routes/productivity.py | /api/activities (POST, GET), /priority, /conflicts, /schedule, /reminders, /{id}/done, DELETE |
| frontend/components/ProductivityPanel.tsx | form kegiatan, prioritas, bentrokan, jadwal, pengingat |

## 4d. Notifikasi email (deadline beasiswa & tenggat kegiatan)

Pengingat dikirim lewat email SMTP:

- **Beasiswa**: pada ambang H-7 dan H-3 (sekali per ambang).
- **Kegiatan**: pengingat HARIAN selama 7 hari terakhir sampai hari-H
  (H-7, H-6, ..., H-1, H). Kuncinya memakai sisa hari, jadi tiap hari terkirim
  sekali dan tidak dobel pada hari yang sama.
- **Otomatis**: penjadwal berjalan di dalam aplikasi (background task) setiap
  NOTIFIKASI_INTERVAL_MENIT menit, sehingga tidak perlu klik tombol.

Cara kerja:

    kandidat_beasiswa(ambang=(7,3))
        -> beasiswa dengan sisa 0..ambang hari yang belum pernah dinotifikasi
    kirim_notifikasi_beasiswa()
        -> satu email berisi semua kandidat (HTML + teks)
        -> dicatat per (jenis, ref_id, ambang) supaya TIDAK kirim dobel
    kandidat_kegiatan() / kirim_pengingat_kegiatan()
        -> aturan yang sama untuk tenggat kegiatan (Agent 5)

Konfigurasi .env (opsional, fitur tetap jalan tanpanya):

| Variabel | Contoh |
|---|---|
| SMTP_HOST | smtp.gmail.com |
| SMTP_PORT | 587 |
| SMTP_USER | emailkamu@gmail.com |
| SMTP_PASSWORD | App Password 16 huruf (bukan password akun) |
| SMTP_FROM | emailkamu@gmail.com |
| SMTP_STARTTLS | true (port 587) / false untuk port 465 |
| NOTIFIKASI_EMAIL_AKTIF | true |

Bila SMTP belum diisi, pengiriman berjalan dalam **mode simulasi**: kandidat tetap
dihitung dan ditampilkan, tetapi status tidak dicatat sehingga setelah SMTP diisi
pengingat yang sama tetap bisa terkirim.

Penjadwalan harian (server tidak perlu 24 jam):

`powershell
# Windows Task Scheduler, sekali sehari
python scripts/kirim_notifikasi.py --jenis semua --ambang 7,3
`

Endpoint:

| Endpoint | Fungsi |
|---|---|
| GET /api/notifications/status | konfigurasi SMTP, antrean, riwayat |
| GET /api/notifications/candidates | daftar yang akan dinotifikasi |
| POST /api/notifications/scholarship | kirim pengingat beasiswa |
| POST /api/notifications/activities | kirim pengingat kegiatan |
| POST /api/notifications/all | keduanya |

## 5. LangChain & LangGraph

Dua library ini dipakai pada lapis yang berbeda, dan keduanya **bukan hiasan** —
semua import punya pemakaian nyata:

| Lapis | Library & kelas | Berkas |
|---|---|---|
| Memanggil LLM (request, auth, retry) | `langchain_openai.ChatOpenAI` | `shared/llm.py` |
| Binding tool & pembacaan `tool_calls` | `ChatOpenAI.bind_tools`, `AIMessage.tool_calls` | `shared/llm.py` |
| Definisi tool + skema function calling | `langchain_core.tools.StructuredTool`, `convert_to_openai_tool` | `shared/tools.py` |
| Tipe pesan | `langchain_core.messages.SystemMessage/HumanMessage/AIMessage` | `agents/base.py`, `shared/llm.py` |
| Orkestrasi multi-agent (graph, siklus, state) | `langgraph.graph.StateGraph`, `langgraph.checkpoint.memory.InMemorySaver` | `backend/orchestration/graph.py` |

Alurnya:

```
agents/base.py                 shared/llm.py                  Groq/OpenAI
  SystemMessage(...)  ──────▶  ChatOpenAI.bind_tools(...)  ──────▶  API
  HumanMessage(...)            AIMessage.tool_calls  ◀──────

shared/tools.py
  Tool  ──▶ StructuredTool.from_function() ──▶ skema + eksekusi

backend/orchestration/graph.py
  StateGraph: router → agent → tools → advance → (agent | END)
```

`tests/test_langchain.py` menjadi penjaga syarat ini: ia membaca berkas sumber
dan memastikan pola import `from langchain_core...`, `from langchain_openai...`,
`from langgraph...` benar-benar ada, serta memastikan `agents/base.py` tidak lagi
menyusun pesan sebagai `dict` manual.

Catatan: tanpa `LLM_API_KEY`, `LLMClient` tetap berperilaku sebagai `mock`
(tanpa jaringan), sehingga 236 test berjalan tanpa kunci API.

## 5b. Database (SQLite)

| Kelompok | Tabel |
|---|---|
| Profil | `students`, `student_experiences`, `student_skills`, `profile_analyses` |
| Katalog beasiswa | `scholarships` |
| Katalog kampus | `universities`, `study_programs`, `program_courses`, `career_prospects` |
| Riwayat | `recommendation_runs`, `recommendation_items` |
| Metadata | `meta` (versi katalog) |

Katalog diisi otomatis dari `data/scholarships.json` (**34 beasiswa di 18 negara**)
dan `data/universities.json` (**9 kampus, 23 program studi**) saat aplikasi start. Seed bersifat
idempotent: bila isi JSON berubah, katalog diganti (dideteksi dari hash file).

Semua akses SQL hanya di `backend/db/repositories.py`, sehingga pindah ke PostgreSQL
cukup mengganti lapisan itu.

---

## 6. Struktur folder

```
beasiswa-agent/
├── agents/
│   ├── base.py              # hook agent (tanpa handle/run)
│   ├── registry.py
│   ├── profile_agent/       # Agent 1
│   ├── scholarship_agent/   # Agent 2 (+ scoring.py)
│   └── campus_agent/        # Agent 3
├── backend/
│   ├── api/routes/          # health, chat, agents, students, scholarships, campus, graph
│   ├── core/                # config, logging
│   ├── db/                  # database, repositories, seed
│   ├── orchestration/       # state, graph (LangGraph), orchestrator
│   └── main.py
├── data/                    # katalog terkurasi (JSON)
├── frontend/                # Vite + React + TypeScript
├── shared/                  # schemas, llm client, tools, utils
├── tests/                   # 98 test
└── scripts/smoke.py
```

---

## 7. Menjalankan

### Backend

```powershell
cd beasiswa-agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env      # opsional; tanpa ini LLM=mock
uvicorn backend.main:app --reload --port 8000
```

- `http://127.0.0.1:8000/docs` — Swagger
- `http://127.0.0.1:8000/api/health` — status + jumlah data
- `http://127.0.0.1:8000/api/graph` — struktur graph

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Buka `http://localhost:5173` (proxy `/api` → `127.0.0.1:8000`).

### LLM

Tanpa `LLM_API_KEY`, sistem berjalan dengan `LLM_PROVIDER=mock`: pemilihan tool
memakai aturan deterministik dan jawaban disusun dari template. Untuk memakai LLM
(Groq/OpenAI/OpenRouter/Ollama), isi `.env`:

```
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-120b
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=...
```

Satu implementasi klien (`shared/llm.py`) melayani semua penyedia karena memakai
protokol chat completions yang kompatibel OpenAI.

---

## 8. Contoh pertanyaan

| Pertanyaan | Agent |
|---|---|
| "analisis profil saya dan rencana pengembangan" | 1 |
| "apa kekuatan dan kelemahan saya?" | 1 |
| "carikan beasiswa yang cocok untuk saya" | 2 |
| "deadline beasiswa terdekat" | 2 |
| "syarat beasiswa chevening" | 2 |
| "kurikulum Sistem Informasi di UIB" | 3 |
| "prospek karier lulusan informatika" | 3 |
| "analisis profil saya dan carikan beasiswa" | 1 + 2 (siklus graph) |

---

## 9. Test

```powershell
pytest -q     # 236 test
```

| Berkas | Isi |
|---|---|
| `tests/test_scoring.py` | Komponen skor, rentang, alasan/celah, pengurutan |
| `tests/test_profile_agent.py` | Analisis profil, skor kesiapan, update field, validasi |
| `tests/test_scholarship_agent.py` | Rekomendasi, riwayat run, deadline, klasifikasi katalog |
| `tests/test_campus_agent.py` | Daftar kampus, kurikulum, kompetensi, karier |
| `tests/test_graph.py` | Struktur graph, routing, **siklus 2 agent**, help, checkpointer, endpoint |
| `tests/test_api.py` | Semua endpoint HTTP + 404 |
| `tests/test_schemas.py` | Normalisasi input: sinonim jenis pengalaman & tingkat prestasi |
| `tests/test_multi_negara.py` | Negara berganda, cakupan katalog, saran pengembangan per bidang |
| `tests/test_sesuai_profil.py` | Prodi mengikuti jurusan profil, rekomendasi berubah saat profil diubah |
| `tests/test_sync.py` | Validasi kandidat, staging, dedupe, persetujuan, TTL on-demand |
| `tests/test_semua_jurusan.py` | Rumpun ilmu & jaminan minimal 3 saran untuk jurusan apa pun |
| `tests/test_resources.py` | Pencarian kursus/sertifikasi, dedupe cache, label belum diverifikasi |
| `tests/test_langchain.py` | Penjaga: import `langchain`/`langgraph` ada dan benar-benar dipakai |

### Input yang toleran

Formulir pengalaman memakai format `jenis|judul|peran|tahun|tingkat`. Nilai yang
ditulis bebas tetap diterima dan dinormalkan di backend, sehingga tidak berakhir
dengan HTTP 422:

| Ditulis | Disimpan sebagai |
|---|---|
| `kompetisi`, `lomba`, `juara`, `penghargaan` | `prestasi` |
| `BEM`, `himpunan`, `ukm`, `komunitas` | `organisasi` |
| `magang`, `internship` | `kerja` |
| `kepanitiaan`, `volunteer`, `relawan` | `kegiatan` |
| tingkat `Universitas` / `kampus` / `fakultas` | `lokal` |
| tingkat `provinsi` / `regional` | `wilayah` |

Validasi yang memang penting (IPK 0–4, level keterampilan 1–5) tetap ditolak.

---

### Negara tujuan lebih dari satu

Profil menerima **daftar** negara (`destination_countries`), bukan satu nilai.
Kolom lama `destination_country` tetap diisi otomatis dengan negara pertama agar
data lama tidak rusak (ada migrasi `ALTER TABLE` di `backend/db/database.py`).

Perhitungan skor mengambil **nilai terbaik** dari semua negara tujuan:

```
tujuan = ["Amerika Serikat", "Inggris"]
beasiswa Inggris  -> country 100
beasiswa AS       -> country 100
beasiswa Jepang   -> country 40
```

Menambah negara pilihan tidak pernah menurunkan skor beasiswa di negara lain.

### Saran pengembangan per bidang studi

Agent 1 memakai *playbook* per jurusan (`FIELD_PLAYBOOK`), bukan saran generik:

| Jurusan | Contoh saran |
|---|---|
| Ilmu Hukum | magang firma hukum/advokat, pelatihan legal drafting, moot court, PKPA |
| Sistem Informasi | alat BI + 2 dashboard, magang business analyst, sertifikasi manajemen proyek |
| Akuntansi | Brevet A/B + Excel lanjutan, magang KAP, lomba akuntansi |
| Informatika | portofolio GitHub, sertifikasi cloud, hackathon |

Kebutuhan bahasa diambil dari negara tujuan (`LANGUAGE_BY_COUNTRY`): AS -> TOEFL
iBT, Inggris/Australia/Belanda -> IELTS 6.5, Jepang -> JLPT, Korea -> TOPIK,
China -> HSK. Saran tes **tidak** muncul bila skor bahasa sudah di atas ambang.

### Semua agent membaca profil yang sama

Profil adalah **sumber tunggal** untuk kedua agent analitis:

| Agent | Bagian profil yang dipakai |
|---|---|
| Agent 1 | seluruh profil (IPK, organisasi, prestasi, keterampilan, negara tujuan) |
| Agent 2 | `gpa`, `major` + `field_interest`, `degree`, `destination_countries`, `experiences`, `skills` |
| Agent 3 | `major` (dan `field_interest` bila jurusan kosong) |

Konsekuensinya, **begitu profil diubah, hasilnya ikut berubah** tanpa langkah tambahan:

- Tab Rekomendasi menghitung ulang otomatis setiap tombol Simpan profil ditekan
  (`refreshKey` di `App.tsx`).
- Tab Kampus menampilkan blok "Program studi sesuai jurusanmu" yang ikut berubah
  saat jurusan diganti.
- Di chat, "prodi saya apa saja yang cocok?" langsung memakai jurusan profil.

Rekomendasi bisa menampilkan **semua** beasiswa (bukan hanya 5 teratas): pilih
"Semua beasiswa" di tab Rekomendasi, atau kirim `{"limit": null}` ke
`POST /api/scholarships/recommend`. Endpoint `GET /api/programs/rekomendasi`
mengembalikan semua prodi yang cocok beserta kampusnya.

### Pengecekan beasiswa terbaru

Katalog kini bisa diperbarui otomatis tanpa menunggu edit manual.

| Tahap | Dikerjakan oleh |
|---|---|
| Menemukan halaman | **Tavily** (hanya discovery) + 8 halaman resmi di `data/scholarship_sources.json` |
| Mengunduh teks halaman | httpx + BeautifulSoup (`backend/integrations/webpage.py`) |
| Mengubah teks jadi data | **LLM** (Groq/OpenAI-compatible) dengan skema ketat (`extract.py`) |
| Validasi | kode: deadline lewat, IPK di luar 0-4, nama terlalu pendek, halaman bukan beasiswa -> ditolak |
| Dedupe | nama + penyedia dibandingkan dengan katalog dan kandidat lama |
| Staging | masuk tabel `scholarship_candidates` dengan status `pending` |
| Persetujuan | **kamu** di tab Rekomendasi (Setujui / Tolak) |

Tavily **tidak** mengekstrak data; ia hanya memberi URL. Kalau Tavily memberi
halaman yang salah, validasi dan persetujuan manusia yang menahan.

Pemicu pengecekan:

1. **On-demand** (default) - saat user minta rekomendasi dan cache lebih tua dari
   `SCHOLARSHIP_SYNC_TTL_HOURS` (default 12 jam). Kegagalan tidak menggagalkan
   rekomendasi; katalog lama tetap dipakai.
2. **Manual** - tombol "Cek beasiswa baru" di tab Rekomendasi
   (`POST /api/scholarships/sync`).
3. **Harian** (opsional) - `SCHOLARSHIP_DAILY_SYNC=true`; hanya berguna bila
   backend hidup 24/7.

Endpoint terkait: `GET /api/scholarships/sync-status`,
`GET /api/scholarships/candidates`,
`POST /api/scholarships/candidates/{id}/approve` dan `/reject`.

Biaya: Tavily gratis 1.000 kredit/bulan. Satu pengecekan = 3 pencarian +
maksimal `SCHOLARSHIP_SYNC_MAX_SOURCES` halaman (default 5).

Catatan kuota LLM: paket gratis Groq membatasi 8.000 token per menit. Karena itu
teks halaman dipotong 3.500 karakter, ada jeda 1,5 detik antar halaman, dan bila
tetap kena 429 pipeline menunggu 6 detik lalu mencoba sekali lagi. Halaman yang
gagal dilewati dan dicatat di errors - tidak menggagalkan seluruh pengecekan.
maksimal `SCHOLARSHIP_SYNC_MAX_SOURCES` halaman (default 5).

### Semua jurusan mendapat saran pengembangan

`FIELD_PLAYBOOK` hanya mencakup jurusan populer, sehingga dulu jurusan lain bisa
mendapat rencana kosong. Sekarang ada tiga lapis cadangan
(`agents/profile_agent/playbooks.py`):

1. **jurusan spesifik** - mis. Ilmu Hukum, Sistem Informasi
2. **rumpun ilmu** - 10 rumpun: komputer, kesehatan, teknik, ekonomi, hukum,
   sosial, humaniora, pendidikan, sains, pertanian
3. **umum** - dipakai bila jurusan tidak dikenali sama sekali

Ditambah `pelengkap_rencana()` yang menjamin **minimal 3 saran** walau mahasiswa
sudah punya prestasi, organisasi, dan skor bahasa yang baik. Klasifikasi rumpun
memakai kata kunci terpanjang + prioritas rumpun kesehatan, supaya
"Pendidikan Dokter Gigi" tidak jatuh ke rumpun pendidikan.

### Sumber belajar dari internet (kursus, sertifikasi, lomba)

Tool `cari_pengembangan_online` memakai Tavily untuk mencari:

| Query yang dijalankan | Contoh hasil |
|---|---|
| kursus online bersertifikat <jurusan> | Coursera, edX, Dicoding |
| pelatihan <keterampilan> bersertifikat | pelatihan BNSP, PPM Manajemen |
| sertifikasi profesi <jurusan> | sertifikasi resmi lembaga |
| lomba/kompetisi <jurusan> | lomba nasional, hackathon |

Hasil disimpan di tabel `development_resources` (dedupe per URL) supaya tidak
memanggil Tavily berulang, dan **selalu ditampilkan dengan URL aslinya** serta
label "belum diverifikasi". Tidak ada klaim bahwa kursus masih dibuka.

Endpoint: `GET /api/students/resources` (cache) dan
`POST /api/students/resources/search` (cari sekarang). Di UI, bagian ini ada di
tab **Analisis**.

### Dataset untuk EDA (matkul Visualisasi Data)

`scripts/export_dataset.py` mengekspor database ke folder `datasets/` dalam bentuk
CSV siap dipakai pandas/Excel/Colab:

```powershell
python scripts/export_dataset.py
```

Hasil ekspor pada database contoh: **1.411 baris** dalam 9 berkas.

| Berkas | Isi |
|---|---|
| `recommendation_items.csv` | **dataset utama** - skor tiap beasiswa per run, 6 komponen, rank, snapshot profil |
| `scholarships.csv` | katalog beasiswa (negara, jenjang, min IPK, dana, deadline, tautan) |
| `programs.csv` | prodi per kampus (akreditasi, jumlah mata kuliah, SKS, jumlah karier) |
| `courses.csv` | mata kuliah per prodi |
| `careers.csv` | prospek karier per prodi |
| `sync_runs.csv` | log pengecekan katalog |
| `scholarship_candidates.csv` | hasil ekstraksi web (approved/rejected/pending) |
| `development_resources.csv` | kursus/sertifikasi hasil pencarian Tavily |
| `profile_analyses.csv` | skor kesiapan + jumlah kekuatan/kelemahan/celah |

Setiap kali rekomendasi dihitung, `recommendation_runs` kini menyimpan
`profile_snapshot` (IPK, jurusan, negara tujuan, jumlah skill) sehingga baris
data tetap bermakna walau profil mahasiswa diubah kemudian.

Catatan kejujuran untuk laporan: data ini adalah **keluaran nyata algoritma**
atas **skenario profil simulasi**, bukan data penerima beasiswa sesungguhnya.
Sebutkan hal ini di bagian batasan penelitian.

### EDA untuk matkul Visualisasi Data

- scripts/simulasi_skenario.py - menjalankan 36 skenario profil (IPK x jenjang x
  negara tujuan) agar dataset punya variasi. Data ini SIMULASI, bukan penerima nyata.
- scripts/export_dataset.py - ekspor database ke folder datasets/ (9 CSV).
- scripts/eda_rekomendasi.py - menghasilkan 7 grafik PNG + laporan/grafik/RINGKASAN.md.
- notebooks/eda_rekomendasi.ipynb - notebook Colab/Jupyter: 7 grafik + narasi temuan.

Temuan utama dari 2.257 baris skor: median skor 66,1; 36,2% melewati ambang 75;
IPK paling menentukan (r = 0,82); selisih 15,8 poin antara IPK yang memenuhi syarat
dan yang tidak; katalog didominasi Indonesia (32%).

### Profil fleksibel: siswa SMA dan jenjang tujuan

Sebelumnya profil hanya cocok untuk mahasiswa aktif (wajib kampus, semester, IPK),
sehingga siswa SMA tidak bisa memakai aplikasi dan agen kampus menyarankan jenjang
yang justru sedang dijalani mahasiswa.

Sekarang profil memisahkan **status** dan **jenjang tujuan**:

| Field | Arti |
|---|---|
| student_status | siswa_sma / mahasiswa / lulusan / profesional |
| degree | jenjang saat ini (atau terakhir) |
| target_degree | jenjang yang DICARI (kosong = otomatis) |
| grade_average | rata-rata rapor 0-100, dipakai siswa SMA sebagai pengganti IPK |

Aturan yang dipakai:

- Siswa SMA otomatis mencari **S1**; IPK setara dihitung dari rapor (rapor/25).
- Mahasiswa memakai degree saat ini bila target_degree kosong.
- Agen beasiswa menilai jenjang dari 	arget_degree, bukan jenjang saat ini, jadi
  mahasiswa S1 yang mencari S2 tidak lagi dinilai cocok untuk beasiswa S1.
- Agen kampus menyaring prodi sesuai jenjang tujuan; bila katalog belum punya
  jenjang itu, ia menjawab jujur dan menawarkan pencarian internet.
- Rencana pengembangan siswa SMA berisi persiapan masuk kampus (tryout, olimpiade,
  portofolio, bahasa), bukan saran gaya mahasiswa.
- Salah ketik jurusan (mis. "akutansi") ditebak dengan kemiripan kata dan
  dilaporkan lewat catatan.

### Agen kampus menelusuri internet (Tavily)

Katalog kampus tetap dikurasi, tetapi bila data belum ada, agen dapat mencarinya:

    query -> Tavily (menemukan URL) -> unduh halaman -> LLM ekstrak JSON
          -> kode validasi -> kandidat (pending) -> disetujui pengguna -> katalog

- Data yang diekstrak: profil kampus, persyaratan masuk, daftar program studi,
  kurikulum/mata kuliah, kompetensi, dan prospek karier.
- Hop kedua: bila halaman yang terbaca hanya halaman pendaftaran, agen mencari
  halaman kurikulum prodi di domain yang sama.
- Validasi kode: nama kampus minimal 3 huruf, minimal 1 prodi, jenjang harus
  S1/S2/S3, mata kuliah maksimal 20 per prodi, karier maksimal 6.
- Persetujuan: kandidat masuk katalog hanya lewat tombol Setujui. Penambahan
  memakai upsert_university sehingga kampus/prodi lain tidak tersentuh.
- Endpoint: POST /api/campus/search, GET /api/campus/candidates,
  POST /api/campus/candidates/{id}/approve|reject.
- Batasan jujur: hasil bergantung pada halaman yang ditemukan Tavily. Nama kampus
  bisa tidak persis (mis. halaman program tertentu), dan kurikulum bisa kosong
  bila tidak ada halaman kurikulum yang bisa dibuka.

## 10. Batasan & rencana

- Katalog beasiswa & kampus **terkurasi manual** dari situs resmi (bukan scraping),
  jadi tidak otomatis mengikuti perubahan. Struktur siap bila nanti ingin menambah
  pengambil data otomatis.
- Bobot scoring bersifat tetap dan terdokumentasi; belum ada pembelajaran dari data
  historis penerima beasiswa.
- Sesi percakapan disimpan di memori proses (hilang saat restart).
- Pengecekan otomatis bergantung pada struktur halaman penyedia. Bila halaman
  berubah drastis atau memakai JavaScript berat, ekstraksi bisa kosong. Karena
  itu hasilnya selalu kandidat yang harus disetujui, bukan langsung masuk katalog.
- Belum ada autentikasi multi-user; satu profil aktif per instance.
