import { useEffect, useState } from "react";

import { api } from "../api/client";
import type {
  Experience,
  KeterampilanOptions,
  MinatOptions,
  ProfileAnalysis,
  StudentProfile,
} from "../types";
import { KeterampilanPicker } from "./KeterampilanPicker";
import { MinatPicker } from "./MinatPicker";

const NEGARA_UMUM = [
  "Indonesia",
  "Amerika Serikat",
  "Inggris",
  "Australia",
  "Belanda",
  "Jerman",
  "Jepang",
  "Korea Selatan",
  "China",
  "Kanada",
  "Singapura",
  "Turki",
];

const JENIS: { nilai: Experience["kind"]; label: string }[] = [
  { nilai: "organisasi", label: "Organisasi" },
  { nilai: "prestasi", label: "Prestasi" },
  { nilai: "kegiatan", label: "Kegiatan" },
  { nilai: "kerja", label: "Kerja/magang" },
  { nilai: "lainnya", label: "Lainnya" },
];

const TINGKAT = [
  { nilai: "", label: "—" },
  { nilai: "lokal", label: "Lokal" },
  { nilai: "wilayah", label: "Wilayah" },
  { nilai: "nasional", label: "Nasional" },
  { nilai: "internasional", label: "Internasional" },
];

const KOSONG: StudentProfile = {
  name: "",
  university: "",
  major: "",
  degree: "S1",
  semester: 1,
  gpa: 3.0,
  destination_country: "",
  destination_countries: [],
  field_interest: [],
  english_score: null,
  experiences: [],
  skills: [],
};

interface Props {
  profile: StudentProfile | null;
  draft?: StudentProfile | null;
  onDraftChange?: (profile: StudentProfile) => void;
  readiness?: number | null;
  onSaved: (profile: StudentProfile) => void;
  onAnalyzed?: (analysis: ProfileAnalysis) => void;
}

/**
 * Panel kiri: form profil yang selalu terlihat.
 *
 * Semua kontrol memakai satu sistem ukuran (tinggi 32px, radius 9px) supaya
 * seksi Keterampilan/Pengalaman tidak terlihat berbeda dari field di atasnya.
 */
