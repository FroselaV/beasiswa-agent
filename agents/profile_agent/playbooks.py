"""Playbook pengembangan untuk SEMUA jurusan.

`FIELD_PLAYBOOK` di tools.py hanya mencakup jurusan populer. Modul ini menambah
dua lapis cadangan supaya jurusan apa pun tetap mendapat saran:

    1. playbook spesifik jurusan (FIELD_PLAYBOOK)
    2. playbook per RUMPUN ilmu (kesehatan, teknik, ekonomi, ...)
    3. playbook UMUM

Ditambah `pelengkap_rencana()` yang menjamin minimal 3 saran, sekalipun
mahasiswa sudah punya prestasi, organisasi, dan skor bahasa yang baik.
"""

from __future__ import annotations

from typing import Any

from shared.schemas import StudentProfile
from shared.utils import normalize

#: Kata kunci untuk menebak rumpun ilmu dari nama jurusan.
RUMPUN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "komputer": (
        "informatika", "sistem informasi", "ilmu komputer", "teknologi informasi",
        "sains data", "data science", "kecerdasan artifisial", "kecerdasan buatan",
        "keamanan siber", "rekayasa perangkat lunak", "manajemen informatika",
    ),
    "kesehatan": (
        "kedokteran", "keperawatan", "kebidanan", "farmasi", "gizi", "kesehatan",
        "fisioterapi", "kedokteran gigi", "analis kesehatan", "radiologi",
        "terapi okupasi", "kesehatan masyarakat", "biomedis", "dokter gigi",
        "dokter", "gigi", "perawat", "bidan", "apoteker", "radiografer",
    ),
    "teknik": (
        "teknik", "mesin", "elektro", "sipil", "arsitektur", "industri", "kimia",
        "pertambangan", "geologi", "perkapalan", "lingkungan", "material",
        "elektronika", "mekatronika", "otomasi",
    ),
    "ekonomi": (
        "manajemen", "akuntansi", "ekonomi", "bisnis", "kewirausahaan",
        "perpajakan", "keuangan", "administrasi niaga", "logistik", "pemasaran",
    ),
    "hukum": ("hukum", "kenotariatan", "ilmu hukum", "kriminologi"),
    "sosial": (
        "sosial", "politik", "hubungan internasional", "komunikasi",
        "administrasi publik", "sosiologi", "antropologi", "psikologi",
        "kesejahteraan", "pembangunan",
    ),
    "humaniora": (
        "sastra", "bahasa", "sejarah", "filsafat", "arkeologi", "seni",
        "desain", "musik", "film", "teater", "perhotelan", "pariwisata",
    ),
    "pendidikan": ("pendidikan", "pgsd", "paud", "keguruan", "bimbingan", "tadris"),
    "sains": (
        "matematika", "fisika", "kimia", "biologi", "statistika", "astronomi",
        "geofisika", "mikrobiologi", "bioteknologi", "aktuaria",
    ),
    "pertanian": (
        "pertanian", "agribisnis", "agroteknologi", "peternakan", "kehutanan",
        "kelautan", "perikanan", "pangan", "teknologi pangan", "agroekoteknologi",
    ),
}

