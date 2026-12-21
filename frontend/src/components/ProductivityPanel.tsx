import { useEffect, useMemo, useState, type FormEvent } from "react";

import { api } from "../api/client";
import type { ActivityItem, ConflictItem, ReminderItem, SaranItem, ScheduleDay } from "../types";
import "./ProductivityPanel.css";

const JENIS = [
  { nilai: "akademik", label: "Akademik (kuliah)" },
  { nilai: "organisasi", label: "Organisasi" },
  { nilai: "pribadi", label: "Pribadi" },
  { nilai: "lainnya", label: "Lainnya" },
];
const KEPENTINGAN = [1, 2, 3, 4, 5];
const NAMA_KEPENTINGAN = ["Sangat rendah", "Rendah", "Sedang", "Tinggi", "Sangat tinggi"];
type Filter = "semua" | "akademik" | "organisasi" | "pribadi" | "selesai";

const jenisLabel = (jenis: string) => JENIS.find((item) => item.nilai === jenis)?.label.split(" (")[0] ?? jenis;

function jadwalTanggal(value: string) {
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "short" });
}

function statusTenggat(item: ActivityItem) {
  if (item.terlambat) return { label: "Terlambat", tone: "late" };
  if (item.sisa_hari == null) return { label: "Tanpa tenggat", tone: "neutral" };
  if (item.sisa_hari <= 1) return { label: "Hari ini / besok", tone: "late" };
  if (item.sisa_hari <= 7) return { label: `${Math.ceil(item.sisa_hari)} hari lagi`, tone: "soon" };
  return { label: `${Math.ceil(item.sisa_hari)} hari lagi`, tone: "neutral" };
}

interface Props { refreshKey?: number }

