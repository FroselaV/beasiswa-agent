"""Tool Agent 1 — Profil & Pengembangan Mahasiswa.

Semua analisis dihitung dengan **aturan yang bisa dijelaskan** (bukan kotak
hitam), lalu opsional dirapikan oleh LLM. Ini penting agar rekomendasi bisa
dipertanggungjawabkan saat sidang.
"""

from __future__ import annotations

import re
from typing import Any

from agents.profile_agent.resources import (
    cari_sumber_pengembangan,
    sumber_tersimpan,
)
from backend.db import repositories as repo
from shared.constants import ACHIEVEMENT_POINTS
from shared.exceptions import NotFoundError, ValidationProblem
from shared.schemas import (
    DevelopmentItem,
    Experience,
    ProfileAnalysis,
    Skill,
    StudentProfile,
)
from shared.tools import Tool, ToolCall, object_schema
from shared.utils import batas_diminta, estimasi_ielts, kata_pencarian, normalize

_PESAN_TERKUNCI = (
    "Profil sudah dikunci. Untuk mengubah negara tujuan, minat, jenjang, "
    "keterampilan, atau pengalaman, pakai tombol **Ajukan perubahan** di dasbor "
    "profil (ada aturan dan konfirmasi)."
)
_JENIS_PENGALAMAN_VALID = frozenset(
    {"organisasi", "prestasi", "kegiatan", "kerja", "lainnya"}
)
_LEVEL_PRESTASI_VALID = frozenset(
    {"lokal", "wilayah", "nasional", "internasional", "lainnya"}
)

#: "Playbook" per bidang studi: keterampilan khas, jenis prestasi yang dihargai,
#: dan rencana pengembangan yang benar-benar relevan dengan jurusan. Inilah yang
#: membuat saran terasa nyambung, bukan generik seperti "ikuti kursus".
FIELD_PLAYBOOK: dict[str, dict[str, Any]] = {
    "hukum": {
        "skills": ["Legal drafting", "Legal research", "Analisis putusan", "Bahasa Inggris hukum"],
        "prestasi": "kompetisi moot court / peradilan semu atau lomba legal opinion",
        "development": [
            ("Magang di firma hukum, kantor advokat, atau legal department perusahaan",
             "aktivitas", "Pengalaman praktik adalah nilai jual utama lulusan hukum", "tinggi"),
            ("Pelatihan legal drafting & legal opinion",
             "pelatihan", "Keterampilan yang diminta hampir semua lowongan legal officer", "tinggi"),
            ("Ikut kompetisi moot court / peradilan semu tingkat nasional",
             "aktivitas", "Bukti kemampuan advokasi yang dihargai di seleksi beasiswa", "sedang"),
            ("Sertifikasi PKPA (Pendidikan Khusus Profesi Advokat) setelah lulus",
             "sertifikasi", "Syarat menjadi advokat; menandakan jalur karier yang jelas", "rendah"),
        ],
    },
    "informatika": {
        "skills": ["Python", "SQL", "Git", "Struktur data", "Cloud dasar"],
        "prestasi": "hackathon, kompetisi pemrograman, atau proyek open source",
        "development": [
            ("Bangun 2 portofolio proyek nyata dan publikasikan di GitHub",
             "aktivitas", "Portofolio lebih meyakinkan daripada nilai mata kuliah", "tinggi"),
            ("Sertifikasi cloud dasar (AWS/Azure/GCP fundamental)",
             "sertifikasi", "Diminta di banyak magang dan beasiswa teknologi", "sedang"),
            ("Ikut hackathon atau kompetisi pemrograman tingkat nasional",
             "aktivitas", "Menambah komponen prestasi pada skor beasiswa", "sedang"),
        ],
    },
    "sistem informasi": {
        "skills": ["SQL", "Analisis proses bisnis", "Visualisasi data", "Manajemen proyek"],
        "prestasi": "kompetisi analitik data atau business case competition",
        "development": [
            ("Kuasai satu alat BI (Tableau/Power BI/Looker Studio) dan buat 2 dashboard",
             "kursus", "Kompetensi inti sistem informasi yang mudah dibuktikan", "tinggi"),
            ("Ikut proyek nyata: magang business analyst atau analisis data untuk UMKM",
             "aktivitas", "Pengalaman lapangan menutup gap 'belum pernah kerja'", "tinggi"),
            ("Sertifikasi manajemen proyek dasar (CAPM/Google Project Management)",
             "sertifikasi", "Menambah kredibilitas untuk peran analis/project", "sedang"),
        ],
    },
    "ilmu komputer": {
        "skills": ["Python", "Algoritma", "Machine learning", "Basis data"],
        "prestasi": "kompetisi data science atau riset yang dipublikasikan",
        "development": [
            ("Ikut kompetisi data science (Kaggle/ICPC tingkat nasional)",
             "aktivitas", "Sinyal kuat untuk beasiswa riset dan teknologi", "tinggi"),
            ("Ambil satu spesialisasi (ML/keamanan/cloud) dan buat proyek akhir yang dipamerkan",
             "kursus", "Menunjukkan kedalaman, bukan hanya luas", "sedang"),
        ],
    },
    "manajemen": {
        "skills": ["Analisis keuangan", "Excel lanjutan", "Riset pasar", "Negosiasi"],
        "prestasi": "business case competition atau lomba riset pasar",
        "development": [
            ("Sertifikasi analisis data/keuangan (Excel lanjutan, SQL dasar)",
             "sertifikasi", "Dasar kuantitatif yang dicari perusahaan", "tinggi"),
            ("Ikut business case competition tingkat nasional",
             "aktivitas", "Melatih analisis strategis sekaligus menambah prestasi", "sedang"),
            ("Magang di bidang pemasaran, keuangan, atau operasi",
             "aktivitas", "Memperjelas arah karier dan memperkuat esai beasiswa", "tinggi"),
        ],
    },
    "akuntansi": {
        "skills": ["Akuntansi keuangan", "Perpajakan", "Excel lanjutan", "Audit dasar"],
        "prestasi": "lomba akuntansi atau sertifikasi Excel/perpajakan",
        "development": [
            ("Kursus perpajakan praktis (Brevet A/B) dan Excel lanjutan",
             "kursus", "Kompetensi yang langsung dipakai di dunia kerja", "tinggi"),
            ("Magang di KAP (Kantor Akuntan Publik) atau bagian keuangan",
             "aktivitas", "Pengalaman audit/keuangan sangat diperhitungkan", "tinggi"),
            ("Ikut lomba akuntansi/audit tingkat nasional",
             "aktivitas", "Menambah prestasi dan jaringan", "sedang"),
        ],
    },
    "psikologi": {
        "skills": ["Asesmen psikologis", "Metodologi penelitian", "Statistika", "Wawancara"],
        "prestasi": "kompetisi riset psikologi atau publikasi ilmiah",
        "development": [
            ("Magang di biro psikologi/HR atau klinik sebagai asisten asesmen",
             "aktivitas", "Pengalaman administrasi tes adalah bekal wajib", "tinggi"),
            ("Kuasai analisis statistik (SPSS/JASP/R) untuk penelitian",
             "kursus", "Syarat umum beasiswa riset dan skripsi", "tinggi"),
            ("Ikut pelatihan konseling dasar atau asesmen psikometri",
             "pelatihan", "Menambah kompetensi praktis", "sedang"),
        ],
    },
    "hukum internasional": {
        "skills": ["Hukum internasional", "Legal research", "Legal drafting", "Bahasa Inggris hukum"],
        "prestasi": "moot court internasional (Jessup/Vis Moot) atau Model UN",
        "development": [
            ("Ikut moot court internasional (Jessup/Vis Moot) atau Model UN",
             "aktivitas", "Kombinasi hukum + bahasa Inggris yang paling dicari", "tinggi"),
            ("Tulis legal memorandum atau blog hukum internasional berbahasa Inggris",
             "aktivitas", "Bukti kemampuan analisis lintas bahasa", "sedang"),
            ("Pelatihan legal English dan legal drafting",
             "pelatihan", "Menutup gap bahasa khusus hukum", "tinggi"),
        ],
    },
    "teknik sipil": {
        "skills": ["AutoCAD", "Manajemen proyek", "Analisis struktur", "Estimasi biaya"],
        "prestasi": "lomba perancangan struktur atau jembatan",
        "development": [
            ("Sertifikasi perangkat desain (AutoCAD/SAP2000) dan quantity take-off",
             "sertifikasi", "Keterampilan teknis yang langsung dipakai di proyek", "tinggi"),
            ("Magang di kontraktor/konsultan atau proyek infrastruktur",
             "aktivitas", "Pengalaman lapangan membedakan lulusan", "tinggi"),
            ("Ikut lomba perancangan struktur/jembatan",
             "aktivitas", "Menambah prestasi relevan", "sedang"),
        ],
    },
    "agribisnis": {
        "skills": ["Rantai pasok", "Analisis usaha tani", "Pemasaran", "Kewirausahaan"],
        "prestasi": "lomba rencana bisnis pangan atau riset pasar",
        "development": [
            ("Magang di perusahaan agribisnis/koperasi atau dinas pertanian",
             "aktivitas", "Memahami rantai pasok dari hulu ke hilir", "tinggi"),
            ("Ikut lomba rencana bisnis (business plan) sektor pangan",
             "aktivitas", "Menambah prestasi dan portofolio kewirausahaan", "sedang"),
        ],
    },
}