#: Playbook per rumpun: keterampilan khas, jenis prestasi, dan rencana konkret.
RUMPUN_PLAYBOOK: dict[str, dict[str, Any]] = {
    "komputer": {
        "skills": ["Python", "SQL", "Git", "Struktur data", "Cloud dasar"],
        "prestasi": "hackathon, kompetisi pemrograman, atau proyek open source",
        "development": [
            ("Bangun 2 portofolio proyek dan publikasikan di GitHub",
             "aktivitas", "Portofolio lebih meyakinkan daripada nilai mata kuliah", "tinggi"),
            ("Sertifikasi dasar bidang teknologi (cloud/data/keamanan)",
             "sertifikasi", "Menambah bukti kompetensi teknis", "sedang"),
            ("Ikut hackathon atau kompetisi pemrograman",
             "aktivitas", "Menambah komponen prestasi pada skor beasiswa", "sedang"),
        ],
    },
    "kesehatan": {
        "skills": ["Anatomi dasar", "Komunikasi pasien", "Metodologi penelitian", "Etika profesi"],
        "prestasi": "kompetisi ilmiah kesehatan, PKM, atau publikasi riset",
        "development": [
            ("Ikut kegiatan pengabdian/penyuluhan kesehatan masyarakat",
             "aktivitas", "Pengalaman lapangan wajib bagi lulusan kesehatan", "tinggi"),
            ("Pelatihan bantuan hidup dasar (BHD) / pertolongan pertama bersertifikat",
             "sertifikasi", "Keterampilan dasar yang diminta di semua fasilitas kesehatan", "tinggi"),
            ("Bantu penelitian dosen atau tulis artikel ilmiah",
             "aktivitas", "Menambah pengalaman riset untuk beasiswa S2", "sedang"),
        ],
    },
    "teknik": {
        "skills": ["Perangkat desain teknik", "Manajemen proyek", "Analisis teknis", "K3"],
        "prestasi": "lomba perancangan, kompetisi simulasi, atau proyek prototipe",
        "development": [
            ("Ikut proyek atau magang di industri sesuai bidang",
             "aktivitas", "Pengalaman proyek nyata membedakan lulusan teknik", "tinggi"),
            ("Sertifikasi perangkat lunak desain/analisis yang dipakai industri",
             "sertifikasi", "Keterampilan langsung pakai di dunia kerja", "tinggi"),
            ("Ikut lomba perancangan atau kompetisi simulasi tingkat nasional",
             "aktivitas", "Menambah prestasi teknis yang terukur", "sedang"),
        ],
    },
    "ekonomi": {
        "skills": ["Analisis keuangan", "Excel lanjutan", "Riset pasar", "Negosiasi"],
        "prestasi": "business case competition atau lomba riset pasar",
        "development": [
            ("Magang di bidang keuangan/pemasaran/operasi",
             "aktivitas", "Memperjelas arah karier dan memperkuat esai", "tinggi"),
            ("Sertifikasi keterampilan kuantitatif (Excel lanjutan, SQL dasar)",
             "sertifikasi", "Dasar analisis yang dicari perusahaan", "tinggi"),
            ("Ikut business case competition",
             "aktivitas", "Melatih analisis strategis sekaligus menambah prestasi", "sedang"),
        ],
    },
    "hukum": {
        "skills": ["Legal drafting", "Legal research", "Analisis putusan", "Bahasa Inggris hukum"],
        "prestasi": "moot court atau lomba legal opinion",
        "development": [
            ("Magang di firma hukum, kantor advokat, atau legal department",
             "aktivitas", "Pengalaman praktik adalah nilai jual utama lulusan hukum", "tinggi"),
            ("Pelatihan legal drafting & legal opinion",
             "pelatihan", "Diminta hampir semua lowongan legal officer", "tinggi"),
            ("Ikut kompetisi moot court / peradilan semu",
             "aktivitas", "Bukti kemampuan advokasi di seleksi beasiswa", "sedang"),
        ],
    },
    "sosial": {
        "skills": ["Analisis sosial", "Metodologi penelitian", "Komunikasi publik", "Penulisan kebijakan"],
        "prestasi": "kompetisi kebijakan, riset sosial, atau debat",
        "development": [
            ("Ikut riset atau pengabdian masyarakat bersama dosen/LSM",
             "aktivitas", "Pengalaman lapangan sangat dihargai di rumpun sosial", "tinggi"),
            ("Pelatihan penulisan kebijakan/analisis data sosial",
             "pelatihan", "Membedakan lulusan sosial yang siap kerja", "sedang"),
            ("Ikut kompetisi debat atau lomba kebijakan publik",
             "aktivitas", "Menambah prestasi relevan", "sedang"),
        ],
    },
    "humaniora": {
        "skills": ["Penulisan kreatif", "Riset pustaka", "Editing", "Bahasa asing"],
        "prestasi": "lomba esai, festival seni, atau publikasi karya",
        "development": [
            ("Publikasikan karya (portofolio, blog, jurnal, atau pameran)",
             "aktivitas", "Karya nyata adalah portofolio utama lulusan humaniora", "tinggi"),
            ("Ikut lomba esai/kritik atau festival bidang seni-budaya",
             "aktivitas", "Menambah prestasi sekaligus jaringan", "sedang"),
            ("Kuasai alat produksi/publikasi digital di bidangmu",
             "kursus", "Menambah keterampilan yang dicari industri kreatif", "sedang"),
        ],
    },
    "pendidikan": {
        "skills": ["Perancangan pembelajaran", "Asesmen siswa", "Manajemen kelas", "Teknologi pendidikan"],
        "prestasi": "lomba inovasi pembelajaran atau praktik mengajar terbaik",
        "development": [
            ("Ikut program mengajar (Kampus Mengajar, les komunitas, atau asisten guru)",
             "aktivitas", "Pengalaman mengajar nyata sangat dihargai", "tinggi"),
            ("Sertifikasi pelatihan pembelajaran digital",
             "sertifikasi", "Keterampilan yang makin dibutuhkan sekolah", "sedang"),
            ("Buat media atau modul pembelajaran sebagai portofolio",
             "aktivitas", "Bukti konkret kemampuan merancang pembelajaran", "tinggi"),
        ],
    },
    "sains": {
        "skills": ["Metodologi penelitian", "Analisis statistik", "Penulisan ilmiah", "Laboratorium"],
        "prestasi": "PKM, olimpiade sains, atau publikasi jurnal",
        "development": [
            ("Bantu penelitian dosen dan tulis laporan/artikel ilmiah",
             "aktivitas", "Bekal utama melanjutkan S2 dan beasiswa riset", "tinggi"),
            ("Kursus analisis data (Python/R/SPSS)",
             "kursus", "Hampir semua penelitian sains memerlukannya", "tinggi"),
            ("Ikut PKM atau olimpiade sains tingkat nasional",
             "aktivitas", "Menambah prestasi yang diakui", "sedang"),
        ],
    },
    "pertanian": {
        "skills": ["Rantai pasok", "Analisis usaha tani", "Pemasaran", "Budidaya"],
        "prestasi": "lomba rencana bisnis pangan atau riset lapangan",
        "development": [
            ("Magang di perusahaan agribisnis, koperasi, atau dinas pertanian",
             "aktivitas", "Memahami rantai pasok dari hulu ke hilir", "tinggi"),
            ("Ikut program pemberdayaan petani/nelayan",
             "aktivitas", "Pengalaman lapangan yang khas rumpun ini", "sedang"),
            ("Ikut lomba rencana bisnis sektor pangan",
             "aktivitas", "Menambah prestasi dan portofolio kewirausahaan", "sedang"),
        ],
    },
}

