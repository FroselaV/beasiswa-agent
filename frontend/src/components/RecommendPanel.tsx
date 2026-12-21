import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { MatchResult, RecommendationResponse, ScholarshipCandidate, SyncStatus } from "../types";
import "./RecommendPanel.css";
import "./RecommendPanel.css";

const KOMPONEN = [
  { key: "gpa", label: "IPK" },
  { key: "field", label: "Bidang" },
  { key: "degree", label: "Jenjang" },
  { key: "country", label: "Negara" },
  { key: "achievement", label: "Prestasi" },
  { key: "deadline", label: "Deadline" },
] as const;

function tanggal(value?: string | null) {
  if (!value) return "Belum tersedia";
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
}

function KartuRekomendasi({ item, rank }: { item: MatchResult; rank: number }) {
  const positives = item.reasons.slice(0, 3);
  const degree = item.degree_levels.length ? item.degree_levels.join(", ") : "Semua jenjang";
  const deadline = item.deadline
    ? `${tanggal(item.deadline)}${item.sisa_hari == null ? "" : ` · ${item.sisa_hari} hari lagi`}`
    : "Deadline belum tersedia";
  const applyUrl = item.apply_url || item.cari_pendaftaran_url;

  return (
    <article className="scout-scholarship-card">
      <div className="scout-scholarship-main">
        <div className="scout-scholarship-title">
          <span className="scout-rank">#{rank}</span>
          <h3>{item.name}</h3>
        </div>
        <p className="scout-provider">{item.provider}<span>·</span>{item.funding || item.benefits?.[0] || "Informasi pendanaan tersedia di situs resmi"}</p>
        <div className="scout-metadata">
          <span><i aria-hidden="true">⌖</i>{item.country || "Negara belum disebut"}</span>
          <span><i aria-hidden="true">▤</i>{degree}</span>
          <span><i aria-hidden="true">◷</i>{deadline}</span>
        </div>
        <div className="scout-score-pills" aria-label="Rincian skor kecocokan">
          {KOMPONEN.map(({ key, label }) => <span key={key}>{label}: <b>{item.breakdown[key] ?? "—"}</b></span>)}
        </div>
        {item.gaps.length > 0 && <p className="scout-gap">Perlu diperhatikan: {item.gaps[0]}</p>}
      </div>

      <aside className="scout-match-side">
        <div className="scout-match-summary">
          <div className="scout-score-ring" style={{ background: `conic-gradient(#d97706 ${Math.max(0, Math.min(100, item.score)) * 3.6}deg, #f1f5f9 0deg)` }} aria-label={`Skor kecocokan ${item.score} dari 100`}>
            <div><strong>{item.score}</strong><span>/100</span></div>
          </div>
          <ul className="scout-reasons">
            {positives.length ? positives.map((reason) => <li key={reason}><span aria-hidden="true">✓</span>{reason}</li>) : <li className="scout-reasons__empty">Belum ada poin kecocokan utama yang tercatat.</li>}
          </ul>
        </div>
        <div className="scout-card-actions">
          {applyUrl ? <a className="scout-apply" href={applyUrl} target="_blank" rel="noreferrer">Cari halaman pendaftaran <span>→</span></a> : <span className="scout-apply scout-apply--disabled">Tautan pendaftaran belum tersedia</span>}
          {item.source_url ? <a className="scout-official" href={item.source_url} target="_blank" rel="noreferrer">Situs resmi</a> : null}
        </div>
      </aside>
    </article>
  );
}