#: Kebutuhan bahasa per negara tujuan -- dipakai menyusun rencana pengembangan.
LANGUAGE_BY_COUNTRY: dict[str, tuple[str, str]] = {
    "amerika serikat": ("TOEFL iBT 80+", "Beasiswa ke AS hampir selalu mensyaratkan TOEFL iBT"),
    "inggris": ("IELTS 6.5", "Beasiswa seperti Chevening mensyaratkan IELTS 6.5"),
    "australia": ("IELTS 6.5", "Australia Awards mensyaratkan IELTS 6.5"),
    "kanada": ("IELTS 6.5", "Kampus dan beasiswa Kanada memakai IELTS/TOEFL"),
    "belanda": ("IELTS 6.5", "Kampus Belanda umumnya meminta IELTS 6.5"),
    "jerman": ("IELTS 6.5 atau TestDaF", "Sebagian program Jerman berbahasa Jerman"),
    "irlandia": ("IELTS 6.5", "Kampus Irlandia meminta IELTS 6.5"),
    "finlandia": ("IELTS 6.5", "Program magister Finlandia memakai IELTS 6.5"),
    "swedia": ("IELTS 6.5", "Beasiswa Swedia meminta IELTS 6.5"),
    "jepang": ("JLPT N2 atau TOEFL iBT 80", "Beasiswa MEXT menghargai kemampuan bahasa Jepang"),
    "korea selatan": ("TOPIK 4 atau TOEFL iBT 80", "GKS memberi nilai lebih untuk TOPIK"),
    "china": ("HSK 4 atau IELTS 6.0", "CSC memakai HSK untuk program berbahasa Mandarin"),
    "turki": ("IELTS 6.0 atau TÖMER", "Türkiye Bursları menyediakan kursus bahasa Turki"),
    "singapura": ("IELTS 6.5", "SINGA mensyaratkan IELTS 6.5"),
    "brunei darussalam": ("IELTS 6.0", "Beasiswa Brunei meminta IELTS 6.0"),
    "luar negeri": ("IELTS 6.5 / TOEFL iBT 80", "Beasiswa luar negeri umumnya memerlukan skor bahasa"),
    "uni eropa": ("IELTS 6.5", "Erasmus Mundus meminta IELTS 6.5"),
    "indonesia": ("TOEFL ITP 500", "Beasiswa dalam negeri sering memakai TOEFL ITP"),
}

#: Keterampilan lintas bidang yang hampir selalu berguna untuk beasiswa.
GENERAL_SKILLS: list[str] = [
    "Penulisan esai akademik",
    "Public speaking",
    "Manajemen waktu",
]


def playbook_untuk(major: str | None) -> dict[str, Any]:
    """Playbook jurusan apa pun: spesifik -> rumpun -> umum."""
    from agents.profile_agent.playbooks import selesaikan_playbook

    return selesaikan_playbook(major, FIELD_PLAYBOOK)


def _rencana_minat(
    minat: list[str] | None,
) -> list[tuple[str, str, str, str]]:
    """Saran pengembangan sesuai MINAT (field_interest), bukan jurusan."""
    from agents.profile_agent.playbooks import rencana_untuk_minat

    return rencana_untuk_minat(minat)


def _profil(student_id: str | None = None) -> StudentProfile:
    profil = repo.get_student(student_id)
    if profil is None:
        raise NotFoundError(
            "Profil mahasiswa belum ada. Isi dulu di tab Profil (atau minta saya "
            "mengubahnya, mis. 'ubah IPK saya ke 3.6' atau 'ubah jurusan ke Sistem Informasi')."
        )
    return profil


def _ringkas(profil: StudentProfile) -> dict[str, Any]:
    return {
        "student_id": profil.id,
        "name": profil.name,
        "university": profil.university,
        "major": profil.major,
        "degree": profil.degree,
        "semester": profil.semester,
        "gpa": profil.gpa,
        "destination_country": profil.destination_country,
        "destination_countries": profil.destination_countries,
        "field_interest": profil.field_interest,
        "english_score": profil.english_score,
        "jumlah_pengalaman": len(profil.experiences),
        "jumlah_skill": len(profil.skills),
        "profile": profil.model_dump(),
    }


def _to_skor_inggris(itp: int | None) -> float | None:
    return estimasi_ielts(itp)


def _prestasi_terbaik(profil: StudentProfile) -> tuple[str | None, int]:
    """Kembalikan (level, poin) prestasi tertinggi."""
    level_terbaik: str | None = None
    poin = 0
    for item in profil.experiences:
        if item.kind != "prestasi":
            continue
        level = normalize(item.level or "lainnya")
        nilai = ACHIEVEMENT_POINTS.get(level, ACHIEVEMENT_POINTS["lainnya"])
        if nilai > poin:
            poin = nilai
            level_terbaik = level
    return level_terbaik, poin


def hitung_readiness(profil: StudentProfile) -> tuple[float, dict[str, float]]:
    """Skor kesiapan 0-100 beserta rinciannya (semua komponen transparan)."""
    komponen: dict[str, float] = {}

    komponen["gpa"] = min(100.0, profil.gpa_efektif / 4.0 * 100.0)

    _, poin_prestasi = _prestasi_terbaik(profil)
    komponen["prestasi"] = float(poin_prestasi)

    total_level_skill = sum(skill.level for skill in profil.skills)
    komponen["keterampilan"] = min(100.0, total_level_skill * 8.0)

    ielts = _to_skor_inggris(profil.english_score)
    komponen["bahasa"] = (
        0.0 if ielts is None else min(100.0, (ielts - 4.0) / 5.0 * 100.0)
    )

    jumlah_organisasi = sum(
        1 for item in profil.experiences if item.kind == "organisasi"
    )
    komponen["organisasi"] = min(100.0, jumlah_organisasi * 40.0)

    bobot = {
        "gpa": 0.35,
        "prestasi": 0.25,
        "keterampilan": 0.20,
        "bahasa": 0.10,
        "organisasi": 0.10,
    }
    total = sum(komponen[kunci] * bobot[kunci] for kunci in bobot)
    return total, komponen


def _skor_kesiapan(profil: StudentProfile) -> tuple[float, dict[str, float]]:
    total, komponen = hitung_readiness(profil)
    bulat = round(total, 1)
    return bulat, {kunci: round(nilai, 1) for kunci, nilai in komponen.items()}


