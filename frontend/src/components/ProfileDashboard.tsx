import { useState } from "react";

import type { StudentProfile } from "../types";
import { ProfileChangeBot } from "./ProfileChangeBot";

interface Props {
  profile: StudentProfile;
  readiness?: number | null;
  busy?: boolean;
  onAnalyze?: () => void;
  /** Profil berubah lewat chatbot perubahan (sudah disetujui pengguna). */
  onChanged?: (student: StudentProfile) => void;
}

const STATUS: Record<string, string> = {
  siswa_sma: "Siswa SMA/SMK",
  mahasiswa: "Mahasiswa",
  lulusan: "Lulusan",
  profesional: "Profesional",
};

const JENIS: Record<string, string> = {
  organisasi: "Organisasi",
  prestasi: "Prestasi",
  kegiatan: "Kegiatan",
  kerja: "Kerja/magang",
  lainnya: "Lainnya",
};

const BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

function inisial(nama: string): string {
  const kata = nama.trim().split(/\s+/).filter(Boolean);
  return (kata[0]?.[0] ?? "?").toUpperCase() + (kata[1]?.[0] ?? "").toUpperCase();
}

function rapikanNama(teks: string): string {
  if (teks !== teks.toLocaleLowerCase("id-ID")) return teks;
  return teks.replace(/\b\p{L}/gu, (huruf) => huruf.toLocaleUpperCase("id-ID"));
}

function tanggal(iso?: string | null): string {
  if (!iso) return "";
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return "";
  return `${t.getDate()} ${BULAN[t.getMonth()]} ${t.getFullYear()}`;
}

function IkonKunci() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="4" y="10" width="16" height="11" rx="2.5" stroke="currentColor" strokeWidth="2.2" />
      <path d="M8 10V7a4 4 0 1 1 8 0v3" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

function Kosong({ teks }: { teks: string }) {
  return <p className="dasbor__kosong">{teks}</p>;
}

/**
 * Ringkasan profil yang sudah disimpan. Tampil di atas sebagai dasbor dan
 * TERKUNCI: tidak ada kontrol untuk mengubah data.
 */
