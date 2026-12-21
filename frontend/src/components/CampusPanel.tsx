import { useEffect, useState } from "react";

import { api } from "../api/client";
import type {
  CampusCandidate,
  ProgramMatch,
  StudyProgram,
  University,
} from "../types";

export function CampusPanel({ profileMajor }: { profileMajor?: string | null }) {
  const [kampus, setKampus] = useState<University[]>([]);
  const [cocok, setCocok] = useState<{
    jurusan?: string;
    items: ProgramMatch[];
    total?: number;
    error?: string;
  } | null>(null);
  const [terpilih, setTerpilih] = useState<University | null>(null);
  const [prodi, setProdi] = useState<StudyProgram | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cariNama, setCariNama] = useState("");
  const [cariBusy, setCariBusy] = useState(false);
  const [cariPesan, setCariPesan] = useState<string | null>(null);
  const [kandidat, setKandidat] = useState<CampusCandidate[]>([]);

  useEffect(() => {
    (async () => {
      try {
        setKampus(await api.universities());
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Gagal memuat kampus.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  // Prodi disaring mengikuti jurusan di profil mahasiswa.
  useEffect(() => {
    (async () => {
      try {
        const hasil = await api.programsForProfile(12);
        setCocok({
          jurusan: hasil.jurusan,
          items: hasil.items ?? [],
          total: hasil.total_cocok,
          error: hasil.error,
        });
      } catch {
        setCocok(null);
      }
    })();
  }, [profileMajor]);

  useEffect(() => {
    (async () => {
      try {
        setKandidat(await api.campusCandidates("pending"));
      } catch {
        /* kandidat opsional */
      }
    })();
  }, []);

  async function cariSekarang() {
    setCariBusy(true);
    setError(null);
    setCariPesan("Menelusuri internet (Tavily) lalu mengekstrak data kampus…");
    try {
      const hasil = await api.campusSearch(cariNama, 2);
      if (hasil.error) {
        setError(hasil.error);
        setCariPesan(null);
      } else {
        setKandidat(await api.campusCandidates("pending"));
        setCariPesan(
          `${hasil.count ?? 0} kandidat kampus terbaca` +
            (hasil.baru !== undefined ? `, ${hasil.baru} baru disimpan.` : "."),
        );
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Pencarian gagal.");
      setCariPesan(null);
    } finally {
      setCariBusy(false);
    }
  }

  async function setujuiKandidat(id: string) {
    try {
      const hasil = await api.approveCampus(id);
      setCariPesan(`${hasil.university} masuk katalog (${hasil.programs} prodi).`);
      setKandidat(await api.campusCandidates("pending"));
      setKampus(await api.universities());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menyetujui kandidat.");
    }
  }

  async function tolakKandidat(id: string) {
    try {
      await api.rejectCampus(id);
      setKandidat(await api.campusCandidates("pending"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menolak kandidat.");
    }
  }

  async function bukaKampus(id: string) {
    setError(null);
    setProdi(null);
    try {
      setTerpilih(await api.university(id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal memuat detail kampus.");
    }
  }

  async function bukaProdi(id: string) {
    setError(null);
    try {
      setProdi(await api.program(id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal memuat kurikulum.");
    }
  }

  const perSemester = new Map<number, string[]>();
  for (const mataKuliah of prodi?.courses ?? []) {
    const daftar = perSemester.get(mataKuliah.semester) ?? [];
    daftar.push(`${mataKuliah.name} (${mataKuliah.credits} sks)`);
    perSemester.set(mataKuliah.semester, daftar);
  }

  return (
    <section className="panel">
      <header className="panel__head">
        <div className="agent-tab-heading">
          <img src="/agents/agenkampus.png" alt="" />
          <div><span className="agent-tab-heading__eyebrow">AGEN KAMPUS</span>
          <h2>Kampus & Program Studi</h2>
          <p className="muted">
            Profil kampus, persyaratan masuk, kurikulum per semester, kompetensi lulusan, dan
            prospek karier.
          </p>
          </div>
        </div>
      </header>

      <div className="sumber">
        <div className="sumber__head">
          <div>
            <h4>Cari kampus di internet</h4>
            <p className="muted">
              Untuk kampus atau program studi yang belum ada di katalog. Hasilnya
              berupa <strong>kandidat</strong> — baru masuk katalog setelah kamu setujui.
            </p>
          </div>
          <div className="cari-kampus">
            <input
              value={cariNama}
              placeholder="Nama kampus (opsional)"
              onChange={(e) => setCariNama(e.target.value)}
            />
            <button
              type="button"
              className="btn"
              disabled={cariBusy}
              onClick={() => void cariSekarang()}
            >
              {cariBusy ? "Mencari…" : "Cari"}
            </button>
          </div>
        </div>

        {cariPesan ? <p className="notice notice--kecil">{cariPesan}</p> : null}

        {kandidat.length > 0 ? (
          <div className="list">
            {kandidat.map((item) => (
              <article className="card card--tight" key={item.id}>
                <div className="card__top">
                  <h4>{item.name}</h4>
                  <span className="chip">{item.programs.length} prodi</span>
                </div>
                <p className="muted">
                  {item.city ?? "-"}, {item.country ?? "-"} ·{" "}
                  {item.admission_requirements.length} syarat masuk ·{" "}
                  {item.programs
                    .map((p) => `${p.name} (${p.degree})`)
                    .slice(0, 4)
                    .join(", ") || "prodi belum terbaca"}
                </p>
                <p className="muted sumber__url">{item.source_url}</p>
                <div className="card__actions">
                  <a
                    href={item.source_url ?? "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="link"
                  >
                    Sumber
                  </a>
                  <button
                    type="button"
                    className="btn btn--kecil btn--primary"
                    onClick={() => void setujuiKandidat(item.id)}
                  >
                    Setujui
                  </button>
                  <button
                    type="button"
                    className="btn btn--kecil"
                    onClick={() => void tolakKandidat(item.id)}
                  >
                    Tolak
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </div>

      {error ? <p className="error">⚠ {error}</p> : null}
      {loading ? <p className="muted">Memuat…</p> : null}

      {cocok?.items && cocok.items.length > 0 ? (
        <div className="cocok">
          <h3>
            Program studi sesuai jurusanmu{cocok.jurusan ? ` (${cocok.jurusan})` : ""}
          </h3>
          <p className="muted">
            {cocok.total ?? cocok.items.length} prodi di {new Set(cocok.items.map((i) => i.university)).size}{" "}
            kampus. Klik untuk melihat kurikulum lengkap.
          </p>
          <div className="cocok__grid">
            {cocok.items.map((item) => (
              <button
                key={item.id}
                type="button"
                className="cocok__kartu"
                onClick={() => void bukaProdi(item.id)}
              >
                <strong>{item.name}</strong>
                <span className="muted">{item.university}</span>
                <span className="chips">
                  <span className="chip">{item.degree}</span>
                  <span className="chip chip--ok">{item.accreditation ?? "-"}</span>
                  <span className="chip">{item.jumlah_mata_kuliah} mata kuliah</span>
                </span>
                {item.careers.length > 0 ? (
                  <span className="muted">Karier: {item.careers.slice(0, 3).join(", ")}</span>
                ) : null}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {cocok?.error ? <p className="muted">{cocok.error}</p> : null}

      <div className="split">
        <aside className="split__kiri">
          {kampus.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`listitem ${terpilih?.id === item.id ? "listitem--active" : ""}`}
              onClick={() => void bukaKampus(item.id)}
            >
              <strong>{item.name}</strong>
              <span className="muted">
                {item.city ?? "-"}, {item.country} · peringkat {item.ranking ?? "-"}
              </span>
            </button>
          ))}
        </aside>

        <div className="split__kanan">
          {!terpilih ? (
            <p className="muted">Pilih kampus di kiri untuk melihat profil dan program studinya.</p>
          ) : (
            <>
              <h3>{terpilih.name}</h3>
              <p className="muted">{terpilih.profile}</p>

              <h4>Persyaratan masuk</h4>
              <ul className="list--plain">
                {terpilih.admission_requirements.map((item) => (
                  <li key={item}>• {item}</li>
                ))}
              </ul>

              <h4>Program studi</h4>
              <div className="chips">
                {(terpilih.programs ?? []).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="chip chip--klik"
                    onClick={() => void bukaProdi(item.id)}
                  >
                    {item.name} ({item.degree})
                  </button>
                ))}
              </div>

              {prodi ? (
                <div className="kurikulum">
                  <h4>
                    Kurikulum {prodi.name} — {prodi.accreditation ?? "-"}
                  </h4>
                  <p className="muted">{prodi.description}</p>

                  <div className="chips">
                    {prodi.competencies.map((item) => (
                      <span key={item} className="chip chip--ok">
                        {item}
                      </span>
                    ))}
                  </div>

                  <table className="tabel">
                    <thead>
                      <tr>
                        <th>Semester</th>
                        <th>Mata kuliah</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...perSemester.entries()]
                        .sort((a, b) => a[0] - b[0])
                        .map(([semester, daftar]) => (
                          <tr key={semester}>
                            <td>{semester}</td>
                            <td>{daftar.join(", ")}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>

                  <h4>Prospek karier</h4>
                  <ul className="list--plain">
                    {prodi.careers.map((item) => (
                      <li key={item.position}>
                        • {item.position} — {item.industry ?? "-"} ({item.salary_range ?? "-"})
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