#: Playbook umum, dipakai bila jurusan tidak dikenali sama sekali.
GENERIC_PLAYBOOK: dict[str, Any] = {
    "skills": ["Analisis data dasar", "Komunikasi profesional", "Penulisan laporan", "Bahasa Inggris"],
    "prestasi": "kompetisi atau proyek nyata di bidangmu",
    "development": [
        ("Bangun 2 karya/proyek nyata di bidangmu dan dokumentasikan",
         "aktivitas", "Portofolio membedakan pelamar di semua bidang", "tinggi"),
        ("Ambil satu sertifikasi profesional yang diakui di bidangmu",
         "sertifikasi", "Bukti kompetensi yang mudah diverifikasi", "sedang"),
        ("Ikut komunitas profesional atau organisasi bidang",
         "aktivitas", "Membuka akses informasi beasiswa dan lowongan", "sedang"),
    ],
}


#: Rumpun yang menang saat namanya tercampur, mis. "Pendidikan Dokter Gigi"
#: mengandung kata "pendidikan" tetapi jelas rumpun kesehatan.
RUMPUN_PRIORITAS: tuple[str, ...] = ("kesehatan",)


def klasifikasi_rumpun(major: str | None) -> str | None:
    """Tebak rumpun ilmu dari nama jurusan.

    Aturan: rumpun prioritas (kesehatan) menang lebih dulu, lalu kata kunci
    TERPANJANG yang cocok. Ini mencegah "Pendidikan Dokter Gigi" jatuh ke
    rumpun pendidikan hanya karena memuat kata "pendidikan".
    """
    bidang = normalize(major)
    if not bidang:
        return None

    for rumpun in RUMPUN_PRIORITAS:
        if any(kunci in bidang for kunci in RUMPUN_KEYWORDS.get(rumpun, ())):
            return rumpun

    terbaik: tuple[int, str] | None = None
    for rumpun, kata_kunci in RUMPUN_KEYWORDS.items():
        for kunci in kata_kunci:
            if kunci in bidang and (terbaik is None or len(kunci) > terbaik[0]):
                terbaik = (len(kunci), rumpun)
    return terbaik[1] if terbaik else None