/** Tab Jadwal: kelola kegiatan, prioritas, bentrokan, dan pengingat tenggat. */
export function ProductivityPanel({ refreshKey }: Props) {
  const [nama, setNama] = useState("");
  const [jenis, setJenis] = useState("akademik");
  const [mulai, setMulai] = useState("");
  const [selesai, setSelesai] = useState("");
  const [tenggat, setTenggat] = useState("");
  const [kepentingan, setKepentingan] = useState(3);
  const [simpanBusy, setSimpanBusy] = useState(false);
  const [notifBusy, setNotifBusy] = useState(false);
  const [muatBusy, setMuatBusy] = useState(true);
  const [pesan, setPesan] = useState<string | null>(null);
  const [notifPesan, setNotifPesan] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kegiatan, setKegiatan] = useState<ActivityItem[]>([]);
  const [prioritas, setPrioritas] = useState<ActivityItem[]>([]);
  const [bentrok, setBentrok] = useState<ConflictItem[]>([]);
  const [saran, setSaran] = useState<SaranItem[]>([]);
  const [jadwal, setJadwal] = useState<ScheduleDay[]>([]);
  const [pengingat, setPengingat] = useState<ReminderItem[]>([]);
  const [filter, setFilter] = useState<Filter>("semua");

  async function muatSemua() {
    setMuatBusy(true);
    try {
      const [daftar, urut, bentrokData, jadwalData, ingat] = await Promise.all([
        api.activities(100, false),
        api.activityPriority(100),
        api.activityConflicts(),
        api.activitySchedule(7),
        api.activityReminders(7),
      ]);
      setKegiatan(daftar.items ?? []);
      setPrioritas(urut.items ?? []);
      setBentrok(bentrokData.conflicts ?? []);
      setSaran(bentrokData.saran ?? []);
      setJadwal(jadwalData.jadwal ?? []);
      setPengingat(ingat.items ?? []);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal memuat jadwal.");
    } finally {
      setMuatBusy(false);
    }
  }

  useEffect(() => { void muatSemua(); }, [refreshKey]);

  async function tambah(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (nama.trim().length < 3) {
      setError("Nama kegiatan minimal 3 huruf.");
      return;
    }
    setSimpanBusy(true);
    setError(null);
    setPesan(null);
    try {
      await api.createActivity({
        nama: nama.trim(), jenis, mulai: mulai || null, selesai: selesai || null,
        tenggat: tenggat || (mulai ? mulai.slice(0, 10) : null), kepentingan,
      });
      setNama(""); setMulai(""); setSelesai(""); setTenggat("");
      setPesan("Kegiatan berhasil disimpan dan masuk ke daftar prioritas.");
      await muatSemua();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menyimpan kegiatan.");
    } finally {
      setSimpanBusy(false);
    }
  }

  async function selesaikan(id: string) {
    try { await api.finishActivity(id); await muatSemua(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Gagal menandai kegiatan selesai."); }
  }

  async function hapus(id: string) {
    try { await api.deleteActivity(id); await muatSemua(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Gagal menghapus kegiatan."); }
  }

  async function kirimPengingat() {
    setNotifBusy(true); setNotifPesan(null);
    try {
      const hasil = await api.sendActivityNotif();
      if (hasil.action === "no_email") setNotifPesan("Tambahkan email pada profil agar pengingat bisa dikirim.");
      else if (hasil.action === "no_candidates") setNotifPesan("Belum ada tenggat dalam rentang pengingat H-7.");
      else if (hasil.status_smtp === "belum_dikonfigurasi") setNotifPesan(`${hasil.jumlah} pengingat disiapkan. SMTP belum diatur, jadi email belum dikirim.`);
      else setNotifPesan(`${hasil.terkirim} pengingat terkirim ke ${hasil.penerima}.`);
    } catch (cause) {
      setNotifPesan(cause instanceof Error ? cause.message : "Gagal mengirim pengingat.");
    } finally { setNotifBusy(false); }
  }

  const aktif = useMemo(() => kegiatan.filter((item) => !item.selesai_dikerjakan), [kegiatan]);
  const selesaiItems = useMemo(() => kegiatan.filter((item) => item.selesai_dikerjakan), [kegiatan]);
  const teratas = prioritas[0] ?? [...aktif].sort((a, b) => b.skor_prioritas - a.skor_prioritas)[0];
  const skorTertinggi = [...aktif].sort((a, b) => b.skor_prioritas - a.skor_prioritas)[0];
  const segera = aktif.filter((item) => item.sisa_hari != null && item.sisa_hari <= 1).length;
  const hasilFilter = filter === "selesai"
    ? selesaiItems
    : filter === "semua" ? aktif : aktif.filter((item) => item.jenis === filter);
  const filters: { id: Filter; label: string; count: number }[] = [
    { id: "semua", label: "Semua", count: aktif.length },
    { id: "akademik", label: "Akademik", count: aktif.filter((item) => item.jenis === "akademik").length },
    { id: "organisasi", label: "Organisasi", count: aktif.filter((item) => item.jenis === "organisasi").length },
    { id: "pribadi", label: "Pribadi", count: aktif.filter((item) => item.jenis === "pribadi").length },
    { id: "selesai", label: "Selesai", count: selesaiItems.length },
  ];

  return (
    <section className="productivity-page">
      <header className="productivity-head">
        <div className="productivity-head__main">
          <img className="productivity-avatar productivity-avatar--image" src="/agents/agenjadwal.png" alt="" />
          <div>
            <span className="productivity-eyebrow">AGEN TEMPO</span>
            <h2>Produktivitas &amp; Manajemen Waktu</h2>
            <p>Catat kegiatan kuliah, tugas, organisasi, dan pribadi. Sistem menghitung prioritas, mendeteksi bentrokan jadwal, dan mengingatkan tenggat yang mendekat.</p>
          </div>
        </div>
        <div className="productivity-meta"><span>Sistem LangGraph</span><b>Router → Agent + Tools</b><i /> <span>Database SQLite</span></div>
      </header>

      {error ? <p className="productivity-message productivity-message--error" role="alert">{error}</p> : null}
      {pesan ? <p className="productivity-message productivity-message--ok" role="status">{pesan}</p> : null}

      <section className="productivity-kpis" aria-label="Ringkasan kegiatan">
        <article className="productivity-kpi"><span className="productivity-kpi__label">Total kegiatan</span><strong>{muatBusy ? "—" : `${aktif.length} Aktif`}</strong><small>Semua kegiatan</small></article>
        <article className="productivity-kpi"><span className="productivity-kpi__label">Prioritas hari ini</span><strong>{muatBusy ? "—" : segera ? `${segera} Tugas Utama` : teratas ? "Ada prioritas" : "Belum ada"}</strong><small>{teratas ? `${teratas.nama} · Skor ${teratas.skor_prioritas}${teratas.tenggat ? ` · Tenggat ${teratas.tenggat}` : ""}` : "Kegiatan mendesak akan tampil di sini"}</small></article>
        <article className="productivity-kpi"><span className="productivity-kpi__label">Skor tertinggi</span><strong>{muatBusy ? "—" : skorTertinggi ? skorTertinggi.skor_prioritas : "—"}</strong><small>{skorTertinggi ? `${skorTertinggi.nama} · Urgensi ${skorTertinggi.urgensi}/5` : "Belum ada skor prioritas"}</small></article>
        <article className="productivity-kpi productivity-kpi--status"><span className="productivity-kpi__label">Status jadwal</span><strong className={muatBusy ? "" : bentrok.length ? "is-conflict" : "is-safe"}>{muatBusy ? "Memeriksa…" : bentrok.length ? "Perlu ditinjau" : "Aman"}</strong><small>{muatBusy ? "Memeriksa bentrokan jadwal" : bentrok.length === 0 ? "✓ Tidak ada bentrok" : `${bentrok.length} bentrok jadwal ditemukan`}</small></article>
      </section>

      <section className="productivity-form-card">
        <div className="productivity-section-heading"><div><span className="productivity-eyebrow">CATAT RENCANA</span><h3>Tambah kegiatan baru</h3></div><span className="productivity-hint">Isi waktu yang tersedia</span></div>
        <form className="productivity-form" onSubmit={(event) => void tambah(event)}>
          <label className="productivity-field productivity-field--name"><span>Nama kegiatan</span><input value={nama} onChange={(event) => setNama(event.target.value)} placeholder="Mis. Tugas Statistika Bab 4" required minLength={3} /></label>
          <label className="productivity-field"><span>Jenis kegiatan</span><select value={jenis} onChange={(event) => setJenis(event.target.value)}>{JENIS.map((item) => <option key={item.nilai} value={item.nilai}>{item.label}</option>)}</select></label>
          <label className="productivity-field"><span>Mulai</span><input type="datetime-local" value={mulai} onChange={(event) => setMulai(event.target.value)} /></label>
          <label className="productivity-field"><span>Selesai</span><input type="datetime-local" value={selesai} onChange={(event) => setSelesai(event.target.value)} /></label>
          <label className="productivity-field"><span>Tenggat</span><input type="date" value={tenggat} onChange={(event) => setTenggat(event.target.value)} /></label>
          <label className="productivity-field"><span>Kepentingan</span><select value={kepentingan} onChange={(event) => setKepentingan(Number(event.target.value))}>{KEPENTINGAN.map((nilai) => <option key={nilai} value={nilai}>{nilai} — {NAMA_KEPENTINGAN[nilai - 1]}</option>)}</select></label>
          <button className="productivity-save" type="submit" disabled={simpanBusy}>{simpanBusy ? "Menyimpan…" : "+ Simpan kegiatan"}</button>
        </form>
      </section>

      <div className="productivity-columns">
        <section className="productivity-card productivity-activity-card">
          <header className="productivity-section-heading"><div><span className="productivity-eyebrow">DAFTAR &amp; PRIORITAS</span><h3>Kegiatanmu</h3></div><span className="productivity-count">{aktif.length} aktif</span></header>
          <div className="productivity-filters" role="tablist" aria-label="Filter kegiatan">
            {filters.map((item) => <button key={item.id} type="button" role="tab" aria-selected={filter === item.id} className={filter === item.id ? "is-active" : ""} onClick={() => setFilter(item.id)}>{item.label}<span>{item.count}</span></button>)}
          </div>
          {muatBusy ? <p className="productivity-empty">Memuat kegiatan…</p> : hasilFilter.length === 0 ? <div className="productivity-empty"><span className="productivity-empty__icon">✓</span><strong>{filter === "selesai" ? "Belum ada kegiatan selesai" : filter === "semua" ? "Jadwalmu masih kosong" : `Belum ada kegiatan ${filters.find((item) => item.id === filter)?.label.toLowerCase()}`}</strong><p>Tambahkan kegiatan di atas agar prioritas dan tenggatnya muncul di sini.</p></div> : (
            <div className="productivity-activity-list">
              {hasilFilter.map((item) => {
                const due = statusTenggat(item);
                return <article className={`productivity-activity${item.selesai_dikerjakan ? " is-done" : ""}`} key={item.id}>
                  <div className="productivity-score"><strong>{item.skor_prioritas}</strong><span>SKOR</span></div>
                  <div className="productivity-activity__body">
                    <div className="productivity-activity__title"><h4>{item.nama}</h4><span className="productivity-type">{jenisLabel(item.jenis)}</span><span className={`productivity-due productivity-due--${item.selesai_dikerjakan ? "done" : due.tone}`}>{item.selesai_dikerjakan ? "Selesai" : due.label}</span></div>
                    <p className="productivity-activity__dates">{item.mulai ? `Mulai ${item.mulai}` : "Waktu belum ditentukan"}{item.tenggat ? ` · Tenggat ${item.tenggat}` : ""}</p>
                    <p className="productivity-activity__priority">Kepentingan {item.label_kepentingan} <span>·</span> Urgensi {item.urgensi}/5 <span>·</span> {item.kuadran}</p>
                    <div className="productivity-activity__actions">{!item.selesai_dikerjakan && <button className="productivity-done" type="button" onClick={() => void selesaikan(item.id)}>✓ Selesai</button>}<button className="productivity-delete" type="button" onClick={() => void hapus(item.id)}>× Hapus</button></div>
                  </div>
                </article>;
              })}
            </div>
          )}
        </section>

        <aside className="productivity-side">
          <section className="productivity-card productivity-schedule-card">
            <header className="productivity-section-heading"><div><span className="productivity-eyebrow">RENCANA MINGGUAN</span><h3>Jadwal 7 hari</h3></div><span className="productivity-count">{jadwal.reduce((total, day) => total + day.kegiatan.length, 0)} kegiatan</span></header>
            {jadwal.length === 0 ? <div className="productivity-empty productivity-empty--compact"><strong>Belum ada jadwal berwaktu</strong><p>Tambahkan waktu mulai dan selesai pada kegiatanmu.</p></div> : <div className="productivity-days">{jadwal.map((hari) => <article className="productivity-day" key={hari.tanggal}><header><strong>{jadwalTanggal(hari.tanggal)}</strong><span>{hari.tanggal}</span></header><div className="productivity-day__items">{hari.kegiatan.map((item) => <div className="productivity-day__item" key={`${hari.tanggal}-${item.jam}-${item.nama}`}><time>{item.jam}<i />{item.selesai}</time><span><strong>{item.nama}</strong><small>{jenisLabel(item.jenis)}</small></span></div>)}</div></article>)}</div>}
            <div className={`productivity-conflict-note${bentrok.length ? " productivity-conflict-note--warn" : ""}`}>{bentrok.length ? <><strong>! {bentrok.length} bentrok jadwal</strong><span>{bentrok[0].pertama} dan {bentrok[0].kedua} bertumpang tindih {bentrok[0].menit_tumpang_tindih} menit.</span></> : <><strong>✓ Tidak ada bentrok jadwal</strong><span>Waktu kegiatanmu tidak saling bertumpang tindih.</span></>}</div>
            {saran.length > 0 && <ul className="productivity-suggestions">{saran.slice(0, 2).map((item) => <li key={`${item.geser}-${item.waktu_baru}`}>Usulan: geser <b>{item.geser}</b> ke {item.waktu_baru}.</li>)}</ul>}
          </section>

          <section className="productivity-card productivity-reminder-card">
            <header className="productivity-section-heading"><div><span className="productivity-eyebrow">PENGINGAT H-7</span><h3>Tenggat mendekat</h3></div><span className="productivity-count">{pengingat.length}</span></header>
            <p className="productivity-reminder-intro">Pengingat dikirim otomatis setiap hari selama 7 hari terakhir sampai hari-H. Pastikan email sudah diisi di profil.</p>
            <button className="productivity-reminder-send" type="button" disabled={notifBusy} onClick={() => void kirimPengingat()}>{notifBusy ? "Mengirim…" : "🔔 Kirim sekarang"}</button>
            {notifPesan && <p className="productivity-reminder-feedback" role="status">{notifPesan}</p>}
            {pengingat.length ? <div className="productivity-reminder-list">{pengingat.map((item: ReminderItem) => <article key={`${item.nama}-${item.tenggat}`}><span className="productivity-reminder-dot" /><div><strong>{item.nama}</strong><small>Tenggat {item.pesan.toLowerCase()}</small></div><b>{item.skor_prioritas}</b></article>)}</div> : <p className="productivity-empty productivity-empty--compact">Belum ada tenggat dalam 7 hari ke depan.</p>}
          </section>
        </aside>
      </div>
    </section>
  );
}
