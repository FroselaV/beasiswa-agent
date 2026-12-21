import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { DevelopmentResource, ProfileAnalysis } from "../types";

interface Props {
  analysis: ProfileAnalysis | null;
  busy: boolean;
  /** Jurusan dari profil; sumber belajar dimuat ulang bila berubah. */
  profileMajor?: string | null;
  /** Bidang minat dari profil (dipisah koma). */
  profileMinat?: string[] | null;
  onRefresh: () => void;
}

const LABEL_JENIS: Record<string, string> = {
  kursus: "Kursus",
  pelatihan: "Pelatihan",
  sertifikasi: "Sertifikasi",
  lomba: "Lomba",
  beasiswa_riset: "Magang/Riset",
  lainnya: "Lainnya",
};

const META_SKOR: Record<string, { label: string; bobot: string }> = {
  gpa: { label: "IPK / akademik", bobot: "35%" },
  prestasi: { label: "Prestasi", bobot: "25%" },
  keterampilan: { label: "Keterampilan", bobot: "20%" },
  bahasa: { label: "Bahasa Inggris", bobot: "10%" },
  organisasi: { label: "Organisasi", bobot: "10%" },
};

/**
 * Bagian kursus/pelatihan hasil pencarian internet.
 *
 * Cache disimpan per jurusan, jadi daftar ini ikut berubah begitu jurusan di
 * profil diganti -- tanpa perlu menekan "Cari di internet" lagi. Pencarian BARU
 * tetap lewat tombol karena memakai kuota Tavily.
 */