def selesaikan_playbook(major: str | None, field_playbook: dict[str, Any]) -> dict[str, Any]:
    """Playbook untuk jurusan apa pun: spesifik -> rumpun -> umum."""
    bidang = normalize(major)
    if bidang:
        # Kunci terpanjang lebih dulu supaya "hukum internasional" menang
        # atas "hukum".
        for kunci in sorted(field_playbook, key=len, reverse=True):
            if kunci in bidang:
                return field_playbook[kunci]

        rumpun = klasifikasi_rumpun(major)
        if rumpun and rumpun in RUMPUN_PLAYBOOK:
            return RUMPUN_PLAYBOOK[rumpun]

    return GENERIC_PLAYBOOK


def pelengkap_rencana(profil: StudentProfile) -> list[tuple[str, str, str, str]]:
    """Saran cadangan agar rencana tidak pernah kosong.

    Urutannya disesuaikan dengan kondisi profil supaya tidak terasa template:
    portofolio -> sertifikasi -> komunitas -> bahasa -> prestasi.
    """
    bidang = profil.major or "bidang studi"
    kandidat: list[tuple[str, str, str, str]] = []

    if profil.skills:
        keterampilan = ", ".join(skill.name for skill in profil.skills[:2])
        kandidat.append(
            (
                f"Buat proyek/karya nyata yang memakai {keterampilan}",
                "aktivitas",
                "Mengubah keterampilan yang sudah dimiliki menjadi bukti kerja",
                "tinggi",
            )
        )
    else:
        kandidat.append(
            (
                f"Pilih satu keterampilan inti di {bidang} lalu kuasai sampai tingkat mahir",
                "kursus",
                "Kedalaman satu keterampilan lebih meyakinkan daripada banyak yang dangkal",
                "tinggi",
            )
        )

    kandidat.append(
        (
            f"Ambil satu sertifikasi profesional yang diakui di {bidang}",
            "sertifikasi",
            "Sertifikasi mudah diverifikasi penyedia beasiswa",
            "sedang",
        )
    )

    if any(item.kind == "organisasi" for item in profil.experiences):
        kandidat.append(
            (
                "Ambil peran kepemimpinan atau koordinator di organisasi/komunitas",
                "aktivitas",
                "Naik dari anggota ke pengurus menambah bobot kepemimpinan",
                "sedang",
            )
        )
    else:
        kandidat.append(
            (
                "Ikut komunitas profesional atau organisasi di bidangmu",
                "aktivitas",
                "Membuka akses informasi beasiswa, lomba, dan lowongan",
                "sedang",
            )
        )

    if not profil.experiences or not any(
        item.kind == "prestasi" for item in profil.experiences
    ):
        kandidat.append(
            (
                f"Ikut satu kompetisi tingkat nasional di {bidang}",
                "aktivitas",
                "Prestasi menaikkan skor kesiapan beasiswa secara signifikan",
                "tinggi",
            )
        )

    kandidat.append(
        (
            "Tingkatkan kemampuan bahasa Inggris ke level akademik (IELTS/TOEFL)",
            "sertifikasi",
            "Syarat hampir semua beasiswa luar negeri",
            "rendah",
        )
    )

    return kandidat


