import { useState, type FormEvent } from "react";
import { api, type AuthSession } from "../api/client";
import "./LandingPage.css";

type Mode = "login" | "register";

const AGENTS = [
  { name: "Agent Profil", role: "Kenali kesiapanmu", description: "Urai kekuatan profil dan temukan langkah pengembangan yang paling relevan.", image: "/agents/agenprofile.png", alt: "Karakter Agent Profil dengan peta analisis kemampuan" },
  { name: "Agent Beasiswa", role: "Cari peluang yang pas", description: "Temukan beasiswa berdasarkan minat, jenjang, dan informasi profilmu.", image: "/agents/agenbeasiswa.png", alt: "Karakter Agent Beasiswa" },
  { name: "Agent Kampus", role: "Jelajahi pilihan kampus", description: "Bandingkan kampus dan program studi untuk merencanakan tujuan akademik.", image: "/agents/agenkampus.png", alt: "Karakter Agent Kampus" },
  { name: "Agent Kuis", role: "Latihan sebelum seleksi", description: "Berlatih soal dan tinjau hasilnya untuk membangun kesiapan menghadapi ujian.", image: "/agents/agenkuis.png", alt: "Karakter Agent Kuis" },
  { name: "Agent Jadwal", role: "Jaga persiapan tetap rapi", description: "Susun tugas, kegiatan, dan tenggat agar setiap langkah tetap terpantau.", image: "/agents/agenjadwal.png", alt: "Karakter Agent Jadwal" },
  { name: "Agent Keuangan", role: "Rencanakan kebutuhan dana", description: "Atur anggaran dan siapkan perkiraan biaya untuk perjalanan beasiswamu.", image: "/agents/agen%20keuangan.png", alt: "Karakter Agent Keuangan" },
];

export function LandingPage({ onAuthenticated }: { onAuthenticated: (session: AuthSession) => void }) {
  const [mode, setMode] = useState<Mode>("register");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const session = mode === "register"
        ? await api.register({ name, email, password })
        : await api.login({ email, password });
      onAuthenticated(session);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Terjadi kendala. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="landing">
      <nav className="landing-nav"><a className="landing-brand" href="#awal"><span className="landing-mark">B</span> Beasiswa Agent</a><a className="landing-nav-link" href="#agen">Kenali agent <span>↗</span></a></nav>
      <section className="landing-hero" id="awal">
        <div className="landing-copy">
          <span className="landing-kicker"><i /> RUANG PERSIAPAN BEASISWA</span>
          <h1>Langkah besar<br />dimulai dari <em>rencana.</em></h1>
          <p>Satu ruang untuk mengenali kekuatanmu, menemukan peluang beasiswa, dan menyiapkan diri dengan lebih terarah.</p>
          <div className="landing-points"><span><b>01</b> Kenali profil akademik</span><span><b>02</b> Temukan peluang yang cocok</span><span><b>03</b> Susun langkah persiapan</span></div>
          <div className="landing-note"><span className="landing-note-icon">✳</span><span><strong>Beasiswa Agent</strong><small>Asisten mahasiswa berbasis multi-agent</small></span><span className="landing-note-arrow">↗</span></div>
        </div>
        <div className="landing-form-wrap">
          <div className="landing-form-top"><span className="landing-form-index">AKUN MAHASISWA · 2026</span><span className="landing-live"><i /> SIAP MEMULAI</span></div>
          <h2>{mode === "register" ? "Buat ruangmu." : "Selamat datang."}</h2>
          <p className="landing-form-sub">{mode === "register" ? "Mulai rencanakan perjalanan beasiswamu." : "Masuk untuk melanjutkan persiapanmu."}</p>
          <div className="landing-switch" role="tablist" aria-label="Jenis akses">
            <button type="button" role="tab" aria-selected={mode === "register"} className={mode === "register" ? "is-active" : ""} onClick={() => { setMode("register"); setError(""); }}>Buat akun</button>
            <button type="button" role="tab" aria-selected={mode === "login"} className={mode === "login" ? "is-active" : ""} onClick={() => { setMode("login"); setError(""); }}>Masuk</button>
          </div>
          <form onSubmit={submit} className="landing-form">
            {mode === "register" && <label>Nama lengkap<input autoComplete="name" required minLength={2} maxLength={100} value={name} onChange={(e) => setName(e.target.value)} placeholder="Contoh: Rani Putri" /></label>}
            <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nama@email.com" /></label>
            <label>Kata sandi<input type="password" autoComplete={mode === "register" ? "new-password" : "current-password"} required minLength={mode === "register" ? 8 : 1} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} placeholder={mode === "register" ? "Minimal 8 karakter" : "Masukkan kata sandi"} /></label>
            {error && <div className="landing-error" role="alert">{error}</div>}
            <button className="landing-submit" type="submit" disabled={busy}>{busy ? "Memproses…" : mode === "register" ? "Buat akun mahasiswa" : "Masuk ke dashboard"}<span>↗</span></button>
          </form>
          <p className="landing-privacy">Profil dan rencana beasiswa tersimpan di akunmu.</p>
        </div>
      </section>
      <section className="landing-agents" id="agen" aria-labelledby="landing-agents-title">
        <header className="landing-agents__head">
          <div><span className="landing-kicker">TIM PENDAMPING BEASISWAMU</span><h2 id="landing-agents-title">Kenalan dengan para agent.</h2></div>
          <p>Setiap agent punya fokusnya sendiri. Bersama-sama, mereka bantu persiapanmu terasa lebih terarah.</p>
        </header>
        <div className="landing-agent-grid">
          {AGENTS.map((agent, index) => (
            <article className="landing-agent-card" key={agent.name}>
              <div className={`landing-agent-card__art landing-agent-card__art--${index + 1}`}>
                <img src={agent.image} alt={agent.alt} loading="lazy" decoding="async" />
                <span className="landing-agent-card__number">0{index + 1}</span>
              </div>
              <div className="landing-agent-card__copy">
                <span>{agent.role}</span>
                <h3>{agent.name}</h3>
                <p>{agent.description}</p>
              </div>
            </article>
          ))}
        </div>
      </section>      <section className="landing-features" id="fitur"><div><span className="landing-kicker">SATU PERJALANAN, BANYAK PENDAMPING</span><h2>Persiapan yang terasa lebih ringan.</h2></div><div className="landing-feature-grid"><article><span>↗</span><strong>Temukan peluang</strong><p>Rekomendasi beasiswa disesuaikan dengan profil dan minatmu.</p></article><article><span>◎</span><strong>Ukur kesiapan</strong><p>Lihat kekuatan dan bagian yang bisa kamu tingkatkan.</p></article><article><span>⌁</span><strong>Jaga langkah tetap rapi</strong><p>Kelola jadwal, latihan ujian, dan kebutuhan persiapan dalam satu tempat.</p></article></div></section>
      <footer className="landing-footer"><span>beasiswaagent</span><span>Temani persiapanmu, satu langkah pada satu waktu.</span></footer>
    </main>
  );
}