export function RecommendPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [view, setView] = useState<"cocok" | "tinjau">("cocok");
  const [limit, setLimit] = useState(10);
  const [degree, setDegree] = useState("all");
  const [data, setData] = useState<RecommendationResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [kandidat, setKandidat] = useState<ScholarshipCandidate[]>([]);
  const [catalogCount, setCatalogCount] = useState<number | null>(null);
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [deadlines, setDeadlines] = useState<{ name: string; deadline: string; sisa_hari: number }[]>([]);
  const [syncBusy, setSyncBusy] = useState(false);
  const [notifBusy, setNotifBusy] = useState(false);
  const [notifPesan, setNotifPesan] = useState<string | null>(null);
  const [pesanSync, setPesanSync] = useState<string | null>(null);

  async function muatStatus() {
    const [statusResult, candidateResult, deadlineResult, catalogResult] = await Promise.allSettled([
      api.syncStatus(), api.candidates(), api.deadlines(100), api.scholarships(),
    ]);
    if (statusResult.status === "fulfilled") setStatus(statusResult.value);
    if (candidateResult.status === "fulfilled") setKandidat(candidateResult.value);
    if (deadlineResult.status === "fulfilled") setDeadlines(deadlineResult.value.items ?? []);
    if (catalogResult.status === "fulfilled") setCatalogCount(catalogResult.value.length);
  }

  async function hitung(nextLimit = limit, nextDegree = degree) {
    setBusy(true);
    setError(null);
    try {
      setData(await api.recommend(nextLimit === 0 ? null : nextLimit, nextDegree === "all" ? undefined : nextDegree));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menghitung rekomendasi.");
    } finally { setBusy(false); }
  }

  async function cekBeasiswaBaru() {
    setSyncBusy(true);
    setPesanSync("Mencari halaman beasiswa, mengekstrak, dan memvalidasi. Proses ini biasanya perlu beberapa saat.");
    try {
      const result = await api.syncNow();
      setPesanSync(result.ok
        ? `${result.pages_fetched ?? 0} halaman diperiksa · ${result.candidates_new ?? 0} kandidat baru · ${result.pending_total ?? 0} menunggu tinjauan.`
        : `Gagal: ${result.error ?? "Pengecekan katalog tidak berhasil."}`);
      await muatStatus();
    } catch (cause) {
      setPesanSync(cause instanceof Error ? cause.message : "Gagal mengecek beasiswa baru.");
    } finally { setSyncBusy(false); }
  }

  async function putuskan(id: string, setujui: boolean) {
    try {
      if (setujui) await api.approveCandidate(id);
      else await api.rejectCandidate(id);
      await muatStatus();
      if (setujui) await hitung();
    } catch (cause) {
      setPesanSync(cause instanceof Error ? cause.message : "Gagal memproses kandidat.");
    }
  }

  async function kirimPengingat() {
    setNotifBusy(true); setNotifPesan(null);
    try {
      const result = await api.sendScholarshipNotif();
      if (result.action === "no_email") setNotifPesan("Email belum diisi di profil, jadi pengingat tidak bisa dikirim.");
      else if (result.action === "no_candidates") setNotifPesan("Tidak ada beasiswa dalam jendela H-7 / H-3 saat ini.");
      else if (result.status_smtp === "belum_dikonfigurasi") setNotifPesan(`${result.jumlah} pengingat disiapkan, tetapi SMTP belum diatur untuk mengirim email.`);
      else setNotifPesan(`${result.terkirim} pengingat terkirim ke ${result.penerima}.`);
    } catch (cause) {
      setNotifPesan(cause instanceof Error ? cause.message : "Gagal mengirim pengingat.");
    } finally { setNotifBusy(false); }
  }

  useEffect(() => { void muatStatus(); }, []);
  useEffect(() => { if (refreshKey > 0) void hitung(); /* profil berubah */ }, [refreshKey]);

  const upcoming = deadlines.filter((item) => item.sisa_hari >= 0).sort((a, b) => a.sisa_hari - b.sisa_hari)[0];
  const totalShown = data?.matches.length ?? 0;
  const scoreName = limit === 0 ? "Semua hasil" : `Top ${limit}`;

  return (
    <div className="scout-page">
      <header className="scout-header">
        <div className="scout-header__identity">
          <span className="scout-avatar"><img src="/agents/agenbeasiswa.png" alt="" /></span>
          <div><span className="scout-eyebrow">AGEN SCOUT</span><h2>Rekomendasi Beasiswa</h2><p>Skor kecocokan berdasarkan profil, IPK, bidang minat, jenjang, negara tujuan, prestasi, dan tenggat.</p></div>
        </div>
        <div className="scout-header__controls">
          <div className="scout-run-meta">Content-Based + Weighted Scoring <span>·</span> Run: {data?.run_id ?? "Belum dihitung"}</div>
          <div className="scout-header__buttons">
            <button className="scout-button scout-button--outline" type="button" disabled={syncBusy} onClick={() => void cekBeasiswaBaru()}>{syncBusy ? "Mengecek…" : "Cek beasiswa baru"}</button>
            <button className="scout-button scout-button--outline" type="button" disabled={notifBusy} onClick={() => void kirimPengingat()}>{notifBusy ? "Mengirim…" : "🔔 Kirim pengingat"}</button>
            <button className="scout-button scout-button--primary" type="button" disabled={busy} onClick={() => void hitung()}>{busy ? "Menghitung…" : "Hitung rekomendasi"}</button>
          </div>
        </div>
      </header>

      {error && <p className="scout-feedback scout-feedback--error" role="alert">{error}</p>}
      {pesanSync && <p className="scout-feedback" role="status">{pesanSync}</p>}
      {notifPesan && <p className="scout-feedback" role="status">{notifPesan}</p>}

      <section className="scout-kpis" aria-label="Ringkasan beasiswa">
        <article><span>Total katalog</span><strong>{catalogCount ?? data?.total_katalog ?? "—"}<small> beasiswa</small></strong><p>{data?.ditutup ? `${data.ditutup} dilewati karena tutup` : "Peluang dari katalog beasiswa"}</p></article>
        <article><span>Direkomendasikan</span><strong>{data?.action === "profile_incomplete" ? "Profil belum lengkap" : scoreName}</strong><p>{data?.action === "profile_incomplete" ? "Lengkapi profil untuk memulai" : data ? `${data.count} hasil sesuai profil kamu` : "Hasil akan dihitung dari profilmu"}</p></article>
        <article className="scout-kpi--pending"><span>Menunggu tinjauan</span><strong>{kandidat.length}<small> beasiswa baru</small></strong><p><b>{kandidat.length} baru</b><span>Dari sumber resmi</span></p></article>
        <article><span>Deadline terdekat</span><strong>{upcoming ? `${upcoming.sisa_hari} hari lagi` : "—"}</strong><p>{upcoming ? `${upcoming.name} · ${tanggal(upcoming.deadline)}` : "Tidak ada deadline mendatang"}</p></article>
      </section>

      <section className="scout-results-shell">
        <div className="scout-control-bar">
          <nav className="scout-tabs" aria-label="Tampilan rekomendasi">
            <button type="button" className={view === "cocok" ? "is-active" : ""} aria-current={view === "cocok" ? "page" : undefined} onClick={() => setView("cocok")}>Untuk Kamu</button>
            <button type="button" className={view === "tinjau" ? "is-active" : ""} aria-current={view === "tinjau" ? "page" : undefined} onClick={() => setView("tinjau")}>Tinjau Beasiswa Baru <b>{kandidat.length}</b></button>
          </nav>
          {view === "cocok" && <div className="scout-filters">
            <label><span className="sr-only">Jumlah rekomendasi</span><select value={limit} onChange={(event) => { const value = Number(event.target.value); setLimit(value); if (data) void hitung(value, degree); }}><option value={5}>Top 5</option><option value={10}>Top 10</option><option value={20}>Top 20</option><option value={0}>Semua hasil</option></select></label>
            <label><span className="sr-only">Filter jenjang</span><select value={degree} onChange={(event) => { const value = event.target.value; setDegree(value); if (data) void hitung(limit, value); }}><option value="all">Semua jenjang</option><option value="D3">D3</option><option value="D4">D4</option><option value="S1">S1</option><option value="S2">S2</option><option value="S3">S3</option></select></label>
          </div>}
        </div>

        {view === "cocok" ? <div className="scout-results">
          {busy && <div className="scout-empty"><span className="scout-spinner" /><strong>Menghitung kecocokan profil</strong><p>Agent Scout sedang mengurutkan peluang beasiswa untukmu.</p></div>}
          {!busy && !data && <div className="scout-empty"><span className="scout-empty__mark">✦</span><strong>Mulai dengan menghitung rekomendasi</strong><p>Hasil akan memakai data profilmu dan informasi beasiswa di katalog.</p><button className="scout-button scout-button--primary" type="button" onClick={() => void hitung()}>Hitung rekomendasi</button></div>}
          {!busy && data?.action === "profile_incomplete" && <div className="scout-empty"><span className="scout-empty__mark">◎</span><strong>Lengkapi profil untuk rekomendasi yang personal</strong><p>Tambahkan jurusan, IPK, bidang minat, negara tujuan, atau pengalaman di tab Profil.</p></div>}
          {!busy && data && data.action !== "profile_incomplete" && data.matches.length === 0 && <div className="scout-empty"><span className="scout-empty__mark">⌕</span><strong>Belum ada beasiswa yang cocok</strong><p>Coba jenjang lain atau perbarui profil dan pilihan tujuanmu.</p></div>}
          {!busy && data && data.matches.length > 0 && <>
            <div className="scout-result-summary"><div><strong>{data.count} rekomendasi</strong><span>{data.total_katalog ?? data.count} beasiswa di katalog{data.ditutup ? ` · ${data.ditutup} tutup` : ""}</span></div><span>{data.run_id ? `Run ${data.run_id}` : "Hasil terbaru"}</span></div>
            <div className="scout-scholarship-list">{data.matches.map((item, index) => <KartuRekomendasi item={item} rank={index + 1} key={item.id} />)}</div>
            <footer className="scout-footer">Menampilkan {totalShown} dari {limit === 0 ? data.count : Math.min(limit, data.count)} rekomendasi teratas <span>·</span> Data katalog diperbarui secara berkala</footer>
          </>}
        </div> : <section className="scout-review" aria-labelledby="scout-review-title">
          <header className="scout-review__head"><div><span className="scout-eyebrow">TINJAUAN KATALOG</span><h3 id="scout-review-title">Beasiswa baru dari sumber resmi</h3><p>Periksa sumber dan detailnya sebelum menyetujui. Beasiswa yang disetujui akan ikut dihitung dalam rekomendasi.</p></div><span className="scout-review__count">{kandidat.length} menunggu</span></header>
          <div className="scout-candidates">{kandidat.length ? kandidat.map((item) => <article className="scout-candidate" key={item.id}><div><h4>{item.name}</h4><p>{item.provider}<span>·</span>{item.country ?? "Negara belum diketahui"}</p><small>Deadline {item.deadline ? tanggal(item.deadline) : "belum tersedia"}<span>·</span>IPK minimum {item.min_gpa ?? "—"}</small></div><div className="scout-candidate__actions">{item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">Lihat sumber ↗</a>}<button type="button" onClick={() => void putuskan(item.id, false)}>Tolak</button><button className="scout-button--primary" type="button" onClick={() => void putuskan(item.id, true)}>Setujui</button></div></article>) : <div className="scout-empty scout-empty--review"><span className="scout-empty__mark">✓</span><strong>Belum ada kandidat untuk ditinjau</strong><p>Gunakan tombol “Cek beasiswa baru” untuk mencari kandidat dari sumber resmi.</p></div>}</div>
          {status && <p className="scout-sync-meta">Katalog terakhir dicek: {status.last_sync ? status.last_sync.replace("T", " ") : "belum pernah"} <span>·</span> {status.sources} sumber resmi <span>·</span> TTL {status.ttl_hours} jam</p>}
        </section>}
      </section>
    </div>
  );
}