# ═══════════════════════════════════════════════════════════════════
# Playbook MINAT (field_interest)
#
# Jurusan menjawab "kamu kuliah di mana", minat menjawab "kamu mau jadi apa".
# Dua mahasiswa hukum bisa punya rencana berbeda total: satu ke video making,
# satu ke data intelligence. Karena itu minat punya playbook sendiri.
# ═══════════════════════════════════════════════════════════════════
MINAT_PLAYBOOK: dict[str, dict[str, Any]] = {
    "video": {
        "kata": (
            "video", "videografi", "editing", "editor video", "film", "sinematografi",
            "konten", "content", "youtube", "reels", "tiktok", "multimedia", "motion",
        ),
        "development": [
            (
                "Kuasai perangkat editing video (Premiere Pro, DaVinci Resolve, atau CapCut)",
                "kursus",
                "Keterampilan produksi adalah syarat utama pekerjaan video",
                "tinggi",
            ),
            (
                "Bangun portofolio 5 karya video: reel, iklan pendek, atau dokumenter mini",
                "aktivitas",
                "Portofolio karya lebih menentukan daripada sertifikat",
                "tinggi",
            ),
            (
                "Ikut kompetisi film pendek atau lomba konten kreatif",
                "aktivitas",
                "Menambah komponen prestasi pada skor beasiswa",
                "sedang",
            ),
            (
                "Ambil sertifikasi editing (mis. Adobe Certified Professional)",
                "sertifikasi",
                "Bukti kompetensi formal untuk klien dan pemberi kerja",
                "sedang",
            ),
        ],
    },
    "data": {
        "kata": (
            "data", "analis", "analitik", "analytics", "intelligence", "business intelligence",
            "machine learning", "kecerdasan buatan", "artificial intelligence", "ai", "statistik",
            "statistika", "sql", "visualisasi",
        ),
        "development": [
            (
                "Kuasai Python/R dan SQL untuk mengolah data",
                "kursus",
                "Dua alat ini standar minimum profesi data",
                "tinggi",
            ),
            (
                "Bangun 2 portofolio analisis data (dashboard + laporan insight)",
                "aktivitas",
                "Portofolio menunjukkan kemampuan berpikir, bukan hanya alat",
                "tinggi",
            ),
            (
                "Ambil sertifikasi data analyst yang diakui industri",
                "sertifikasi",
                "Sertifikasi mempercepat verifikasi kemampuan oleh perekrut",
                "sedang",
            ),
            (
                "Ikut kompetisi data science atau hackathon analitik",
                "aktivitas",
                "Menambah prestasi dan pengalaman kerja tim",
                "sedang",
            ),
        ],
    },
    "desain": {
        "kata": (
            "desain", "design", "ui", "ux", "grafis", "graphic", "ilustrasi", "visual",
            "branding", "figma", "produk digital", "fotografi",
        ),
        "development": [
            (
                "Kuasai Figma dan dasar UI/UX (riset pengguna, wireframe, prototipe)",
                "kursus",
                "Standar industri desain produk digital",
                "tinggi",
            ),
            (
                "Susun portofolio desain 4-6 studi kasus lengkap dengan prosesnya",
                "aktivitas",
                "Perekrut desain menilai proses berpikir, bukan hanya hasil akhir",
                "tinggi",
            ),
            (
                "Ikut kompetisi desain atau kolaborasi proyek nyata dengan UMKM",
                "aktivitas",
                "Pengalaman klien nyata memperkuat portofolio",
                "sedang",
            ),
        ],
    },
    "menulis": {
        "kata": (
            "menulis", "penulisan", "writer", "konten tulisan", "jurnalistik", "esai",
            "copywriting", "sastra", "blog",
        ),
        "development": [
            (
                "Publikasikan tulisan secara rutin (blog, media kampus, atau platform menulis)",
                "aktivitas",
                "Konsistensi publikasi adalah bukti utama kemampuan menulis",
                "tinggi",
            ),
            (
                "Ambil kursus penulisan kreatif atau copywriting bersertifikat",
                "kursus",
                "Memperkuat teknik dan kosakata profesional",
                "sedang",
            ),
            (
                "Ikut lomba esai atau magang di media",
                "aktivitas",
                "Menambah prestasi sekaligus jejaring",
                "sedang",
            ),
        ],
    },
    "marketing": {
        "kata": (
            "marketing", "pemasaran", "digital marketing", "sosial media", "social media",
            "brand", "iklan", "ads", "seo", "bisnis digital", "e-commerce",
        ),
        "development": [
            (
                "Kuasai dasar digital marketing: SEO, iklan berbayar, dan analitik",
                "kursus",
                "Keterampilan yang langsung dipakai di pekerjaan",
                "tinggi",
            ),
            (
                "Jalankan satu kampanye nyata dan laporkan hasilnya (metrik)",
                "aktivitas",
                "Bukti dampak lebih kuat daripada teori",
                "tinggi",
            ),
            (
                "Ambil sertifikasi (mis. Google Digital Marketing)",
                "sertifikasi",
                "Diakui industri dan mudah diverifikasi",
                "sedang",
            ),
        ],
    },
    "cyber": {
        "kata": (
            "cyber", "keamanan", "security", "siber", "hacking", "pentest", "forensik",
            "jaringan", "network",
        ),
        "development": [
            (
                "Kuasai dasar jaringan dan sistem operasi (Linux, TCP/IP)",
                "kursus",
                "Fondasi wajib sebelum masuk keamanan siber",
                "tinggi",
            ),
            (
                "Latihan di platform CTF dan tulis write-up tiap soal yang selesai",
                "aktivitas",
                "Write-up adalah portofolio yang diakui komunitas",
                "tinggi",
            ),
            (
                "Ambil sertifikasi dasar (mis. CompTIA Security+ atau eJPT)",
                "sertifikasi",
                "Sertifikasi membuka pintu magang keamanan",
                "sedang",
            ),
        ],
    },
    "bahasa": {
        "kata": (
            "bahasa", "language", "inggris", "jepang", "korea", "mandarin", "arab",
            "penerjemahan", "translation", "linguistik",
        ),
        "development": [
            (
                "Ikut tes kemampuan bahasa resmi (IELTS/TOEFL/JLPT/HSK) dan capai target skor",
                "sertifikasi",
                "Skor resmi adalah bukti yang diminta beasiswa",
                "tinggi",
            ),
            (
                "Latih kemampuan berbicara lewat komunitas atau tandem language",
                "aktivitas",
                "Kemampuan aktif lebih sulit dibangun daripada kemampuan pasif",
                "sedang",
            ),
        ],
    },
}

