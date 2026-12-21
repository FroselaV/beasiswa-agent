import { useEffect, useState } from "react";

import { api, setAccessToken, type AuthSession } from "./api/client";
import { LandingPage } from "./components/LandingPage";
import type { Health, ProfileAnalysis, StudentProfile } from "./types";
import { AgentChatWidget, type AgentInfo, type PesanAgent } from "./components/AgentChatWidget";
import { AnalysisPanel } from "./components/AnalysisPanel";
import { CampusPanel } from "./components/CampusPanel";
import { ExamPanel } from "./components/ExamPanel";
import { FinancePanel } from "./components/FinancePanel";
import { ProductivityPanel } from "./components/ProductivityPanel";
import { ProfileDashboard } from "./components/ProfileDashboard";
import { ProfileSidebar } from "./components/ProfileSidebar";
import { RecommendPanel } from "./components/RecommendPanel";
import { StudentHome } from "./components/StudentHome";

type Tab = "beranda" | "profil" | "rekomendasi" | "kampus" | "ujian" | "jadwal" | "analisis" | "keuangan";

const TABS: { id: Tab; label: string }[] = [
  { id: "beranda", label: "Beranda" },
  { id: "profil", label: "Profil" },
  { id: "rekomendasi", label: "Rekomendasi" },
  { id: "kampus", label: "Kampus" },
  { id: "ujian", label: "Ujian" },
  { id: "jadwal", label: "Jadwal" },
  { id: "analisis", label: "Analisis" },
  { id: "keuangan", label: "Keuangan" },
];

/** Chatbot khusus tiap tab agent. */
const AGENT_TAB: Partial<Record<Tab, AgentInfo>> = {
  analisis: {
    agent: "profile_agent",
    label: "Profil & Pengembangan Mahasiswa",
    short: "Agent Profil",
    contoh: ["analisis profil saya", "apa kelemahan profil saya?"],
  },
  rekomendasi: {
    agent: "scholarship_agent",
    label: "Rekomendasi Beasiswa",
    short: "Agent Beasiswa",
    contoh: ["rekomendasi beasiswa untuk saya", "deadline beasiswa terdekat"],
  },
  kampus: {
    agent: "campus_agent",
    label: "Kampus & Program Studi",
    short: "Agent Kampus",
    contoh: ["daftar kampus yang tersedia", "prospek karier jurusan saya"],
  },
  ujian: {
    agent: "exam_agent",
    label: "Persiapan Ujian Beasiswa",
    short: "Agent Ujian",
    contoh: ["mulai latihan soal numerik", "riwayat latihan saya"],
  },
  jadwal: {
    agent: "productivity_agent",
    label: "Produktivitas & Manajemen Waktu",
    short: "Agent Jadwal",
    contoh: ["jadwal saya minggu ini", "apakah ada jadwal yang bentrok?"],
  },
  keuangan: {
    agent: "finance_agent",
    label: "Perencanaan Keuangan Mahasiswa",
    short: "Agent Keuangan",
    contoh: ["ringkasan keuangan saya", "simulasi tabungan untuk biaya IELTS"],
  },
};

