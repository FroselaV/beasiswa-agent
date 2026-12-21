import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { ActivityItem, ExamHasil, MatchResult, ProgramMatch, StudentProfile } from "../types";

type Props = { profile: StudentProfile | null; readiness: number | null; onNavigate: (tab: string) => void };

function hari(teks?: string | null) {
  if (!teks) return "Tanggal belum tersedia";
  const date = new Date(`${teks.slice(0, 10)}T00:00:00`);
  return Number.isNaN(date.getTime()) ? teks : date.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
}

export function StudentHome({ profile, readiness, onNavigate }: Props) {
  const [matches, setMatches] = useState<MatchResult[]>([]);
  const [deadlines, setDeadlines] = useState<{ name: string; deadline: string; sisa_hari: number }[]>([]);
  const [activities, setActivities] = useState<ActivityItem[]>([]);
  const [activityTotal, setActivityTotal] = useState(0);
  const [exam, setExam] = useState<ExamHasil | null>(null);
  const [programs, setPrograms] = useState<ProgramMatch[]>([]);
  const [finance, setFinance] = useState<{ mata_uang: string; anggaran_bulanan: number; total_terpakai: number; sisa_anggaran: number; rasio_terpakai_persen: number; status: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const profileReady = Boolean(
    profile && (profile.major.trim() || profile.gpa > 0 || profile.field_interest.length ||
      profile.destination_country || (profile.destination_countries?.length ?? 0) > 0 || profile.english_score ||
      profile.experiences.length || profile.skills.length),
  );

  useEffect(() => {
    let aktif = true;
    setLoading(true);
    setMatches([]);
    Promise.allSettled([profileReady ? api.recommend(3) : Promise.resolve(null), api.deadlines(4), api.activities(30), api.activityPriority(5), api.examHistory(1), api.programsForProfile(3), api.financeSummary()]).then((results) => {
      if (!aktif) return;
      if (results[0].status === "fulfilled") setMatches(results[0].value?.matches ?? []);
      if (results[1].status === "fulfilled") setDeadlines(results[1].value.items ?? []);
      if (results[2].status === "fulfilled") setActivityTotal((results[2].value.items ?? []).filter((item) => !item.selesai_dikerjakan).length);
      if (results[3].status === "fulfilled") setActivities((results[3].value.items ?? []).filter((item) => !item.selesai_dikerjakan));
      if (results[4].status === "fulfilled") setExam(results[4].value);
      if (results[5].status === "fulfilled") setPrograms(results[5].value.items ?? []);
      if (results[6].status === "fulfilled") setFinance(results[6].value);
      setLoading(false);
    });
    return () => { aktif = false; };
  }, [profile, profileReady, readiness]);

  const nama = profile?.name?.trim().split(/\s+/)[0] ?? "Mahasiswa";
  const nextExam = exam?.items?.[0];
  const formatUang = (nilai: number, kode: string) => {
    try {
      return new Intl.NumberFormat("id-ID", { style: "currency", currency: kode || "IDR", maximumFractionDigits: 0 }).format(nilai);
    } catch {
      return `${kode || "IDR"} ${new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(nilai)}`;
    }
  };
  const sisaTenggat = (item: ActivityItem) => {
    if (item.terlambat) return "Terlambat";
    if (item.sisa_hari == null) return item.tenggat ? hari(item.tenggat) : "Tanpa tenggat";
    if (item.sisa_hari <= 0) return "Hari ini";
    if (item.sisa_hari < 1.5) return "Besok";
    return `${Math.ceil(item.sisa_hari)} hari lagi`;
  };
  const tabs = [
    { id: "rekomendasi", icon: "✦", title: "Cari beasiswa", body: "Temukan peluang yang sesuai dengan profilmu." },
    { id: "ujian", icon: "◎", title: "Latihan ujian", body: "Asah kemampuan sebelum seleksi beasiswa." },
    { id: "jadwal", icon: "▦", title: "Atur kegiatan", body: "Pantau tugas, prioritas, dan tenggat." },
    { id: "analisis", icon: "↗", title: "Kembangkan profil", body: "Lihat kekuatan dan langkah pengembangan." },
    { id: "kampus", icon: "⌂", title: "Jelajahi kampus", body: "Lihat program studi yang relevan." },
    { id: "keuangan", icon: "◫", title: "Atur keuangan", body: "Pantau anggaran dan dana persiapan." },
  ];

  return (
    <section className="home">
      <div className="home__welcome">
        <div>
          <span className="home__eyebrow">RUANG MAHASISWA</span>
          <h2>Halo, {nama}</h2>
          <p>Pantau persiapan beasiswa, jadwal, dan rencana studimu dari satu tempat.</p>
        </div>
        <button className="home__primary" onClick={() => onNavigate("rekomendasi")}>Jelajahi beasiswa <span>→</span></button>
        <div className="home__orb" aria-hidden="true">✦</div>
      </div>

      <section className="home__stats" aria-label="Ringkasan aktivitas semua agent">
        <article><span className="home__stat-icon home__stat-icon--blue">↗</span><div><small>Kesiapan beasiswa</small><strong>{readiness == null ? "Belum dianalisis" : <>{readiness}<em>/100</em></>}</strong><button onClick={() => onNavigate("analisis")}>{readiness == null ? "Analisis profil →" : "Lihat analisis →"}</button></div></article>
        <article><span className="home__stat-icon home__stat-icon--gold">✦</span><div><small>Beasiswa yang cocok</small><strong>{loading ? "…" : profileReady ? matches.length : "Lengkapi profil"}{profileReady && <em> rekomendasi</em>}</strong><button onClick={() => onNavigate(profileReady ? "rekomendasi" : "profil")}>{profileReady ? "Lihat rekomendasi" : "Lengkapi profil"} →</button></div></article>
        <article><span className="home__stat-icon home__stat-icon--green">▦</span><div><small>Kegiatan belum selesai</small><strong>{loading ? "…" : activityTotal}<em> kegiatan</em></strong><button onClick={() => onNavigate("jadwal")}>Lihat prioritas →</button></div></article>
        <article><span className="home__stat-icon home__stat-icon--purple">◎</span><div><small>Skor latihan terakhir</small><strong>{nextExam?.skor == null ? "Belum ada" : `${nextExam.skor}%`}</strong><button onClick={() => onNavigate("ujian")}>Buka latihan ujian →</button></div></article>
        <article><span className="home__stat-icon home__stat-icon--blue">⌂</span><div><small>Program studi relevan</small><strong>{loading ? "…" : programs.length}<em> program</em></strong><button onClick={() => onNavigate("kampus")}>Lihat rekomendasi →</button></div></article>
        <article><span className="home__stat-icon home__stat-icon--green">◫</span><div><small>Sisa anggaran bulan ini</small><strong className="home__stat-money">{loading ? "…" : finance?.status === "belum_diatur" ? "Belum diatur" : finance ? formatUang(finance.sisa_anggaran, finance.mata_uang) : "Belum tersedia"}</strong><button onClick={() => onNavigate("keuangan")}>{finance?.status === "belum_diatur" ? "Atur anggaran →" : "Lihat keuangan →"}</button></div></article>
      </section>

      <div className="home__grid">
        <section className="home__panel home__opportunities">
          <div className="home__panel-head"><div><span className="home__eyebrow">REKOMENDASI</span><h3>Beasiswa yang mungkin cocok</h3></div><button onClick={() => onNavigate("rekomendasi")}>Lihat semua →</button></div>
          {loading ? <p className="home__empty">Memuat rekomendasi…</p> : matches.length ? matches.map((item, i) => <article className="home__scholarship" key={item.id}><span className="home__rank">0{i + 1}</span><div className="home__scholarship-info"><strong>{item.name}</strong><span>{item.provider} · {item.country}</span><small>{item.funding}</small></div><span className="home__match">{item.score}<small>% cocok</small></span></article>) : <p className="home__empty">Belum ada rekomendasi. Lengkapi profil dan hitung rekomendasi.</p>}
        </section>

        <section className="home__panel">
          <div className="home__panel-head"><div><span className="home__eyebrow">PENDAFTARAN</span><h3>Deadline beasiswa</h3></div><button onClick={() => onNavigate("rekomendasi")}>Semua →</button></div>
          {loading ? <p className="home__empty">Memuat deadline…</p> : deadlines.length ? deadlines.slice(0, 4).map((item) => <article className="home__deadline" key={`${item.name}-${item.deadline}`}><span className="home__deadline-date">{item.sisa_hari <= 30 ? "!" : "◷"}</span><div><strong>{item.name}</strong><span>{hari(item.deadline)}</span></div><small>{item.sisa_hari} hari</small></article>) : <p className="home__empty">Belum ada deadline yang tercatat.</p>}
        </section>

        <section className="home__panel">
          <div className="home__panel-head"><div><span className="home__eyebrow">PRODUKTIVITAS</span><h3>Prioritas kegiatan</h3></div><button onClick={() => onNavigate("jadwal")}>Buka jadwal →</button></div>
          {loading ? <p className="home__empty">Memuat kegiatan…</p> : activities.length ? activities.slice(0, 5).map((item) => <article className="home__task" key={item.id}><span className={`home__task-dot${item.terlambat ? " home__task-dot--late" : ""}`} /><div><strong>{item.nama}</strong><span>{item.jenis} · prioritas {item.label_kepentingan}</span></div><small className={item.terlambat ? "home__task-time home__task-time--late" : "home__task-time"}>{sisaTenggat(item)}</small></article>) : <p className="home__empty">Belum ada kegiatan aktif. Tambahkan tugas atau tenggat di Jadwal.</p>}
        </section>

        <section className="home__panel">
          <div className="home__panel-head"><div><span className="home__eyebrow">KAMPUS &amp; PRODI</span><h3>Program studi relevan</h3></div><button onClick={() => onNavigate("kampus")}>Jelajahi →</button></div>
          {loading ? <p className="home__empty">Memuat program studi…</p> : programs.length ? programs.slice(0, 3).map((item) => <article className="home__program" key={item.id}><div><strong>{item.name}</strong><span>{item.university} · {item.degree}</span></div><span className="home__program-mark">↗</span></article>) : <p className="home__empty">Belum ada program yang cocok. Periksa jurusan pada profilmu.</p>}
        </section>
      </div>

      <section className="home__actions"><div className="home__panel-head"><div><span className="home__eyebrow">AKSES CEPAT</span><h3>Lanjutkan dari sini</h3></div></div><div className="home__action-grid">{tabs.map((item) => <button className="home__action" key={item.id} onClick={() => onNavigate(item.id)}><span>{item.icon}</span><strong>{item.title}</strong><small>{item.body}</small><b>Buka →</b></button>)}</div></section>
    </section>
  );
}