def _identifikasi(profil: StudentProfile) -> tuple[list[str], list[str], list[str]]:
    """Kekuatan, kelemahan, dan celah keterampilan (berbasis aturan)."""
    kuat: list[str] = []
    lemah: list[str] = []
    celah: list[str] = []

    nilai = profil.gpa_efektif
    sebutan = (
        f"rata-rata rapor {profil.grade_average:.0f} (setara IPK {nilai:.2f})"
        if profil.student_status == "siswa_sma" and profil.grade_average
        else f"IPK {nilai:.2f}"
    )
    if nilai >= 3.5:
        kuat.append(f"{sebutan} kuat — di atas syarat sebagian besar beasiswa")
    elif nilai >= 3.0:
        kuat.append(f"{sebutan} memenuhi syarat minimal beasiswa umum")
    else:
        lemah.append(
            f"{sebutan} di bawah 3.00 — menutup beasiswa seperti "
            "Beasiswa Unggulan, LPDP, dan Tanoto"
        )

    level, poin = _prestasi_terbaik(profil)
    if level and poin >= 60:
        kuat.append(f"Ada prestasi tingkat {level} — nilai tambah besar pada seleksi")
    elif level:
        kuat.append(
            f"Ada prestasi tingkat {level} — sebaiknya ditingkatkan ke tingkat lebih tinggi"
        )
    else:
        lemah.append(
            "Belum ada prestasi tercatat — banyak beasiswa memberi bobot besar di sini"
        )

    if len(profil.skills) >= 3:
        kuat.append(f"Portofolio keterampilan beragam ({len(profil.skills)} keterampilan)")
    elif profil.skills:
        lemah.append(
            "Keterampilan masih sedikit — tambah minimal 3 yang relevan dengan bidang"
        )
    else:
        lemah.append("Belum ada keterampilan yang tercatat")

    ielts = _to_skor_inggris(profil.english_score)
    if ielts is None:
        lemah.append(
            "Belum ada skor bahasa Inggris (IELTS/TOEFL) — syarat wajib beasiswa luar negeri"
        )
    elif ielts >= 6.5:
        kuat.append(f"Kemampuan bahasa Inggris setara IELTS {ielts:.1f}")
    else:
        lemah.append(
            f"Kemampuan bahasa Inggris setara IELTS {ielts:.1f} — perlu naik ke 6.5"
        )

    if any(item.kind == "organisasi" for item in profil.experiences):
        jumlah = sum(1 for item in profil.experiences if item.kind == "organisasi")
        kuat.append(
            f"Aktif berorganisasi ({jumlah} pengalaman) — penting untuk esai kepemimpinan"
        )
    else:
        lemah.append(
            "Belum ada pengalaman organisasi — sering diminta di esai beasiswa"
        )

    playbook = playbook_untuk(profil.major)
    saran_bidang: list[str] = list(playbook.get("skills") or [])

    dimiliki = {normalize(skill.name) for skill in profil.skills}
    gabungan_dimiliki = " ".join(dimiliki)
    for saran in saran_bidang:
        kata_saran = normalize(saran).split()
        sudah_ada = normalize(saran) in dimiliki or (
            bool(kata_saran) and kata_saran[0] in gabungan_dimiliki
        )
        if not sudah_ada:
            celah.append(saran)

    for umum in GENERAL_SKILLS:
        kata_kunci = normalize(umum).split()
        if not kata_kunci:
            continue
        if kata_kunci[0] not in gabungan_dimiliki and umum not in celah:
            celah.append(umum)

    for minat in profil.field_interest:
        kata_minat = kata_pencarian(minat)
        if not kata_minat:
            continue

        pendukung = [
            skill.name
            for skill in profil.skills
            if set(kata_minat) & set(kata_pencarian(skill.name))
        ]
        if pendukung:
            kuat.append(
                f"Keterampilan {', '.join(pendukung[:2])} mendukung minat {minat}"
            )
            continue

        catatan = f"Belum ada keterampilan yang mendukung minat {minat}"
        if catatan not in celah:
            celah.append(catatan)

    return kuat, lemah, celah[:8]


def _rencana_sma(
    profil: StudentProfile, celah: list[str]
) -> list[DevelopmentItem]:
    """Rencana pengembangan untuk siswa SMA/SMK: persiapan masuk kampus."""
    minat = profil.major or "bidang yang diminati"
    rencana: list[DevelopmentItem] = [
        DevelopmentItem(
            activity=f"Ikut tryout/olimpiade atau lomba bidang {minat}",
            kind="aktivitas",
            reason="Menambah nilai seleksi masuk kampus dan portofolio prestasi.",
            priority="tinggi",
            target="3-6 bulan",
        ),
        DevelopmentItem(
            activity="Susun portofolio kegiatan & prestasi sekolah",
            kind="aktivitas",
            reason="Dipakai untuk mendaftar beasiswa S1 (KIP Kuliah, beasiswa yayasan).",
            priority="tinggi",
            target="1-3 bulan",
        ),
        DevelopmentItem(
            activity="Kuasai bahasa Inggris akademik (TOEFL ITP/IELTS dasar)",
            kind="kursus",
            reason="Menjadi syarat beasiswa S1 dan kuliah di luar negeri.",
            priority="sedang" if (profil.english_score or 0) >= 500 else "tinggi",
            target="3-6 bulan",
        ),
    ]

    if (profil.grade_average or 0) < 80:
        rencana.append(
            DevelopmentItem(
                activity="Naikkan rata-rata rapor ke 80+ pada semester berikutnya",
                kind="aktivitas",
                reason="Banyak beasiswa S1 mensyaratkan rata-rata rapor minimal 80.",
                priority="tinggi",
                target="2 semester",
            )
        )

    if not any(item.kind == "prestasi" for item in profil.experiences):
        rencana.append(
            DevelopmentItem(
                activity="Ikut minimal 1 kompetisi atau kepanitiaan tingkat sekolah",
                kind="aktivitas",
                reason="Belum ada prestasi tercatat; ini bukti paling mudah dibangun.",
                priority="sedang",
                target="6 bulan",
            )
        )

    return rencana[:4] or rencana


def _rencana_pengembangan(
    profil: StudentProfile,
    celah: list[str],
    lemah: list[str],
    pemahaman: dict[str, Any] | None = None,
) -> list[DevelopmentItem]:
    """Susun rencana pengembangan dari playbook bidang + kebutuhan negara tujuan."""
    if profil.student_status == "siswa_sma":
        return _rencana_sma(profil, celah)

    rencana: list[DevelopmentItem] = []
    playbook = playbook_untuk(profil.major)

    if pemahaman and (
        pemahaman.get("aktivitas")
        or pemahaman.get("keterampilan")
        or pemahaman.get("sertifikasi")
    ):
        from agents.profile_agent.minat import rencana_dari_pemahaman

        butir_minat = rencana_dari_pemahaman(pemahaman, profil.field_interest)
    else:
        butir_minat = _rencana_minat(profil.field_interest)

    for aktivitas, jenis, alasan, prioritas in butir_minat:
        rencana.append(
            DevelopmentItem(
                activity=aktivitas,
                kind=jenis,
                reason=alasan,
                priority=prioritas,
                target="1-3 bulan" if prioritas == "tinggi" else "3-6 bulan",
            )
        )

    jumlah_minat = len(rencana)
    ielts = _to_skor_inggris(profil.english_score)
    for negara in profil.negara_tujuan:
        kunci = normalize(negara)
        info = LANGUAGE_BY_COUNTRY.get(kunci)
        if info is None:
            info = (
                LANGUAGE_BY_COUNTRY["luar negeri"] if kunci != "indonesia" else None
            )
        if info is None:
            continue

        target, alasan = info
        if kunci == "indonesia" and ielts is not None and ielts >= 5.5:
            continue
        if kunci != "indonesia" and ielts is not None and ielts >= 6.5:
            continue

        activity = (
            "Ambil tes TOEFL ITP untuk target dalam negeri"
            if kunci == "indonesia"
            else f"Siapkan {target} (kursus + tes resmi)"
        )
        rencana.append(
            DevelopmentItem(
                activity=activity,
                kind="sertifikasi",
                reason=f"Target {negara}: {alasan}",
                priority="tinggi",
                target="1-3 bulan",
            )
        )
        break

    if not rencana and (ielts is None or ielts < 6.5):
        rencana.append(
            DevelopmentItem(
                activity="Tingkatkan skor bahasa Inggris ke IELTS 6.5 / TOEFL iBT 80",
                kind="sertifikasi",
                reason="Membuka hampir semua beasiswa luar negeri",
                priority="sedang",
                target="3-6 bulan",
            )
        )

    sudah_ada = {normalize(item.activity) for item in rencana}
    for activity, jenis, alasan, prioritas in playbook.get("development", []):
        if normalize(activity) in sudah_ada:
            continue
        rencana.append(
            DevelopmentItem(
                activity=activity,
                kind=jenis,
                reason=alasan,
                priority=prioritas,
                target="1-3 bulan" if prioritas == "tinggi" else "1 semester",
            )
        )

    kata_playbook = " ".join(normalize(item.activity) for item in rencana)
    if not any(item.kind == "prestasi" for item in profil.experiences) and not (
        "moot court" in kata_playbook
    ):
        jenis_lomba = (
            playbook.get("prestasi") or "kompetisi tingkat nasional di bidangmu"
        )
        rencana.append(
            DevelopmentItem(
                activity=f"Ikut {jenis_lomba}",
                kind="aktivitas",
                reason="Prestasi menaikkan skor kesiapan beasiswa secara signifikan",
                priority="tinggi",
                target="3-6 bulan",
            )
        )

    if not any(item.kind == "organisasi" for item in profil.experiences):
        rencana.append(
            DevelopmentItem(
                activity="Aktif di organisasi kampus atau komunitas (minimal 1 kepengurusan)",
                kind="aktivitas",
                reason="Diperlukan untuk esai kepemimpinan dan surat rekomendasi",
                priority="sedang",
                target="1 semester",
            )
        )

    if profil.gpa_efektif < 3.0:
        item_ipk = DevelopmentItem(
            activity="Fokus menaikkan IPK ke minimal 3.00 (perbaiki mata kuliah bernilai rendah)",
            kind="aktivitas",
            reason="Ambang administratif banyak beasiswa",
            priority="tinggi",
            target="2 semester",
        )
        rencana.insert(min(jumlah_minat, len(rencana)), item_ipk)

    if len(rencana) < 3:
        from agents.profile_agent.playbooks import pelengkap_rencana

        sudah = {normalize(item.activity) for item in rencana}
        for activity, jenis, alasan, prioritas in pelengkap_rencana(profil):
            if len(rencana) >= 3:
                break
            if normalize(activity) in sudah:
                continue
            rencana.append(
                DevelopmentItem(
                    activity=activity,
                    kind=jenis,
                    reason=alasan,
                    priority=prioritas,
                    target="1-3 bulan" if prioritas == "tinggi" else "1 semester",
                )
            )
            sudah.add(normalize(activity))

    return rencana[:7]