#: Kata yang menandakan minat pada bidang umum di luar daftar di atas.
MINAT_UMUM_POLA = (
    "{minat}",
    "kursus {minat}",
    "portofolio {minat}",
)


def rencana_untuk_minat(
    minat: list[str] | str | None, batas_per_minat: int = 2
) -> list[tuple[str, str, str, str]]:
    """Saran pengembangan sesuai MINAT user.

    Mengembalikan tuple (aktivitas, jenis, alasan, prioritas). Minat yang belum
    dikenali tetap mendapat saran generik yang menyebut minatnya, jadi hasilnya
    tidak pernah kosong dan tetap berubah saat minat diganti.
    """
    daftar = [minat] if isinstance(minat, str) else list(minat or [])
    hasil: list[tuple[str, str, str, str]] = []

    for item in daftar:
        bersih = normalize(item)
        if not bersih:
            continue

        isi: dict[str, Any] | None = None
        for playbook in MINAT_PLAYBOOK.values():
            if any(kata in bersih for kata in playbook["kata"]):
                isi = playbook
                break

        if isi is not None:
            for aktivitas, jenis, alasan, prioritas in isi["development"][:batas_per_minat]:
                hasil.append(
                    (
                        aktivitas,
                        jenis,
                        f"{alasan} (sesuai minat {item})",
                        prioritas,
                    )
                )
            continue

        # Minat belum dikenali: tetap beri saran spesifik ke minat tersebut.
        hasil.extend(
            [
                (
                    f"Ambil kursus {item} yang bersertifikat",
                    "kursus",
                    f"Memperkuat minat {item} dengan pembelajaran terstruktur",
                    "tinggi",
                ),
                (
                    f"Bangun portofolio 3 karya di bidang {item}",
                    "aktivitas",
                    f"Minat {item} perlu dibuktikan lewat karya, bukan hanya pernyataan",
                    "tinggi",
                ),
            ]
        )

    return hasil