export function App() {
  const [authReady, setAuthReady] = useState(false);
  const [authUser, setAuthUser] = useState<AuthSession["user"] | null>(null);
  const [tab, setTab] = useState<Tab>("beranda");
  const [health, setHealth] = useState<Health | null>(null);
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [draftProfile, setDraftProfile] = useState<StudentProfile | null>(null);
  const [analysis, setAnalysis] = useState<ProfileAnalysis | null>(null);
  const [analisisBusy, setAnalisisBusy] = useState(false);
  // Dinaikkan setiap profil disimpan -> panel kanan menghitung ulang.
  const [rekomendasiVersi, setRekomendasiVersi] = useState(0);
  const [gagal, setGagal] = useState<string | null>(null);
  // Chatbot per agent: riwayat disimpan per agent supaya tidak hilang saat pindah tab.
  const [chatBuka, setChatBuka] = useState(false);
  const [chatPesan, setChatPesan] = useState<Record<string, PesanAgent[]>>({});
  const [chatTunda, setChatTunda] = useState<{ agent: string; q: string } | null>(null);
  const infoChat = AGENT_TAB[tab];

  function pindahKeAgent(agent: string, pertanyaan: string) {
    const tujuan = (Object.keys(AGENT_TAB) as Tab[]).find((t) => AGENT_TAB[t]?.agent === agent);
    if (!tujuan) return;
    setTab(tujuan);
    setChatBuka(true);
    if (pertanyaan) setChatTunda({ agent, q: pertanyaan });
  }
  // Profil yang sudah disimpan dikunci: form kiri diganti dasbor di atas.
  const terkunci = Boolean(profile?.locked_at);

  async function muat() {
    try {
      const [healthData, profileData] = await Promise.all([
        api.health(),
        api.currentProfile(),
      ]);
      setHealth(healthData);
      setProfile(profileData.student);
      setGagal(null);
    } catch (cause) {
      setGagal(cause instanceof Error ? cause.message : "Backend tidak terjangkau.");
    }
  }

  useEffect(() => {
    const saved = sessionStorage.getItem("beasiswa_agent_session");
    if (!saved) {
      setAuthReady(true);
      return;
    }
    try {
      const session = JSON.parse(saved) as AuthSession;
      setAccessToken(session.access_token);
      api.me().then((data) => {
        setAuthUser(data.user);
        setAuthReady(true);
        void muat();
      }).catch(() => {
        sessionStorage.removeItem("beasiswa_agent_session");
        setAccessToken(null);
        setAuthReady(true);
      });
    } catch {
      sessionStorage.removeItem("beasiswa_agent_session");
      setAuthReady(true);
    }
  }, []);

  async function handleAuthenticated(session: AuthSession) {
    setAccessToken(session.access_token);
    sessionStorage.setItem("beasiswa_agent_session", JSON.stringify(session));
    setAuthUser(session.user);
    setAuthReady(true);
    await muat();
  }

  async function handleLogout() {
    try { await api.logout(); } catch { /* sesi lokal tetap dihapus */ }
    sessionStorage.removeItem("beasiswa_agent_session");
    setAccessToken(null);
    setAuthUser(null);
    setProfile(null);
    setDraftProfile(null);
    setAnalysis(null);
  }

  // Profil terkunci: tampilkan skor kesiapan terakhir di dasbor tanpa analisis ulang.
  const [skorTerakhir, setSkorTerakhir] = useState<number | null>(null);
  useEffect(() => {
    if (!terkunci) return;
    api
      .analyses()
      .then((daftar) => {
        const skor = daftar[0]?.readiness_score;
        setSkorTerakhir(typeof skor === "number" ? skor : null);
      })
      .catch(() => setSkorTerakhir(null));
  }, [terkunci, profile?.id]);

  if (!authReady) return <div className="auth-loading">Menyiapkan ruang beasiswamu…</div>;
  if (!authUser) return <LandingPage onAuthenticated={(session) => void handleAuthenticated(session)} />;

  async function jalankanAnalisis() {
    setAnalisisBusy(true);
    try {
      setAnalysis(await api.analyzeProfile());
      setGagal(null);
    } catch (cause) {
      setGagal(cause instanceof Error ? cause.message : "Gagal menganalisis profil.");
    } finally {
      setAnalisisBusy(false);
    }
  }

  return (
    <div className="app app--dua-panel">
      <header className="app__head">
        <div>
          <h1>Beasiswa Agent</h1>
          <p className="muted">
            Multi-agent berbasis <strong>LangGraph</strong>: profil &amp; pengembangan, rekomendasi
            beasiswa, serta informasi kampus &amp; program studi.
          </p>
        </div>

        <div className="app__status">
          <span className="pill">{authUser.name}</span>
          <button type="button" className="auth-logout" onClick={() => void handleLogout()}>Keluar</button>
          {health ? (
            <>
              <span className="pill">LLM: {health.llm_provider}</span>
              <span className="pill">{health.counts.scholarships} beasiswa</span>
              <span className="pill">{health.counts.universities} kampus</span>
              <span className="pill">{health.counts.programs} prodi</span>
              <span className="pill pill--graph">LangGraph</span>
            </>
          ) : (
            <span className="pill">menghubungkan…</span>
          )}
        </div>
      </header>

      {gagal ? (
        <p className="error">
          ⚠ {gagal} — pastikan backend berjalan di <code>http://127.0.0.1:8000</code>.
        </p>
      ) : null}

      <div className="layout layout--penuh">
        <main className="layout__main">
          <nav className="tabs">
            {TABS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`tab ${tab === item.id ? "tab--active" : ""}`}
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
            {profile ? (
              <span className="tabs__profil">
                {profile.name} · {profile.major || "jurusan belum diisi"} · IPK {profile.gpa}
              </span>
            ) : (
              <span className="tabs__profil tabs__profil--kosong">profil belum diisi</span>
            )}
          </nav>

          <div className="app__body">
            {tab === "beranda" ? <StudentHome profile={profile} readiness={analysis?.readiness_score ?? skorTerakhir} onNavigate={(tujuan) => setTab(tujuan as Tab)} /> : null}
            {tab === "profil" ? (
              <section className="profile-page">
                <header className="profile-page__head">
                  <img src="/agents/agenprofile.png" alt="" />
                  <div className="profile-page__heading">
                    <span className="home__eyebrow">AGEN NAVIA</span>
                    <h2>Profil Mahasiswa</h2>
                    <p>Informasi akademik, minat, keterampilan, dan pengalaman untuk menyesuaikan rekomendasi beasiswa.</p>
                  </div>
                  <span className="profile-page__meta">LangGraph Router → Agent + Tools <i /> SQLite</span>
                </header>
                {terkunci && profile ? (
                  <ProfileDashboard
                    profile={profile}
                    readiness={analysis?.readiness_score ?? skorTerakhir}
                    busy={analisisBusy}
                    onAnalyze={() => {
                      setTab("analisis");
                      void jalankanAnalisis();
                    }}
                    onChanged={(item) => {
                      setProfile(item);
                      setDraftProfile(item);
                      setAnalysis(null);
                      setRekomendasiVersi((versi) => versi + 1);
                    }}
                  />
                ) : (
                  <div className="profile-editor">
                    <ProfileSidebar
                      profile={profile}
                      draft={draftProfile}
                      onDraftChange={setDraftProfile}
                      readiness={analysis?.readiness_score ?? null}
                      onSaved={(item) => {
                        setProfile(item);
                        setDraftProfile(item);
                        setRekomendasiVersi((versi) => versi + 1);
                      }}
                      onAnalyzed={(hasil) => setAnalysis(hasil)}
                    />
                  </div>
                )}
              </section>
            ) : null}
            {tab === "rekomendasi" ? <RecommendPanel refreshKey={rekomendasiVersi} /> : null}
            {tab === "kampus" ? <CampusPanel profileMajor={profile?.major} /> : null}
            {tab === "ujian" ? <ExamPanel refreshKey={rekomendasiVersi} /> : null}
            {tab === "jadwal" ? (
              <ProductivityPanel refreshKey={rekomendasiVersi} />
            ) : null}
            {tab === "analisis" ? (
              <AnalysisPanel
                analysis={analysis}
                busy={analisisBusy}
                profileMajor={profile?.major}
                profileMinat={profile?.field_interest}
                onRefresh={() => void jalankanAnalisis()}
              />
            ) : null}
            {tab === "keuangan" ? (
              <FinancePanel refreshKey={rekomendasiVersi} />
            ) : null}
          </div>
        </main>
      </div>

      {infoChat ? (
        <AgentChatWidget
          key={infoChat.agent}
          info={infoChat}
          open={chatBuka}
          messages={chatPesan[infoChat.agent] ?? []}
          pending={chatTunda?.agent === infoChat.agent ? chatTunda.q : null}
          onOpenChange={setChatBuka}
          onMessages={(updater) =>
            setChatPesan((prev) => ({
              ...prev,
              [infoChat.agent]: updater(prev[infoChat.agent] ?? []),
            }))
          }
          onPendingSent={() => setChatTunda(null)}
          onRedirect={pindahKeAgent}
          onDataChanged={() => {
            // Perintah lewat chatbot mengubah data: muat ulang profil & panel aktif.
            void muat();
            setRekomendasiVersi((versi) => versi + 1);
          }}
        />
      ) : null}

      <footer className="footer">
        <span>LangGraph: router → agent → tools → advance</span>
        <span>Data katalog terkurasi · SQLite</span>
      </footer>
    </div>
  );
}