function SumberBelajar({
  jurusan,
  minat,
}: {
  jurusan?: string | null;
  minat?: string | null;
}) {
  const [items, setItems] = useState<DevelopmentResource[]>([]);
  const [itemsMinat, setItemsMinat] = useState<DevelopmentResource[]>([]);
  const [cari, setCari] = useState(false);
  const [pesan, setPesan] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function muat() {
    try {
      const hasil = await api.resources(12, jurusan, minat);
      setItems(hasil.items ?? []);
      setItemsMinat(hasil.minat_items ?? []);
    } catch {
      /* cache opsional */
    }
  }

  useEffect(() => {
    void muat();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jurusan, minat]);

  async function cariSekarang() {
    setCari(true);
    setError(null);
    setPesan("Mencari kursus, pelatihan, sertifikasi, dan lomba sesuai profilmu…");
    try {
      const hasil = await api.searchResources(8);
      if (hasil.error) {
        setError(hasil.error);
        setPesan(null);
      } else {
        setItems(hasil.items ?? []);
        setItemsMinat(hasil.minat_items ?? []);
        setPesan(
          `${hasil.count ?? 0} sumber jurusan dan ${hasil.minat_count ?? 0} ` +
            `sumber minat ditemukan dari internet.`,
        );
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Pencarian gagal.");
      setPesan(null);
    } finally {
      setCari(false);
    }
  }

  return (
    <div className="sumber">
      <div className="sumber__head">
        <div>
          <h4>Kursus, sertifikasi &amp; lomba dari internet</h4>
          <p className="muted">
            {jurusan ? `Untuk jurusan ${jurusan}. ` : ""}
            Semua tautan <strong>belum diverifikasi</strong> — periksa sendiri
            sebelum mendaftar.
          </p>
        </div>
        <button
          type="button"
          className="btn"
          disabled={cari}
          onClick={() => void cariSekarang()}
        >
          {cari ? "Mencari…" : "Cari di internet"}
        </button>
      </div>

      {pesan ? <p className="notice notice--kecil">{pesan}</p> : null}
      {items.length > 0 || itemsMinat.length > 0 ? (
        <p className="muted sumber__catatan">
          {items.length} sumber jurusan{jurusan ? ` (${jurusan})` : ""}
          {itemsMinat.length > 0 ? ` · ${itemsMinat.length} sumber minat` : ""}.
        </p>
      ) : null}
      {error ? <p className="error error--kecil">⚠ {error}</p> : null}

      {items.length === 0 && itemsMinat.length === 0 && !cari ? (
        <p className="muted">
          Belum ada sumber untuk {jurusan ? `jurusan ${jurusan}` : "jurusanmu"}
          {minat ? ` maupun minat ${minat}` : ""}. Tekan “Cari di internet” untuk
          mencarikan kursus, sertifikasi, dan lomba — hasilnya disimpan terpisah per
          jurusan dan per minat.
        </p>
      ) : null}

      {itemsMinat.length > 0 ? (
        <>
          <h5 className="sumber__sub">Sesuai minat: {minat}</h5>
          <div className="list">
            {itemsMinat.map((item) => (
              <article className="card card--tight" key={`minat-${item.url}`}>
                <div className="card__top">
                  <h4>{item.title}</h4>
                  <span className="chip chip--ok">
                    {LABEL_JENIS[item.kind ?? "lainnya"] ?? "Lainnya"}
                  </span>
                </div>
                {item.snippet ? <p className="muted">{item.snippet}</p> : null}
                <div className="card__actions">
                  <a href={item.url} target="_blank" rel="noreferrer" className="link">
                    Buka tautan
                  </a>
                  <span className="muted sumber__url">{item.url}</span>
                </div>
              </article>
            ))}
          </div>
        </>
      ) : null}

      {items.length > 0 ? (
        <>
          <h5 className="sumber__sub">
            Sesuai jurusan{jurusan ? `: ${jurusan}` : ""}
          </h5>
          <div className="list">
          {items.map((item) => (
            <article className="card card--tight" key={item.url}>
              <div className="card__top">
                <h4>{item.title}</h4>
                <span className="chip">{LABEL_JENIS[item.kind ?? "lainnya"] ?? "Lainnya"}</span>
              </div>
              {item.snippet ? <p className="muted">{item.snippet}</p> : null}
              <div className="card__actions">
                <a href={item.url} target="_blank" rel="noreferrer" className="link">
                  Buka tautan
                </a>
                <span className="muted sumber__url">{item.url}</span>
              </div>
            </article>
          ))}
          </div>
        </>
      ) : null}
    </div>
  );
}

/** Tab Analisis: rincian kekuatan, kelemahan, celah, rencana, dan sumber belajar. */
export function AnalysisPanel({
  analysis,
  busy,
  profileMajor,
  profileMinat,
  onRefresh,
}: Props) {
  const minatDigabung = (profileMinat ?? []).filter(Boolean).join(", ") || null;
  if (!analysis) {
    return (
      <section className="panel analysis-page analysis-page--empty">
        <header className="panel__head">
          <div className="agent-tab-heading">
            <img src="/agents/agenprofile.png" alt="" />
            <div><span className="agent-tab-heading__eyebrow">AGEN NAVIA</span>
            <h2>Analisis Profil</h2>
            <p className="muted">
              Isi profil di panel kiri lalu tekan <strong>Analisis</strong>. Skor kesiapan,
              kekuatan, kelemahan, dan rencana pengembangan akan muncul di sini.
            </p></div>
          </div>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={onRefresh}
          >
            {busy ? "Menganalisis…" : "Analisis sekarang"}
          </button>
        </header>

        <SumberBelajar jurusan={profileMajor} minat={minatDigabung} />
      </section>
    );
  }

  return (
    <section className="panel analysis-page analysis-page--ready">
      <header className="panel__head">
        <div className="agent-tab-heading">
          <img src="/agents/agenprofile.png" alt="" />
          <div><span className="agent-tab-heading__eyebrow">AGEN NAVIA</span>
          <h2>Analisis Profil</h2>
          <p className="muted">{analysis.summary}</p>
          </div>
        </div>
        <div className="panel__actions">
          <div className="score">
            <strong>{analysis.readiness_score}</strong>
            <span>/100 kesiapan</span>
          </div>
          <button type="button" className="btn" disabled={busy} onClick={onRefresh}>
            {busy ? "Memperbarui…" : "Perbarui"}
          </button>
        </div>
      </header>

      <div className="analysis-totals">
        <article><span className="analysis-totals__mark analysis-totals__mark--good">+</span><div><strong>{analysis.strengths.length}</strong><small>Kekuatan profil</small></div></article>
        <article><span className="analysis-totals__mark analysis-totals__mark--attention">↗</span><div><strong>{analysis.weaknesses.length}</strong><small>Area peningkatan</small></div></article>
        <article><span className="analysis-totals__mark analysis-totals__mark--neutral">◇</span><div><strong>{analysis.skill_gaps.length}</strong><small>Celah keterampilan</small></div></article>
        <article><span className="analysis-totals__mark analysis-totals__mark--plan">→</span><div><strong>{analysis.development.length}</strong><small>Langkah disarankan</small></div></article>
      </div>

      {analysis.komponen_skor ? (
        <section className="analysis-breakdown">
          <div className="analysis-breakdown__head"><div><span className="analysis-kicker">RINCIAN SKOR</span><h3>Aspek yang membentuk kesiapan</h3></div><span>Nilai 0–100 · kontribusi berbobot</span></div>
          <div className="analysis-breakdown__grid">
            {Object.entries(analysis.komponen_skor).map(([kunci, nilai]) => {
              const meta = META_SKOR[kunci] ?? { label: kunci, bobot: "" };
              return <article className="analysis-component" key={kunci}>
                <div className="analysis-component__top"><strong>{meta.label}</strong><span>{Math.round(nilai)}<small>/100</small></span></div>
                <div className="analysis-meter"><i style={{ width: `${Math.max(0, Math.min(100, nilai))}%` }} /></div>
                <small className="analysis-component__weight">Bobot penilaian {meta.bobot}</small>
              </article>;
            })}
          </div>
        </section>
      ) : null}

      <div className="grid grid--2 analysis-points">
        <div>
          <h4>Kekuatan</h4>
          <ul className="list--plain list--ok">
            {analysis.strengths.length === 0 ? (
              <li className="muted">Belum ada yang menonjol.</li>
            ) : (
              analysis.strengths.map((item) => <li key={item}>✓ {item}</li>)
            )}
          </ul>
        </div>
        <div>
          <h4>Perlu diperbaiki</h4>
          <ul className="list--plain list--warn">
            {analysis.weaknesses.length === 0 ? (
              <li className="muted">Tidak ada catatan.</li>
            ) : (
              analysis.weaknesses.map((item) => <li key={item}>! {item}</li>)
            )}
          </ul>
        </div>
      </div>

      <h4>Celah keterampilan</h4>
      {analysis.skill_gaps.length === 0 ? (
        <p className="muted">Tidak ada celah yang terdeteksi.</p>
      ) : (
        <div className="chips">
          {analysis.skill_gaps.map((item) => (
            <span key={item} className="chip chip--warn">
              {item}
            </span>
          ))}
        </div>
      )}

      <h4>Rencana pengembangan</h4>
      <div className="list analysis-plan">
        {analysis.development.map((item) => (
          <article className="card card--tight" key={item.activity}>
            <div className="card__top">
              <h4>{item.activity}</h4>
              <span className={`chip chip--${item.priority}`}>{item.priority}</span>
            </div>
            <p className="muted">
              {item.kind} · target {item.target ?? "-"} · {item.reason}
            </p>
          </article>
        ))}
      </div>

      <SumberBelajar jurusan={profileMajor} minat={minatDigabung} />
    </section>
  );
}