export function ProfileDashboard({ profile, readiness, busy, onAnalyze, onChanged }: Props) {
  const [ubahBuka, setUbahBuka] = useState(false);
  const sma = profile.student_status === "siswa_sma";
  const negara = profile.destination_countries?.length
    ? profile.destination_countries
    : profile.destination_country
      ? [profile.destination_country]
      : [];
  const jenjangDicari = profile.target_degree || "Otomatis";
  const skor = readiness == null ? null : Math.max(0, Math.min(100, readiness));

  const subjudul = [
    STATUS[profile.student_status ?? "mahasiswa"] ?? "Mahasiswa",
    profile.major ? rapikanNama(profile.major) : null,
    sma ? null : `${profile.degree}${profile.semester ? ` · semester ${profile.semester}` : ""}`,
    profile.university || null,
  ].filter(Boolean);

  const angka: { label: string; nilai: string }[] = [
    sma
      ? { label: "Rata-rata rapor", nilai: profile.grade_average != null ? String(profile.grade_average) : "—" }
      : { label: "IPK", nilai: profile.gpa.toFixed(2) },
    { label: "TOEFL ITP", nilai: profile.english_score != null ? String(profile.english_score) : "—" },
    { label: "Jenjang dicari", nilai: jenjangDicari },
  ];

  return (
    <section className="dasbor" aria-label="Profil mahasiswa (terkunci)">
      <div className="dasbor__atas">
        <div className="dasbor__avatar" aria-hidden="true">
          {inisial(profile.name)}
        </div>

        <div className="dasbor__identitas">
          <div className="dasbor__nama">
            <h2>{profile.name}</h2>
            <span className="dasbor__kunci" title="Profil sudah disimpan dan tidak bisa diubah">
              <IkonKunci />
              Terkunci{profile.locked_at ? ` · ${tanggal(profile.locked_at)}` : ""}
            </span>
          </div>
          <p className="dasbor__sub">{subjudul.join(" · ")}</p>
          {profile.email ? <p className="dasbor__email">{profile.email}</p> : null}
        </div>

        <div className="dasbor__aksi">
          {skor !== null ? (
            <div className="dasbor__skor" title="Skor kesiapan beasiswa">
              <div className="dasbor__skor-copy">
                <span>Skor kesiapan</span>
                <strong>{readiness}<small> /100</small></strong>
                <em>{skor >= 85 ? "Profil siap bersaing" : "Lengkapi profil untuk meningkatkan kesiapan"}</em>
              </div>
            </div>
          ) : <div className="dasbor__skor dasbor__skor--kosong"><strong>Belum dianalisis</strong><span>Jalankan analisis profil untuk melihat skor kesiapan.</span></div>}
          <div className="dasbor__tombol">
          {onChanged ? (
            <button
              type="button"
              className={`btn btn--kecil dasbor__ubah ${ubahBuka ? "dasbor__ubah--aktif" : ""}`}
              onClick={() => setUbahBuka((buka) => !buka)}
              aria-expanded={ubahBuka}
            >
              ✎ Ajukan perubahan
            </button>
          ) : null}
          {onAnalyze ? (
            <button type="button" className="btn btn--kecil" disabled={busy} onClick={onAnalyze}>
              {busy ? "Menganalisis…" : "Analisis profil"}
            </button>
          ) : null}
          </div>
        </div>
      </div>

      <div className="dasbor__section-head">
        <div><h3>Ringkasan profil</h3><p>Informasi yang digunakan untuk menyesuaikan rekomendasi beasiswa.</p></div>
        <span>{profile.skills.length} keterampilan <i /> {profile.experiences.length} pengalaman</span>
      </div>

      <div className="dasbor__grid">
        <div className="dasbor__kartu">
          <p className="dasbor__judul"><span className="dasbor__ikon">▤</span>Akademik</p>
          <div className="dasbor__angka">
            {angka.map((item) => (
              <div key={item.label}>
                <span>{item.label}</span>
                <strong>{item.nilai}</strong>
              </div>
            ))}
          </div>
        </div>

        <div className="dasbor__kartu">
          <p className="dasbor__judul"><span className="dasbor__ikon">⌖</span>Tujuan beasiswa</p>
          <div className="dasbor__subbagian">
            <span>Negara tujuan</span>
            {negara.length ? <div className="dasbor__chips">{negara.map((item) => <span key={item} className="dasbor__chip">{rapikanNama(item)}</span>)}</div> : <Kosong teks="Belum dipilih" />}
          </div>
          <div className="dasbor__subbagian">
            <span>Bidang minat</span>
            {profile.field_interest.length ? <div className="dasbor__chips">{profile.field_interest.map((item) => <span key={item} className="dasbor__chip dasbor__chip--minat">{item}</span>)}</div> : <Kosong teks="Belum diisi" />}
          </div>
        </div>

        <div className="dasbor__kartu">
          <p className="dasbor__judul">
            <span className="dasbor__ikon">⌘</span>Keterampilan <span className="dasbor__hitung">{profile.skills.length}</span>
          </p>
          {profile.skills.length ? (
            <ul className="dasbor__skill">
              {profile.skills.map((item) => (
                <li key={item.name}>
                  <span>{item.name}</span>
                  <span className="dasbor__level" aria-label={`level ${item.level} dari 5`}>
                    {[1, 2, 3, 4, 5].map((n) => (
                      <i key={n} className={n <= item.level ? "isi" : ""} />
                    ))}
                    <small>{item.level}/5 · {item.level >= 4 ? "Mahir" : item.level >= 3 ? "Menengah" : "Dasar"}</small>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <Kosong teks="Belum ada keterampilan dicatat" />
          )}
        </div>

        <div className="dasbor__kartu">
          <p className="dasbor__judul">
            <span className="dasbor__ikon">✧</span>Pengalaman &amp; prestasi{" "}
            <span className="dasbor__hitung">{profile.experiences.length}</span>
          </p>
          {profile.experiences.length ? (
            <ul className="dasbor__exp">
              {profile.experiences.map((item, index) => (
                <li key={`${item.title}-${index}`}>
                  <strong>{item.title}</strong>
                  <span>
                    {[JENIS[item.kind] ?? item.kind, item.role, item.level, item.year]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="dasbor__empty"><span className="dasbor__empty-icon">✦</span><strong>Belum ada pengalaman &amp; prestasi</strong><span>Organisasi, lomba, kepanitiaan, atau magang akan tampil di sini. Tambahkan pengalaman untuk membantu meningkatkan skor kesiapan.</span>{onChanged ? <button type="button" className="btn btn--kecil dasbor__tambah" onClick={() => setUbahBuka(true)}><span className="dasbor__tambah-ikon" aria-hidden="true">+</span><span>Tambah Pengalaman / Prestasi</span></button> : null}</div>
          )}
        </div>
      </div>

      {ubahBuka && onChanged ? (
        <ProfileChangeBot onApplied={onChanged} onClose={() => setUbahBuka(false)} />
      ) : null}
    </section>
  );
}