# ═══════════════════════════════════════════════════════════════════
# Tool
# ═══════════════════════════════════════════════════════════════════
async def get_profile(student_id: str | None = None) -> dict[str, Any]:
    profil = _profil(student_id)
    return {"action": "profile", **_ringkas(profil)}


async def update_profile(
    field: str,
    value: str,
    student_id: str | None = None,
    mode: str = "set",
) -> dict[str, Any]:
    """Ubah satu field profil dari percakapan, mis. 'ipk' -> '3.7'.

    Untuk `field_interest` dan `destination_countries`, `mode` mendukung:
    - "set" (default): ganti seluruh isi
    - "add": tambahkan item baru tanpa menghapus yang lama
    - "remove": hapus item tertentu
    """
    profil = repo.get_student(student_id) or StudentProfile(name="Mahasiswa", major="")
    if profil.locked_at:
        raise ValidationProblem(_PESAN_TERKUNCI)

    kunci = normalize(field).replace(" ", "_").replace("-", "_")
    peta_mode = {
        "set": "set",
        "ganti": "set",
        "add": "add",
        "tambah": "add",
        "remove": "remove",
        "hapus": "remove",
    }
    mode_norm = peta_mode.get(normalize(mode or "set"))
    if mode_norm is None:
        raise ValidationProblem("Mode tidak dikenal. Pilih: set, add, atau remove.")

    nilai_teks = str(value).strip()
    angka: float | None
    try:
        angka = float(nilai_teks.replace(",", "."))
    except ValueError:
        angka = None

    kunci_list = {
        "negara",
        "negara_tujuan",
        "destination_country",
        "destination_countries",
        "daftar_negara",
        "minat",
        "field_interest",
        "bidang",
    }
    if mode_norm != "set" and kunci not in kunci_list:
        raise ValidationProblem(
            f"Mode '{mode_norm}' hanya berlaku untuk field_interest atau destination_countries."
        )

    nilai_diterapkan = nilai_teks

    if kunci in {"ipk", "gpa"}:
        if angka is None or not 0 <= angka <= 4:
            raise ValidationProblem("IPK harus berupa angka antara 0 dan 4.")
        profil.gpa = round(angka, 2)
        nilai_diterapkan = f"{profil.gpa:.2f}"
    elif kunci in {"rata_rata_rapor", "grade_average", "nilai_rapor", "rapor"}:
        if angka is None or not 0 <= angka <= 100:
            raise ValidationProblem("Rata-rata rapor harus berupa angka antara 0 dan 100.")
        profil.grade_average = round(angka, 1)
        nilai_diterapkan = f"{profil.grade_average:.1f}"
    elif kunci in {"jurusan", "major", "program_studi", "prodi"}:
        if not nilai_teks:
            raise ValidationProblem("Jurusan tidak boleh kosong.")
        profil.major = nilai_teks
    elif kunci in {"jenjang", "degree"}:
        jenjang = nilai_teks.upper()
        if jenjang not in {"D3", "D4", "S1", "S2", "S3"}:
            raise ValidationProblem("Jenjang harus salah satu: D3, D4, S1, S2, S3.")
        profil.degree = jenjang
        nilai_diterapkan = jenjang
    elif kunci == "semester":
        if angka is None or not 1 <= int(angka) <= 14:
            raise ValidationProblem("Semester harus berupa angka antara 1 dan 14.")
        profil.semester = int(angka)
        nilai_diterapkan = str(profil.semester)
    elif kunci in {
        "negara",
        "negara_tujuan",
        "destination_country",
        "destination_countries",
        "daftar_negara",
    }:
        daftar_baru = [
            item.strip()
            for item in nilai_teks.replace(";", ",").replace("/", ",").split(",")
            if item.strip()
        ]
        if not daftar_baru:
            raise ValidationProblem("Negara tujuan tidak boleh kosong.")

        sekarang = (
            list(profil.destination_countries)
            if profil.destination_countries
            else ([profil.destination_country] if profil.destination_country else [])
        )

        if mode_norm == "add":
            sudah = {normalize(x) for x in sekarang}
            gabungan = list(sekarang)
            for item in daftar_baru:
                if normalize(item) not in sudah:
                    gabungan.append(item)
                    sudah.add(normalize(item))
            hasil_negara = gabungan
        elif mode_norm == "remove":
            hapus_norm = {normalize(x) for x in daftar_baru}
            hasil_negara = [x for x in sekarang if normalize(x) not in hapus_norm]
            if len(hasil_negara) == len(sekarang):
                raise ValidationProblem(
                    f"Negara '{', '.join(daftar_baru)}' tidak ditemukan di daftar negara tujuan "
                    f"({', '.join(sekarang) or '-'})."
                )
            if not hasil_negara:
                raise ValidationProblem(
                    "Minimal harus ada 1 negara tujuan. Gunakan perintah "
                    "'ganti negara tujuan ke ...' untuk menggantinya."
                )
        else:
            sudah = set()
            hasil_negara = []
            for item in daftar_baru:
                if normalize(item) not in sudah:
                    hasil_negara.append(item)
                    sudah.add(normalize(item))

        profil.destination_countries = hasil_negara
        profil.destination_country = hasil_negara[0]
        nilai_diterapkan = ", ".join(hasil_negara)
    elif kunci in {"universitas", "university", "kampus"}:
        if not nilai_teks:
            raise ValidationProblem("Nama universitas/kampus tidak boleh kosong.")
        profil.university = nilai_teks
    elif kunci in {"skor_inggris", "english_score", "toefl", "ielts"}:
        if angka is None:
            raise ValidationProblem(
                "Skor bahasa Inggris harus berupa angka TOEFL ITP (310–677)."
            )
        if kunci == "ielts" and 0 < angka <= 9.0:
            raise ValidationProblem(
                "Skor bahasa Inggris di sistem disimpan dalam skala TOEFL ITP (310–677). "
                "Masukkan angka TOEFL ITP yang sesuai atau ubah lewat dasbor profil."
            )
        skor = int(round(angka))
        if not 310 <= skor <= 677:
            raise ValidationProblem(
                "Skor TOEFL ITP harus berupa angka antara 310 dan 677."
            )
        profil.english_score = skor
        nilai_diterapkan = str(skor)
    elif kunci in {"minat", "field_interest", "bidang"}:
        from shared.minat_pilihan import MAKS_MINAT, saring_minat

        masukan = [
            item.strip()
            for item in nilai_teks.replace(";", ",").split(",")
            if item.strip()
        ]
        if not masukan:
            raise ValidationProblem("Bidang minat tidak boleh kosong.")

        sekarang = list(profil.field_interest)
        if mode_norm == "remove":
            hapus_norm = {normalize(x) for x in masukan}
            hasil_minat = [x for x in sekarang if normalize(x) not in hapus_norm]
            if len(hasil_minat) == len(sekarang):
                raise ValidationProblem(
                    f"Minat '{', '.join(masukan)}' tidak ada di profil "
                    f"({', '.join(sekarang) or '-'})."
                )
            if not hasil_minat:
                raise ValidationProblem(
                    "Minimal harus ada 1 bidang minat. Gunakan perintah "
                    "'ganti minat ke ...' untuk menggantinya."
                )
            profil.field_interest = hasil_minat
            nilai_diterapkan = ", ".join(hasil_minat)
        else:
            sah, ditolak = saring_minat(masukan)
            if ditolak:
                raise ValidationProblem(
                    "Bidang minat tidak ada di daftar: "
                    + ", ".join(ditolak)
                    + ". Pilih minat dari daftar di panel profil."
                )
            if not sah:
                raise ValidationProblem("Bidang minat tidak boleh kosong.")

            if mode_norm == "add":
                sudah = {normalize(x) for x in sekarang}
                gabungan = list(sekarang)
                for item in sah:
                    if normalize(item) not in sudah:
                        gabungan.append(item)
                        sudah.add(normalize(item))
                if len(gabungan) > MAKS_MINAT:
                    raise ValidationProblem(
                        f"Maksimal {MAKS_MINAT} bidang minat. Hapus salah satu dulu "
                        f"atau ganti daftarnya (saat ini: {', '.join(sekarang)})."
                    )
                profil.field_interest = gabungan
                nilai_diterapkan = ", ".join(gabungan)
            else:
                if len(sah) > MAKS_MINAT:
                    raise ValidationProblem(
                        f"Maksimal {MAKS_MINAT} bidang minat dalam satu profil."
                    )
                profil.field_interest = sah
                nilai_diterapkan = ", ".join(sah)
    elif kunci in {"nama", "name"}:
        if not nilai_teks:
            raise ValidationProblem("Nama tidak boleh kosong.")
        profil.name = nilai_teks
    else:
        raise ValidationProblem(
            f"Field '{field}' tidak dikenal. Pilihan: gpa, grade_average, major, degree, "
            "semester, destination_countries, university, english_score, field_interest, name."
        )

    tersimpan = repo.upsert_student(profil)
    return {
        "action": "updated",
        "field": kunci,
        "mode": mode_norm,
        "value_applied": nilai_diterapkan,
        **_ringkas(tersimpan),
    }