export function ProfileSidebar({ profile, draft, onDraftChange, readiness, onSaved, onAnalyzed }: Props) {
  const [form, setForm] = useState<StudentProfile>(profile ?? draft ?? KOSONG);
  const [negaraBaru, setNegaraBaru] = useState("");
  const [opsiMinat, setOpsiMinat] = useState<MinatOptions | null>(null);
  const [opsiSkill, setOpsiSkill] = useState<KeterampilanOptions | null>(null);
  const [minatLama, setMinatLama] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [konfirmasi, setKonfirmasi] = useState(false);
  const [pesan, setPesan] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .minatOptions()
      .then(setOpsiMinat)
      .catch(() => setError("Daftar bidang minat gagal dimuat. Pastikan backend berjalan."));
    api
      .keterampilanOptions()
      .then(setOpsiSkill)
      .catch(() => setOpsiSkill(null));
  }, []);

  useEffect(() => {
    if (!profile) return;
    setForm(profile);
  }, [profile]);

  useEffect(() => {
    onDraftChange?.(form);
  }, [form, onDraftChange]);

  // Minat lama yang diketik bebas (sebelum ada daftar) dan tidak ada di daftar
  // dikeluarkan dari form, lalu diberi tahu ke user supaya memilih ulang.
  useEffect(() => {
    if (!opsiMinat || !profile) return;
    const resmi = new Map(
      opsiMinat.kategori.flatMap((k) => k.minat).map((m) => [m.toLowerCase(), m]),
    );
    const awal = profile.field_interest ?? [];
    const sah = awal
      .map((m) => resmi.get(m.trim().toLowerCase()))
      .filter((m): m is string => Boolean(m));
    setMinatLama(awal.filter((m) => !resmi.has(m.trim().toLowerCase())));
    setForm((prev) => ({ ...prev, field_interest: Array.from(new Set(sah)) }));
  }, [opsiMinat, profile]);

  const negara = form.destination_countries ?? [];
  const kelompokLengkap = [
    Boolean(form.name.trim()),
    Boolean(form.university?.trim() && form.major.trim() && (form.student_status === "siswa_sma" ? form.grade_average != null : form.gpa != null)),
    Boolean(negara.length && form.field_interest?.length),
    Boolean(form.skills.length || form.experiences.length),
  ];
  const kelengkapan = Math.round((kelompokLengkap.filter(Boolean).length / kelompokLengkap.length) * 100);

  function ubah<K extends keyof StudentProfile>(kunci: K, nilai: StudentProfile[K]) {
    setForm((prev) => ({ ...prev, [kunci]: nilai }));
  }

  function tambahNegara(nama: string) {
    const bersih = nama.trim().replace(/,$/, "");
    if (!bersih) return;
    if (negara.some((item) => item.toLowerCase() === bersih.toLowerCase())) {
      setNegaraBaru("");
      return;
    }
    ubah("destination_countries", [...negara, bersih]);
    setNegaraBaru("");
  }

  function hapusNegara(nama: string) {
    ubah(
      "destination_countries",
      negara.filter((item) => item !== nama),
    );
  }

  function tambahPengalaman() {
    ubah("experiences", [
      ...form.experiences,
      {
        kind: "organisasi",
        title: "",
        role: null,
        year: new Date().getFullYear(),
        level: null,
      },
    ]);
  }

  function ubahPengalaman(index: number, patch: Partial<Experience>) {
    ubah(
      "experiences",
      form.experiences.map((item, i) => (i === index ? { ...item, ...patch } : item)),
    );
  }

  function hapusPengalaman(index: number) {
    ubah(
      "experiences",
      form.experiences.filter((_, i) => i !== index),
    );
  }

  async function simpan() {
    setKonfirmasi(false);
    setBusy(true);
    setError(null);
    setPesan(null);

    // Email dipakai untuk pengingat deadline: pastikan formatnya masuk akal
    // kalau diisi (boleh kosong).
    const email = (form.email ?? "").trim();
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setError("Format email belum benar, contoh: nama@gmail.com");
      setBusy(false);
      return;
    }

    try {
      const payload: StudentProfile = {
        ...form,
        email: email || null,
        destination_countries: negara,
        destination_country: negara[0] ?? null,
        field_interest: form.field_interest ?? [],
        experiences: form.experiences.filter((item) => item.title.trim()),
        skills: form.skills.filter((item) => item.name.trim()),
      };
      const hasil = await api.saveProfile(payload);
      setMinatLama([]);
      onSaved(hasil.student);
      setPesan("Tersimpan — panel kanan diperbarui.");

      try {
        onAnalyzed?.(await api.analyzeProfile());
      } catch {
        /* analisis opsional; jangan gagalkan penyimpanan */
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menyimpan profil.");
    } finally {
      setBusy(false);
    }
  }

  async function analisis() {
    setBusy(true);
    setError(null);
    setPesan(null);
    try {
      onAnalyzed?.(await api.analyzeProfile());
      setPesan("Analisis diperbarui di tab Analisis.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menganalisis profil.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="sidebar">
      <header className="sidebar__head">
        <div>
          <h2>Profil Mahasiswa</h2>
          <p className="muted">Lengkapi informasi inti agar rekomendasi beasiswa lebih sesuai dengan kondisimu.</p>
        </div>
        {readiness !== null && readiness !== undefined ? (
          <div className="sidebar__badge" title="Skor kesiapan beasiswa">
            <strong>{readiness}</strong>
            <span>/100</span>
          </div>
        ) : null}
      </header>

      <div className="sidebar__progress">
        <div><strong>Kelengkapan profil</strong><span>{kelengkapan}%</span></div>
        <div className="sidebar__progress-track" role="progressbar" aria-label="Kelengkapan profil" aria-valuenow={kelengkapan} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${kelengkapan}%` }} /></div>
        <small>{kelengkapan === 100 ? "Data inti dan pendukung sudah terisi." : "Isi data akademik, minat tujuan, dan pengalaman untuk melengkapi profil."}</small>
      </div>

      {pesan ? <p className="notice notice--kecil">{pesan}</p> : null}
      {error ? <p className="error error--kecil">⚠ {error}</p> : null}

      <label className="field">
        <span>Nama</span>
        <input value={form.name} onChange={(e) => ubah("name", e.target.value)} />
      </label>

      <label className="field">
        <span>Email (untuk pengingat deadline)</span>
        <input
          type="email"
          value={form.email ?? ""}
          placeholder="nama@gmail.com — opsional"
          onChange={(e) => ubah("email", e.target.value)}
        />
      </label>

      <div className="sidebar__row">
        <label className="field">
          <span>Status</span>
          <select
            value={form.student_status ?? "mahasiswa"}
            onChange={(e) => ubah("student_status", e.target.value)}
          >
            <option value="siswa_sma">Siswa SMA/SMK</option>
            <option value="mahasiswa">Mahasiswa</option>
            <option value="lulusan">Lulusan</option>
            <option value="profesional">Profesional</option>
          </select>
        </label>
        <label className="field">
          <span>Jenjang dicari</span>
          <select
            value={form.target_degree ?? ""}
            onChange={(e) => ubah("target_degree", e.target.value)}
          >
            <option value="">Otomatis</option>
            <option value="S1">S1</option>
            <option value="S2">S2</option>
            <option value="S3">S3</option>
          </select>
        </label>
      </div>

      <label className="field">
        <span>{form.student_status === "siswa_sma" ? "Sekolah" : "Kampus"}</span>
        <input
          value={form.university ?? ""}
          onChange={(e) => ubah("university", e.target.value)}
        />
      </label>

      <label className="field">
        <span>
          {form.student_status === "siswa_sma"
            ? "Minat jurusan / prodi tujuan"
            : "Jurusan / program studi"}
        </span>
        <input
          value={form.major}
          placeholder="Ilmu Hukum, Sistem Informasi…"
          onChange={(e) => ubah("major", e.target.value)}
        />
      </label>

      <div className="sidebar__row">
        {form.student_status === "siswa_sma" ? null : (
          <label className="field">
            <span>Jenjang</span>
            <select value={form.degree} onChange={(e) => ubah("degree", e.target.value)}>
              {["D3", "D4", "S1", "S2", "S3"].map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
        )}
        {form.student_status === "siswa_sma" ? null : (
          <label className="field">
            <span>Semester</span>
            <input
              type="number"
              min={1}
              max={14}
              value={form.semester ?? 1}
              onChange={(e) => ubah("semester", Number(e.target.value))}
            />
          </label>
        )}
      </div>

      <div className="sidebar__row">
        <label className="field">
          <span>
            {form.student_status === "siswa_sma" ? "Rata-rata rapor (0–100)" : "IPK (0–4)"}
          </span>
          {form.student_status === "siswa_sma" ? (
            <input
              type="number"
              step="1"
              min={0}
              max={100}
              value={form.grade_average ?? ""}
              placeholder="mis. 85"
              onChange={(e) =>
                ubah("grade_average", e.target.value === "" ? null : Number(e.target.value))
              }
            />
          ) : (
            <input
              type="number"
              step="0.01"
              min={0}
              max={4}
              value={form.gpa}
              onChange={(e) => ubah("gpa", Number(e.target.value))}
            />
          )}
        </label>
        <label className="field">
          <span>TOEFL ITP</span>
          <input
            type="number"
            min={0}
            max={677}
            value={form.english_score ?? ""}
            placeholder="opsional"
            onChange={(e) =>
              ubah("english_score", e.target.value === "" ? null : Number(e.target.value))
            }
          />
        </label>
      </div>

      <div className="field profile-field--wide">
        <span>Negara tujuan — boleh lebih dari satu</span>
        {negara.length > 0 ? (
          <div className="country-chips">
            {negara.map((item) => (
              <span key={item} className="country-chip country-chip--kecil">
                {item}
                <button type="button" title="Hapus" onClick={() => hapusNegara(item)}>
                  ×
                </button>
              </span>
            ))}
          </div>
        ) : (
          <p className="blok__kosong">Belum dipilih.</p>
        )}
        <input
          value={negaraBaru}
          placeholder="Tulis negara lalu Enter…"
          onChange={(e) => setNegaraBaru(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") {
              e.preventDefault();
              tambahNegara(negaraBaru);
            }
          }}
        />
        <div className="saran-negara saran-negara--kecil">
          {NEGARA_UMUM.filter(
            (item) => !negara.some((n) => n.toLowerCase() === item.toLowerCase()),
          )
            .slice(0, 6)
            .map((item) => (
              <button key={item} type="button" onClick={() => tambahNegara(item)}>
                + {item}
              </button>
            ))}
        </div>
      </div>

      <div className="field profile-field--wide">
        <span>Bidang minat — pilih dari daftar (maks. {opsiMinat?.maks ?? 5})</span>
        {minatLama.length > 0 ? (
          <p className="minat-picker__peringatan">
            Minat lama “{minatLama.join(", ")}” tidak ada di daftar, silakan pilih ulang.
          </p>
        ) : null}
        <MinatPicker
          value={form.field_interest ?? []}
          options={opsiMinat}
          onChange={(minat) => ubah("field_interest", minat)}
        />
      </div>

      <details className="blok profile-block">
        <summary>
          <span>Keterampilan</span>
          <span className="blok__hitung">{form.skills.length}</span>
        </summary>
        <div className="blok__isi">
          <KeterampilanPicker
            value={form.skills}
            options={opsiSkill}
            onChange={(skills) => ubah("skills", skills)}
          />
        </div>
      </details>

      <details className="blok profile-block">
        <summary>
          <span>Pengalaman &amp; prestasi</span>
          <span className="blok__hitung">{form.experiences.length}</span>
        </summary>
        <div className="blok__isi">
          {form.experiences.length === 0 ? (
            <p className="blok__kosong">
              Belum ada. Organisasi, lomba, kepanitiaan, atau magang menaikkan skor kesiapan.
            </p>
          ) : null}

          {form.experiences.map((item, index) => (
            <div className="kartu-kecil" key={`exp-${index}`}>
              <div className="baris baris--jenis">
                <select
                  value={item.kind}
                  title="Jenis"
                  onChange={(e) =>
                    ubahPengalaman(index, { kind: e.target.value as Experience["kind"] })
                  }
                >
                  {JENIS.map((jenis) => (
                    <option key={jenis.nilai} value={jenis.nilai}>
                      {jenis.label}
                    </option>
                  ))}
                </select>
                <select
                  value={item.level ?? ""}
                  title="Tingkat"
                  onChange={(e) => ubahPengalaman(index, { level: e.target.value || null })}
                >
                  {TINGKAT.map((opsi) => (
                    <option key={opsi.nilai || "kosong"} value={opsi.nilai}>
                      {opsi.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="baris__hapus"
                  title="Hapus"
                  onClick={() => hapusPengalaman(index)}
                >
                  ×
                </button>
              </div>

              <input
                value={item.title}
                placeholder="Nama kegiatan / prestasi"
                onChange={(e) => ubahPengalaman(index, { title: e.target.value })}
              />

              <div className="baris baris--dua">
                <input
                  value={item.role ?? ""}
                  placeholder="Peran / hasil (mis. Juara 2)"
                  onChange={(e) => ubahPengalaman(index, { role: e.target.value || null })}
                />
                <input
                  type="number"
                  min={1990}
                  max={2100}
                  value={item.year ?? ""}
                  placeholder="Tahun"
                  onChange={(e) =>
                    ubahPengalaman(index, {
                      year: e.target.value ? Number(e.target.value) : null,
                    })
                  }
                />
              </div>
            </div>
          ))}

          <button type="button" className="btn--tambah" onClick={tambahPengalaman}>
            + Tambah pengalaman
          </button>
        </div>
      </details>

      <div className={konfirmasi ? "sidebar__footer sidebar__footer--konfirmasi" : "sidebar__footer"}>
        {konfirmasi ? (
          <div className="kunci-konfirmasi" role="alertdialog" aria-label="Konfirmasi simpan profil">
            <p className="kunci-konfirmasi__judul">Kunci profil sekarang?</p>
            <p>
              Setelah disimpan, profil pindah ke atas dan <strong>tidak bisa diubah lagi</strong>.
              Periksa dulu nama, jurusan, IPK, negara tujuan, dan minat.
            </p>
            <div className="kunci-konfirmasi__aksi">
              <button type="button" className="btn btn--kecil" onClick={() => setKonfirmasi(false)}>
                Periksa lagi
              </button>
              <button type="button" className="btn btn--primary" onClick={() => void simpan()}>
                Ya, simpan &amp; kunci
              </button>
            </div>
          </div>
        ) : (
          <>
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy}
              onClick={() => {
                setError(null);
                if (!form.name.trim()) {
                  setError("Nama wajib diisi sebelum profil dikunci.");
                  return;
                }
                setKonfirmasi(true);
              }}
            >
              {busy ? "Menyimpan…" : "Simpan & kunci profil"}
            </button>
            <button
              type="button"
              className="btn btn--kecil"
              disabled={busy}
              onClick={() => void analisis()}
            >
              Analisis
            </button>
          </>
        )}
      </div>
    </section>
  );
}