async def add_experience(
    kind: str,
    title: str,
    role: str | None = None,
    year: int | None = None,
    level: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Tambah pengalaman (organisasi/prestasi/kegiatan/kerja/lainnya)."""
    profil = _profil(student_id)
    if profil.locked_at:
        raise ValidationProblem(_PESAN_TERKUNCI)

    jenis = normalize(kind) or "kegiatan"
    if jenis not in _JENIS_PENGALAMAN_VALID:
        raise ValidationProblem(
            "Jenis pengalaman harus salah satu: organisasi, prestasi, kegiatan, kerja, lainnya."
        )

    judul = (title or "").strip()
    if not judul:
        raise ValidationProblem("Sebutkan nama pengalaman/prestasi yang ingin ditambahkan.")

    tahun_val: int | None = None
    if year is not None:
        try:
            tahun_val = int(year)
        except (TypeError, ValueError) as exc:
            raise ValidationProblem("Tahun harus berupa angka (contoh: 2026).") from exc
        if not 1990 <= tahun_val <= 2030:
            raise ValidationProblem("Tahun pengalaman harus antara 1990 dan 2030.")

    level_val: str | None = None
    if level is not None and str(level).strip():
        level_norm = normalize(str(level))
        if level_norm not in _LEVEL_PRESTASI_VALID:
            raise ValidationProblem(
                "Level prestasi harus salah satu: lokal, wilayah, nasional, internasional, lainnya."
            )
        level_val = level_norm

    peran_val = role.strip() if role and role.strip() else None

    profil.experiences.append(
        Experience(
            kind=jenis,  # type: ignore[arg-type]
            title=judul,
            role=peran_val,
            year=tahun_val,
            level=level_val,
        )
    )
    tersimpan = repo.upsert_student(profil)
    return {
        "action": "experience_added",
        "experience_kind": jenis,
        "experience_title": judul,
        "jumlah_pengalaman": len(tersimpan.experiences),
        "profile": tersimpan.model_dump(),
    }


async def remove_experience(
    title: str,
    kind: str | None = None,
    student_id: str | None = None,
) -> dict[str, Any]:
    """Hapus satu pengalaman/prestasi/organisasi berdasarkan judul."""
    profil = _profil(student_id)
    if profil.locked_at:
        raise ValidationProblem(_PESAN_TERKUNCI)

    target_judul = (title or "").strip()
    if not target_judul:
        raise ValidationProblem("Sebutkan nama pengalaman atau prestasi yang ingin dihapus.")

    filter_jenis = normalize(kind) if kind else None
    kunci = normalize(target_judul)
    kata_kunci = set(kata_pencarian(target_judul))

    kandidat = [
        (idx, exp)
        for idx, exp in enumerate(profil.experiences)
        if not filter_jenis or normalize(exp.kind) == filter_jenis
    ]
    persis = [(idx, exp) for idx, exp in kandidat if normalize(exp.title) == kunci]
    if len(persis) == 1:
        idx_hapus, terhapus = persis[0]
    else:
        cocok = [
            (idx, exp)
            for idx, exp in kandidat
            if (kunci and kunci in normalize(exp.title))
            or (kata_kunci and kata_kunci <= set(kata_pencarian(exp.title)))
        ]
        if len(cocok) == 1:
            idx_hapus, terhapus = cocok[0]
        elif len(cocok) > 1:
            daftar = ", ".join(f"{exp.title} ({exp.kind})" for _, exp in cocok[:5])
            raise ValidationProblem(
                f"Ada beberapa pengalaman yang cocok: {daftar}. Sebutkan judul lebih lengkap."
            )
        else:
            tersedia = ", ".join(
                f"{exp.title} ({exp.kind})" for exp in profil.experiences[:6]
            ) or "-"
            raise ValidationProblem(
                f"Pengalaman '{target_judul}' tidak ditemukan. Yang tercatat: {tersedia}."
            )

    profil.experiences.pop(idx_hapus)
    tersimpan = repo.upsert_student(profil)
    return {
        "action": "experience_removed",
        "experience_kind": terhapus.kind,
        "experience_title": terhapus.title,
        "jumlah_pengalaman": len(tersimpan.experiences),
        "profile": tersimpan.model_dump(),
    }


async def add_skill(
    name: str, level: int = 3, student_id: str | None = None
) -> dict[str, Any]:
    """Tambah/ubah satu keterampilan dengan level 1-5."""
    profil = _profil(student_id)
    if profil.locked_at:
        raise ValidationProblem(_PESAN_TERKUNCI)

    raw_name = (name or "").strip()
    if not raw_name or normalize(raw_name) == "belum disebut":
        raise ValidationProblem(
            "Sebutkan nama keterampilan yang ingin ditambahkan, misalnya: "
            "'tambah skill Python level 4'."
        )

    try:
        level_int = int(level)
    except (TypeError, ValueError) as exc:
        raise ValidationProblem("Level keterampilan harus berupa angka 1-5.") from exc
    if not 1 <= level_int <= 5:
        raise ValidationProblem("Level keterampilan harus antara 1 dan 5.")

    from shared.keterampilan_pilihan import nilai_keterampilan

    cek = await nilai_keterampilan(raw_name)
    if not cek["ok"]:
        raise ValidationProblem(str(cek["alasan"]))
    nama_sah = str(cek["nama"])

    profil.skills = [
        skill for skill in profil.skills if normalize(skill.name) != normalize(nama_sah)
    ]
    profil.skills.append(Skill(name=nama_sah, level=level_int))

    tersimpan = repo.upsert_student(profil)
    return {
        "action": "skill_added",
        "skill_name": nama_sah,
        "skill_level": level_int,
        "jumlah_skill": len(tersimpan.skills),
        "profile": tersimpan.model_dump(),
    }


async def remove_skill(name: str, student_id: str | None = None) -> dict[str, Any]:
    """Hapus satu keterampilan berdasarkan nama."""
    profil = _profil(student_id)
    if profil.locked_at:
        raise ValidationProblem(_PESAN_TERKUNCI)

    target = (name or "").strip()
    if not target:
        raise ValidationProblem("Sebutkan nama keterampilan yang ingin dihapus.")

    kunci = normalize(target)
    persis = [skill for skill in profil.skills if normalize(skill.name) == kunci]
    if len(persis) == 1:
        terhapus = persis[0]
    else:
        cocok = [skill for skill in profil.skills if kunci in normalize(skill.name)]
        if len(cocok) == 1:
            terhapus = cocok[0]
        elif len(cocok) > 1:
            daftar = ", ".join(skill.name for skill in cocok[:5])
            raise ValidationProblem(
                f"Ada beberapa skill yang cocok: {daftar}. Sebutkan nama lebih spesifik."
            )
        else:
            tersedia = ", ".join(skill.name for skill in profil.skills) or "-"
            raise ValidationProblem(
                f"Keterampilan '{target}' tidak ditemukan di profil. Yang tercatat: {tersedia}."
            )

    profil.skills = [
        skill for skill in profil.skills if normalize(skill.name) != normalize(terhapus.name)
    ]
    tersimpan = repo.upsert_student(profil)
    return {
        "action": "skill_removed",
        "skill_name": terhapus.name,
        "jumlah_skill": len(tersimpan.skills),
        "profile": tersimpan.model_dump(),
    }


async def cari_pengembangan_online(
    limit: int = 8,
    student_id: str | None = None,
    pakai_cache: bool = False,
) -> dict[str, Any]:
    """Cari sumber belajar di internet (atau ambil dari cache)."""
    batas = max(1, min(int(limit or 8), 20))
    if pakai_cache:
        return sumber_tersimpan(limit=batas)
    return await cari_sumber_pengembangan(student_id=student_id, limit=batas)


async def analyze_profile(student_id: str | None = None) -> dict[str, Any]:
    """Analisis profil: kekuatan, kelemahan, celah, skor kesiapan, rencana."""
    profil = _profil(student_id)
    kuat, lemah, celah = _identifikasi(profil)
    skor, komponen = _skor_kesiapan(profil)

    from agents.profile_agent.minat import pahami_minat

    pemahaman = await pahami_minat(profil.field_interest)
    rencana = _rencana_pengembangan(profil, celah, lemah, pemahaman)

    analisis = ProfileAnalysis(
        student_id=profil.id,
        strengths=kuat,
        weaknesses=lemah,
        skill_gaps=celah,
        development=rencana,
        readiness_score=skor,
        summary=(
            f"Skor kesiapan {skor}/100 untuk {profil.name} ({profil.major or 'bidang belum diisi'}, "
            f"{profil.degree}). {len(kuat)} kekuatan, {len(lemah)} hal yang perlu diperbaiki."
        ),
    )
    analysis_id = repo.save_analysis(analisis)

    return {
        "action": "analyzed",
        "analysis_id": analysis_id,
        **analisis.model_dump(),
        "komponen_skor": komponen,
        "profile": profil.model_dump(),
        "minat_pemahaman": pemahaman,
    }


# ═══════════════════════════════════════════════════════════════════
# Render
# ═══════════════════════════════════════════════════════════════════
def _format_negara(profil: dict[str, Any]) -> str:
    daftar = profil.get("destination_countries") or []
    if daftar:
        return ", ".join(str(x) for x in daftar)
    return str(profil.get("destination_country") or "-")


def render(facts: dict[str, Any]) -> str:
    action = facts.get("action")

    if action == "error":
        return f"Maaf, permintaan profil gagal: {facts.get('error')}"

    if action in {
        "updated",
        "experience_added",
        "experience_removed",
        "skill_added",
        "skill_removed",
    }:
        profil = facts.get("profile") or {}
        if action == "updated":
            header = (
                f"Profil diperbarui (`{facts.get('field')}` [{facts.get('mode', 'set')}] "
                f"→ **{facts.get('value_applied')}**)."
            )
        elif action == "skill_added":
            header = (
                f"Keterampilan ditambahkan/diperbarui: **{facts.get('skill_name')}** "
                f"(level {facts.get('skill_level')}/5)."
            )
        elif action == "skill_removed":
            header = f"Keterampilan dihapus: **{facts.get('skill_name')}**."
        elif action == "experience_added":
            header = (
                f"Pengalaman ditambahkan: **{facts.get('experience_title')}** "
                f"({facts.get('experience_kind')})."
            )
        else:
            header = (
                f"Pengalaman dihapus: **{facts.get('experience_title')}** "
                f"({facts.get('experience_kind')})."
            )

        minat = ", ".join(profil.get("field_interest") or []) or "-"
        return (
            f"{header}\n"
            f"- Nama       : {profil.get('name')}\n"
            f"- Jurusan    : {profil.get('major') or '-'} ({profil.get('degree')})\n"
            f"- IPK        : {profil.get('gpa')}\n"
            f"- Negara     : {_format_negara(profil)}\n"
            f"- Minat      : {minat}\n"
            f"- Skill      : {len(profil.get('skills') or [])} tercatat\n"
            f"- Pengalaman : {len(profil.get('experiences') or [])} tercatat"
        )

    if action == "profile":
        profil = facts.get("profile") or {}
        skills = ", ".join(
            f"{s['name']} ({s['level']}/5)" for s in (profil.get("skills") or [])
        ) or "-"
        minat = ", ".join(profil.get("field_interest") or []) or "-"
        pengalaman = profil.get("experiences") or []
        ringkas_exp = (
            "\n".join(
                f"  - [{e.get('kind')}] {e.get('title')}"
                + (f" — {e['role']}" if e.get("role") else "")
                + (f" ({e['level']})" if e.get("level") else "")
                + (f" [{e['year']}]" if e.get("year") else "")
                for e in pengalaman
            )
            or "  -"
        )
        baris_nilai = (
            f"- Rata-rata rapor : {profil.get('grade_average') or '-'}\n"
            if profil.get("student_status") == "siswa_sma"
            else f"- IPK             : {profil.get('gpa')}\n"
        )
        catatan_kunci = (
            "\n\n*Catatan: profil sedang dikunci. Gunakan tombol **Ajukan perubahan** "
            "di dasbor profil untuk mengubah data utama.*"
            if profil.get("locked_at")
            else ""
        )
        return (
            f"**Profil {profil.get('name')}**\n"
            f"- Kampus          : {profil.get('university') or '-'}\n"
            f"- Jurusan         : {profil.get('major') or '-'} ({profil.get('degree')})\n"
            f"- Semester        : {profil.get('semester') or '-'}\n"
            f"{baris_nilai}"
            f"- Negara tujuan   : {_format_negara(profil)}\n"
            f"- Bidang minat    : {minat}\n"
            f"- Skor Inggris    : {profil.get('english_score') or 'belum ada'}\n"
            f"- Keterampilan    : {skills}\n"
            f"- Pengalaman ({len(pengalaman)}):\n{ringkas_exp}"
            f"{catatan_kunci}"
        )

    if action == "resources":
        from agents.profile_agent.resources import render as render_resources

        return render_resources(facts)

    if action == "analyzed":
        kuat = "\n".join(f"- {item}" for item in (facts.get("strengths") or [])) or "- (belum ada)"
        lemah = (
            "\n".join(f"- {item}" for item in (facts.get("weaknesses") or [])) or "- (tidak ada)"
        )
        celah = (
            "\n".join(f"- {item}" for item in (facts.get("skill_gaps") or [])) or "- (tidak ada)"
        )
        rencana = "\n".join(
            f"{index}. **{item['activity']}** — prioritas {item['priority']}, "
            f"target {item.get('target') or '-'}\n"
            f"   {item['kind']} · {item.get('reason') or '-'}"
            for index, item in enumerate(facts.get("development") or [], start=1)
        ) or "- (tidak ada)"

        komponen = facts.get("komponen_skor") or {}
        baris_komponen = (
            f"Rincian skor: GPA {komponen.get('gpa', 0)} (35%) · "
            f"Prestasi {komponen.get('prestasi', 0)} (25%) · "
            f"Keterampilan {komponen.get('keterampilan', 0)} (20%) · "
            f"Bahasa {komponen.get('bahasa', 0)} (10%) · "
            f"Organisasi {komponen.get('organisasi', 0)} (10%)\n\n"
            if komponen
            else ""
        )

        profil = facts.get("profile") or {}
        negara = _format_negara(profil)
        minat = ", ".join(profil.get("field_interest") or []) or "-"
        pemahaman = facts.get("minat_pemahaman") or {}
        ringkas = (pemahaman.get("ringkas") or "").strip()
        isi_minat = f"{minat} — dipahami sebagai: {ringkas}" if ringkas else minat
        return (
            f"**Skor kesiapan:** {facts.get('readiness_score')}/100 · "
            f"**Negara tujuan:** {negara}\n"
            f"{baris_komponen}"
            f"**Minat:** {isi_minat}\n\n"
            f"**Kekuatan**\n{kuat}\n\n"
            f"**Perlu diperbaiki**\n{lemah}\n\n"
            f"**Celah keterampilan**\n{celah}\n\n"
            f"**Rencana pengembangan**\n{rencana}"
        )

    return str(facts)


# ═══════════════════════════════════════════════════════════════════
# Deteksi intent + daftar tool
# ═══════════════════════════════════════════════════════════════════
def _bersihkan_nilai(teks: str) -> str:
    bersih = " ".join((teks or "").strip().split())
    bersih = re.sub(
        r"\s+(?:dong|ya|deh|aja|saja|tolong|please)\s*[.!]*$",
        "",
        bersih,
        flags=re.IGNORECASE,
    )
    return bersih.strip(" .,;:\"'")


def _ekstrak_tambah_skill(raw: str) -> ToolCall | None:
    match = re.search(
        r"\b(?:tambah(?:kan)?|masukkan)\s+(?:skill|keterampilan)\b(?:\s+(.+))?",
        raw,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    sisa = (match.group(1) or "").strip()
    level = 3
    m_level = re.search(
        r"\b(?:level|lv|tingkat|skor)\s*(\d+)\b", sisa, flags=re.IGNORECASE
    )
    if m_level:
        level = int(m_level.group(1))
        sisa = (sisa[: m_level.start()] + " " + sisa[m_level.end() :]).strip()
    sisa = re.sub(r"\b(?:di\s+profil|ke\s+profil|saya)\b", " ", sisa, flags=re.IGNORECASE)
    return ToolCall(
        name="add_skill",
        arguments={"name": _bersihkan_nilai(sisa), "level": level},
    )


def _ekstrak_hapus_skill(raw: str) -> ToolCall | None:
    match = re.search(
        r"\b(?:hapus|buang)\s+(?:skill|keterampilan)\s+(.+)",
        raw,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    sisa = re.sub(
        r"\b(?:dari\s+profil|di\s+profil|saya)\b",
        " ",
        match.group(1),
        flags=re.IGNORECASE,
    )
    return ToolCall(name="remove_skill", arguments={"name": _bersihkan_nilai(sisa)})


def _ekstrak_tambah_pengalaman(raw: str) -> ToolCall | None:
    match = re.search(
        r"\b(?:tambah(?:kan)?|catat)\s+(?:pengalaman\s+)?"
        r"(organisasi|prestasi|kegiatan|kerja)\s+(.+)",
        raw,
        flags=re.IGNORECASE,
    )
    if match:
        jenis = normalize(match.group(1))
        sisa = match.group(2).strip()
    else:
        match_umum = re.search(
            r"\b(?:tambah(?:kan)?|catat)\s+pengalaman\s+(.+)",
            raw,
            flags=re.IGNORECASE,
        )
        if not match_umum:
            return None
        jenis = "kegiatan"
        sisa = match_umum.group(1).strip()

    args: dict[str, Any] = {"kind": jenis}

    m_tahun = re.search(r"\b(?:tahun\s+)?(19\d{2}|20\d{2})\b", sisa, flags=re.IGNORECASE)
    if m_tahun:
        args["year"] = int(m_tahun.group(1))
        sisa = (sisa[: m_tahun.start()] + " " + sisa[m_tahun.end() :]).strip()

    m_level = re.search(
        r"\b(?:tingkat|level)\s+(lokal|wilayah|nasional|internasional|lainnya)\b",
        sisa,
        flags=re.IGNORECASE,
    )
    if not m_level and jenis == "prestasi":
        m_level = re.search(
            r"\b(internasional|nasional|wilayah|lokal)\b",
            sisa,
            flags=re.IGNORECASE,
        )
    if m_level:
        args["level"] = normalize(m_level.group(1))
        sisa = (sisa[: m_level.start()] + " " + sisa[m_level.end() :]).strip()

    m_role = re.search(
        r"\b(?:sebagai|posisi|peran|jabatan)\s+(.+)$",
        sisa,
        flags=re.IGNORECASE,
    )
    if m_role:
        args["role"] = _bersihkan_nilai(m_role.group(1))
        sisa = sisa[: m_role.start()].strip()

    sisa = re.sub(r"\b(?:di\s+profil|ke\s+profil)\b", " ", sisa, flags=re.IGNORECASE)
    args["title"] = _bersihkan_nilai(sisa)
    return ToolCall(name="add_experience", arguments=args)


def _ekstrak_hapus_pengalaman(raw: str) -> ToolCall | None:
    match = re.search(
        r"\b(?:hapus|buang)\s+(?:pengalaman\s+)?"
        r"(organisasi|prestasi|kegiatan|kerja)\s+(.+)",
        raw,
        flags=re.IGNORECASE,
    )
    if match:
        sisa = re.sub(
            r"\b(?:dari\s+profil|di\s+profil|saya)\b",
            " ",
            match.group(2),
            flags=re.IGNORECASE,
        )
        return ToolCall(
            name="remove_experience",
            arguments={
                "kind": normalize(match.group(1)),
                "title": _bersihkan_nilai(sisa),
            },
        )
    match_umum = re.search(
        r"\b(?:hapus|buang)\s+pengalaman\s+(.+)",
        raw,
        flags=re.IGNORECASE,
    )
    if match_umum:
        sisa = re.sub(
            r"\b(?:dari\s+profil|di\s+profil|saya)\b",
            " ",
            match_umum.group(1),
            flags=re.IGNORECASE,
        )
        return ToolCall(
            name="remove_experience",
            arguments={"title": _bersihkan_nilai(sisa)},
        )
    return None


def _ekstrak_update_profil(raw: str, text: str) -> ToolCall | None:
    # Field list: field_interest
    for pola, mode in (
        (r"\b(?:tambah(?:kan)?|masukkan)\s+(?:bidang\s+)?minat\s+(.+)", "add"),
        (r"\b(?:hapus|buang|kurangi)\s+(?:bidang\s+)?minat\s+(.+)", "remove"),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+(?:bidang\s+)?minat"
            r"(?:\s+saya)?\s+(?:ke|menjadi|jadi|=|:)\s*(.+)",
            "set",
        ),
    ):
        m = re.search(pola, raw, flags=re.IGNORECASE)
        if m:
            return ToolCall(
                name="update_profile",
                arguments={
                    "field": "field_interest",
                    "value": _bersihkan_nilai(m.group(1)),
                    "mode": mode,
                },
            )

    # Field list: destination_countries
    for pola, mode in (
        (r"\b(?:tambah(?:kan)?)\s+negara(?:\s+tujuan)?\s+(.+)", "add"),
        (r"\b(?:hapus|buang)\s+negara(?:\s+tujuan)?\s+(.+)", "remove"),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+negara(?:\s+tujuan)?"
            r"(?:\s+saya)?\s+(?:ke|menjadi|jadi|=|:)\s*(.+)",
            "set",
        ),
    ):
        m = re.search(pola, raw, flags=re.IGNORECASE)
        if m:
            return ToolCall(
                name="update_profile",
                arguments={
                    "field": "destination_countries",
                    "value": _bersihkan_nilai(m.group(1)),
                    "mode": mode,
                },
            )

    pola_tunggal: tuple[tuple[str, str], ...] = (
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+ipk(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)?\s*(\d+(?:[.,]\d+)?)\b",
            "gpa",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+"
            r"(?:rata[- ]?rata\s+rapor|nilai\s+rapor|rapor)(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)?\s*(\d+(?:[.,]\d+)?)\b",
            "grade_average",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+"
            r"(?:jurusan|prodi|program\s+studi)(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)\s*(.+)",
            "major",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+jenjang(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)\s*(d3|d4|s1|s2|s3)\b",
            "degree",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+semester(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)?\s*(\d+)\b",
            "semester",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+"
            r"(?:kampus|universitas)(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)\s*(.+)",
            "university",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+(?:skor\s+)?ielts(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)?\s*(\d+(?:[.,]\d+)?)\b",
            "ielts",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+"
            r"(?:skor\s+(?:bahasa\s+)?inggris|toefl(?:\s+itp)?)(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)?\s*(\d+(?:[.,]\d+)?)\b",
            "english_score",
        ),
        (
            r"\b(?:ubah|ganti|edit|update|set|atur)\s+nama(?:\s+saya)?"
            r"\s+(?:ke|menjadi|jadi|=|:)\s*(.+)",
            "name",
        ),
    )
    for pola, field in pola_tunggal:
        m = re.search(pola, raw, flags=re.IGNORECASE)
        if m:
            nilai = _bersihkan_nilai(m.group(1))
            if field == "degree":
                nilai = nilai.upper()
            return ToolCall(
                name="update_profile",
                arguments={"field": field, "value": nilai},
            )

    # Pernyataan langsung seperti "IPK saya 3.6" (jangan terpicu jika bertanya).
    bukan_pertanyaan = "?" not in raw and not any(
        k in text
        for k in (
            "apakah",
            "berapa",
            "cukup",
            "cocok",
            "memenuhi",
            "minimal",
            "analisis",
            "evaluasi",
            "kesiapan",
        )
    )
    if bukan_pertanyaan:
        m_ipk = re.search(
            r"\bipk(?:\s+saya)?\s*(?:sekarang|=|:|adalah)?\s*(\d+(?:[.,]\d+)?)\b",
            raw,
            flags=re.IGNORECASE,
        )
        if m_ipk:
            return ToolCall(
                name="update_profile",
                arguments={"field": "gpa", "value": m_ipk.group(1).replace(",", ".")},
            )

    return None


def detect_intent(query: str) -> ToolCall | None:
    raw = " ".join((query or "").strip().split())
    text = normalize(query)
    batas = batas_diminta(query)

    # 1. Hapus & tambah skill / pengalaman lewat prompt.
    for ekstraktor in (
        _ekstrak_hapus_skill,
        _ekstrak_hapus_pengalaman,
        _ekstrak_tambah_skill,
        _ekstrak_tambah_pengalaman,
    ):
        call = ekstraktor(raw)
        if call is not None:
            return call

    # 2. Ubah field profil lewat prompt.
    call_update = _ekstrak_update_profil(raw, text)
    if call_update is not None:
        return call_update

    # 3. Pencarian kursus/pelatihan/sertifikasi/lomba di internet (atau cache).
    if any(
        kata in text
        for kata in (
            "cari di internet",
            "di internet",
            "kursus online",
            "carikan kursus",
            "cari kursus",
            "rekomendasi pelatihan",
            "rekomendasi kursus",
            "sertifikasi apa",
            "ada sertifikasi",
            "daftar sertifikasi",
            "sumber belajar",
            "lomba",
            "kompetisi",
            "pelatihan online",
        )
    ):
        pakai_cache = any(k in text for k in ("cache", "sebelumnya", "tersimpan"))
        return ToolCall(
            name="cari_pengembangan_online",
            arguments={"limit": batas if batas is not None else 8, "pakai_cache": pakai_cache},
        )

    # 4. Analisis profil & rencana pengembangan.
    if any(
        kata in text
        for kata in (
            "analisis",
            "kekuatan",
            "kelemahan",
            "kesiapan",
            "evaluasi",
            "celah keterampilan",
            "skill gap",
            "pengembangan",
            "kursus",
            "sertifikasi",
            "pelatihan",
        )
    ):
        return ToolCall(name="analyze_profile", arguments={})

    # 5. Lihat profil dan isinya (termasuk "skill saya", bukan menambah "belum_disebut").
    if any(
        kata in text
        for kata in (
            "profil saya",
            "lihat profil",
            "cek profil",
            "tampilkan profil",
            "data saya",
            "skill saya",
            "keterampilan saya",
            "pengalaman saya",
            "prestasi saya",
            "organisasi saya",
            "minat saya",
            "negara tujuan saya",
            "skor inggris saya",
            "ipk saya",
        )
    ):
        return ToolCall(name="get_profile", arguments={})

    return None


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="cari_pengembangan_online",
        description=(
            "Cari kursus, pelatihan, sertifikasi, atau lomba di internet yang sesuai "
            "dengan jurusan/keterampilan mahasiswa, lalu kembalikan tautannya."
        ),
        parameters=object_schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                "student_id": {"type": "string"},
                "pakai_cache": {
                    "type": "boolean",
                    "description": "True = pakai hasil pencarian sebelumnya",
                },
            }
        ),
        handler=cari_pengembangan_online,
    ),
    Tool(
        name="get_profile",
        description="Tampilkan profil mahasiswa yang tersimpan.",
        parameters=object_schema(
            {"student_id": {"type": "string", "description": "Opsional, id mahasiswa"}}
        ),
        handler=get_profile,
    ),
    Tool(
        name="update_profile",
        description=(
            "Ubah satu field profil. Field yang didukung: gpa, grade_average, major, degree, "
            "semester, destination_countries, university, english_score, field_interest, name. "
            "Gunakan mode 'add'/'remove' hanya untuk field_interest atau destination_countries."
        ),
        parameters=object_schema(
            {
                "field": {"type": "string", "description": "Nama field"},
                "value": {"type": "string", "description": "Nilai baru"},
                "student_id": {"type": "string", "description": "Opsional"},
                "mode": {
                    "type": "string",
                    "enum": ["set", "add", "remove"],
                    "description": "Mode perubahan untuk field list (default: set)",
                },
            },
            required=["field", "value"],
        ),
        handler=update_profile,
    ),
    Tool(
        name="add_experience",
        description="Tambah pengalaman organisasi, prestasi, kegiatan, atau kerja.",
        parameters=object_schema(
            {
                "kind": {
                    "type": "string",
                    "enum": ["organisasi", "prestasi", "kegiatan", "kerja", "lainnya"],
                },
                "title": {"type": "string", "description": "Nama kegiatan/prestasi"},
                "role": {"type": "string"},
                "year": {"type": "integer"},
                "level": {
                    "type": "string",
                    "enum": ["lokal", "wilayah", "nasional", "internasional", "lainnya"],
                    "description": "Untuk prestasi",
                },
                "student_id": {"type": "string"},
            },
            required=["kind", "title"],
        ),
        handler=add_experience,
    ),
    Tool(
        name="remove_experience",
        description="Hapus satu pengalaman/prestasi/organisasi berdasarkan judul.",
        parameters=object_schema(
            {
                "title": {"type": "string", "description": "Judul pengalaman/prestasi"},
                "kind": {
                    "type": "string",
                    "enum": ["organisasi", "prestasi", "kegiatan", "kerja", "lainnya"],
                },
                "student_id": {"type": "string"},
            },
            required=["title"],
        ),
        handler=remove_experience,
    ),
    Tool(
        name="add_skill",
        description="Tambah atau perbarui keterampilan dengan level 1-5.",
        parameters=object_schema(
            {
                "name": {"type": "string"},
                "level": {"type": "integer", "minimum": 1, "maximum": 5},
                "student_id": {"type": "string"},
            },
            required=["name"],
        ),
        handler=add_skill,
    ),
    Tool(
        name="remove_skill",
        description="Hapus satu keterampilan dari profil berdasarkan nama.",
        parameters=object_schema(
            {
                "name": {"type": "string", "description": "Nama keterampilan"},
                "student_id": {"type": "string"},
            },
            required=["name"],
        ),
        handler=remove_skill,
    ),
    Tool(
        name="analyze_profile",
        description=(
            "Analisis profil: kekuatan, kelemahan, celah keterampilan, skor kesiapan "
            "(0-100), dan rencana pengembangan diri."
        ),
        parameters=object_schema({"student_id": {"type": "string"}}),
        handler=analyze_profile,
    ),
)