import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "../api/client";
import type { ExamHasil, ExamJawaban, ExamSoal, SoalDigantiAksi } from "../types";

interface Props {
  /** Dinaikkan setiap profil disimpan; dipakai untuk memuat ulang riwayat. */
  refreshKey?: number;
}

interface SesiDimulaiAksi {
  tipe: "sesi_dimulai";
  session_id: string;
  kategori?: string;
  tingkat?: string;
  jumlah?: number;
  batas_detik?: number;
  sumber_soal?: string;
  catatan_llm?: string | null;
  adaptif?: { alasan?: string | null } | null;
  soal: ExamSoal[];
}

const KATEGORI: { nilai: string; label: string }[] = [
  { nilai: "campuran", label: "Campuran (semua materi)" },
  { nilai: "bahasa_inggris", label: "Bahasa Inggris" },
  { nilai: "numerik", label: "Numerik" },
  { nilai: "logika", label: "Logika" },
  { nilai: "akademik", label: "Kemampuan Akademik" },
];

const TINGKAT = [
  { nilai: "mudah", label: "Mudah" },
  { nilai: "sedang", label: "Sedang" },
  { nilai: "sulit", label: "Sulit" },
];

function formatWaktu(detik: number): string {
  const menit = Math.floor(Math.max(0, detik) / 60);
  const sisa = Math.max(0, detik) % 60;
  return `${String(menit).padStart(2, "0")}:${String(sisa).padStart(2, "0")}`;
}

/** Tab Ujian: latihan soal berbatas waktu, penilaian otomatis, dan pembahasan. */
export function ExamPanel({ refreshKey }: Props) {
  const [kategori, setKategori] = useState("campuran");
  const [tingkat, setTingkat] = useState("sedang");
  const [jumlah, setJumlah] = useState(5);

  const [sesiId, setSesiId] = useState<string | null>(null);
  const [soal, setSoal] = useState<ExamSoal[]>([]);
  const [jawaban, setJawaban] = useState<ExamJawaban>({});
  const [sisaDetik, setSisaDetik] = useState(0);
  // Waktu habis (ms). Sisa waktu dihitung dari jam, bukan dari jumlah detak timer,
  // supaya tetap benar walau tab di latar belakang (browser memperlambat timer).
  const batasWaktuRef = useRef<number | null>(null);
  // Pengumpulan otomatis hanya dicoba sekali per sesi (bila gagal, pakai tombol Kumpulkan).
  const otomatisDicobaRef = useRef(false);
  const [hasil, setHasil] = useState<ExamHasil | null>(null);

  const [mulaiBusy, setMulaiBusy] = useState(false);
  const [kumpulBusy, setKumpulBusy] = useState(false);
  const [pesan, setPesan] = useState<string | null>(null);
  const [infoAdaptif, setInfoAdaptif] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [riwayat, setRiwayat] = useState<
    { id: string; kategori: string; tingkat: string; skor: number | null; mulai_at: string }[]
  >([]);

  const terjawab = useMemo(() => Object.keys(jawaban).length, [jawaban]);

  // Ganti soal lewat prompt (hanya saat latihan berjalan).
  const [gantiTeks, setGantiTeks] = useState("");
  const [gantiBusy, setGantiBusy] = useState(false);
  const [gantiPesan, setGantiPesan] = useState<{ ok: boolean; teks: string } | null>(null);
  const [jatahGanti, setJatahGanti] = useState<{ sisa: number; batas: number } | null>(null);
  const [soalBaru, setSoalBaru] = useState<string[]>([]);

  function terapkanSoalBaru(daftar: ExamSoal[], sisa?: number, batas?: number) {
    const idLama = new Set(soal.map((item) => item.id));
    const baru = daftar.filter((item) => !idLama.has(item.id)).map((item) => item.id);
    const idSekarang = new Set(daftar.map((item) => item.id));
    setSoal(daftar);
    // Jawaban untuk soal yang sudah diganti dibuang.
    setJawaban((lama) =>
      Object.fromEntries(Object.entries(lama).filter(([id]) => idSekarang.has(id))),
    );
    setSoalBaru((lama) => [...lama.filter((id) => idSekarang.has(id)), ...baru]);
    if (typeof sisa === "number" && typeof batas === "number") setJatahGanti({ sisa, batas });
  }

  // Soal juga bisa diganti dari chatbot Agent Ujian (kanan bawah).
  useEffect(() => {
    function dariChatbot(event: Event) {
      const aksi = (event as CustomEvent<SoalDigantiAksi>).detail;
      if (!aksi || aksi.session_id !== sesiId || hasil) return;
      terapkanSoalBaru(aksi.soal, aksi.sisa_ganti, aksi.batas_ganti);
      setGantiPesan({ ok: true, teks: "Soal diganti lewat chatbot." });
    }
    window.addEventListener("soal-diganti", dariChatbot);
    return () => window.removeEventListener("soal-diganti", dariChatbot);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sesiId, hasil, soal]);

  // Latihan juga bisa dimulai dari chatbot Agent Ujian (kanan bawah).
  useEffect(() => {
    function dariMulai(event: Event) {
      const aksi = (event as CustomEvent<SesiDimulaiAksi>).detail;
      if (!aksi?.session_id || !Array.isArray(aksi.soal) || aksi.soal.length === 0) return;

      const total = aksi.soal.length;
      const jatah = Math.max(1, Math.ceil(total * 0.4));
      if (aksi.kategori && KATEGORI.some((item) => item.nilai === aksi.kategori)) {
        setKategori(aksi.kategori);
      }
      if (aksi.tingkat && TINGKAT.some((item) => item.nilai === aksi.tingkat)) {
        setTingkat(aksi.tingkat);
      }
      if ([3, 5, 10, 15, 20].includes(total)) {
        setJumlah(total);
      }

      setError(null);
      setHasil(null);
      setJawaban({});
      setSesiId(aksi.session_id);
      setSoal(aksi.soal);
      setSoalBaru([]);
      setGantiPesan(null);
      setGantiTeks("");
      setJatahGanti({ sisa: jatah, batas: jatah });
      setInfoAdaptif(aksi.adaptif?.alasan ?? null);
      const batas = aksi.batas_detik && aksi.batas_detik > 0 ? aksi.batas_detik : total * 60;
      batasWaktuRef.current = Date.now() + batas * 1000;
      otomatisDicobaRef.current = false;
      setSisaDetik(batas);
      setPesan(
        `${aksi.jumlah ?? total} soal · waktu ${formatWaktu(batas)} · ` +
          `sumber soal: ${
            aksi.sumber_soal === "llm"
              ? "LLM"
              : aksi.sumber_soal === "llm+bank"
                ? "LLM + bank soal bawaan"
                : "bank soal bawaan"
          }` +
          (aksi.catatan_llm ? ` · catatan: ${aksi.catatan_llm}` : ""),
      );
      void muatRiwayat();
    }

    window.addEventListener("ujian-dimulai", dariMulai);
    return () => window.removeEventListener("ujian-dimulai", dariMulai);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function gantiSoal(teks: string) {
    const isi = teks.trim();
    if (!sesiId || !isi || gantiBusy) return;
    setGantiBusy(true);
    setGantiPesan(null);
    try {
      const data = await api.examReplace(sesiId, isi);
      if (data.action !== "soal_diganti" || !data.soal) {
        setGantiPesan({ ok: false, teks: data.error ?? "Soal tidak bisa diganti." });
        return;
      }
      terapkanSoalBaru(data.soal, data.sisa_ganti, data.batas_ganti);
      const nomor = (data.diganti ?? []).map((item) => item.nomor).join(", ");
      const tingkat = (data.diganti ?? [])
        .filter((item) => item.tingkat_lama !== item.tingkat_baru)
        .map((item) => ` (tingkat ${item.tingkat_lama} → ${item.tingkat_baru})`)
        .join("");
      const topik = data.topik ? ` dengan topik “${data.topik}”` : "";
      setGantiPesan({ ok: true, teks: `Soal no ${nomor} sudah diganti${topik}${tingkat}.` });
      setGantiTeks("");
    } catch (cause) {
      setGantiPesan({
        ok: false,
        teks: cause instanceof Error ? cause.message : "Gagal mengganti soal.",
      });
    } finally {
      setGantiBusy(false);
    }
  }

  async function muatRiwayat() {
    try {
      const data = await api.examHistory(5);
      setRiwayat(data.items ?? []);
    } catch {
      /* riwayat opsional */
    }
  }

  useEffect(() => {
    void muatRiwayat();
  }, [refreshKey]);

  // Hitung mundur dari jam; otomatis mengumpulkan jawaban saat waktu habis.
  useEffect(() => {
    if (!sesiId || hasil || batasWaktuRef.current === null) return;
    const hitung = () => {
      const sisa = Math.max(0, Math.ceil(((batasWaktuRef.current ?? 0) - Date.now()) / 1000));
      setSisaDetik(sisa);
    };
    hitung();
    const timer = window.setInterval(hitung, 500);
    document.addEventListener("visibilitychange", hitung);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", hitung);
    };
  }, [sesiId, hasil]);

  useEffect(() => {
    if (!sesiId || hasil || kumpulBusy || batasWaktuRef.current === null) return;
    if (sisaDetik <= 0 && !otomatisDicobaRef.current) {
      otomatisDicobaRef.current = true;
      void kumpulkan(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sesiId, sisaDetik, hasil, kumpulBusy]);

  async function mulaiLatihan() {
    setMulaiBusy(true);
    setError(null);
    setPesan(null);
    setHasil(null);
    setJawaban({});
    try {
      const data = await api.examStart({
        kategori,
        tingkat,
        jumlah,
      });
      if (data.error) {
        setError(data.error);
        return;
      }
      setSesiId(data.session_id ?? null);
      setSoal(data.soal ?? []);
      setSoalBaru([]);
      setGantiPesan(null);
      setGantiTeks("");
      const total = data.soal?.length ?? 0;
      setJatahGanti(total ? { sisa: Math.max(1, Math.ceil(total * 0.4)), batas: Math.max(1, Math.ceil(total * 0.4)) } : null);
      setInfoAdaptif(data.adaptif?.alasan ?? null);
      batasWaktuRef.current = Date.now() + (data.batas_detik ?? 0) * 1000;
      otomatisDicobaRef.current = false;
      setSisaDetik(data.batas_detik ?? 0);
      setPesan(
        `${data.jumlah} soal · waktu ${formatWaktu(data.batas_detik ?? 0)} · ` +
          `sumber soal: ${
            data.sumber_soal === "llm"
              ? "LLM"
              : data.sumber_soal === "llm+bank"
                ? "LLM + bank soal bawaan"
                : "bank soal bawaan"
          }` +
          (data.catatan_llm ? ` · catatan: ${data.catatan_llm}` : ""),
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal memulai latihan.");
    } finally {
      setMulaiBusy(false);
    }
  }

  async function hapusRiwayat(id: string) {
    if (!window.confirm("Hapus riwayat latihan ini?")) return;
    setError(null);
    try {
      await api.examDeleteHistory(id);
      await muatRiwayat();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menghapus riwayat.");
    }
  }

  async function resetRiwayat() {
    if (
      !window.confirm(
        "Hapus SEMUA riwayat latihan? Tindakan ini tidak bisa dibatalkan.",
      )
    )
      return;
    setError(null);
    try {
      const data = await api.examResetHistory();
      setPesan(`Riwayat latihan direset (${data.deleted} sesi dihapus).`);
      await muatRiwayat();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal mereset riwayat.");
    }
  }

  async function kumpulkan(otomatis = false) {
    if (!sesiId || kumpulBusy) return;
    setKumpulBusy(true);
    setError(null);
    try {
      const data = await api.examSubmit(sesiId, jawaban);
      setHasil(data);
      const pesanServer = (data as { pesan?: string | null }).pesan;
      setPesan(
        pesanServer ??
          (otomatis ? "Waktu habis — jawaban dikumpulkan otomatis." : "Jawaban sudah dinilai."),
      );
      batasWaktuRef.current = null;
      setSesiId(null);
      void muatRiwayat();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal menilai jawaban.");
    } finally {
      setKumpulBusy(false);
    }
  }

  return (
    <section className="panel">
      <header className="panel__head">
        <div className="agent-tab-heading">
          <img src="/agents/agenkuis.png" alt="" />
          <div><span className="agent-tab-heading__eyebrow">AGEN PERSIAPAN UJIAN</span>
          <h2>Persiapan Ujian Beasiswa</h2>
          <p className="muted">
            Latihan soal bahasa Inggris, numerik, logika, dan kemampuan akademik.
            Soal dibuat LLM sesuai kategori & tingkat, dinilai otomatis, lalu
            dibahas satu per satu.
          </p></div>
        </div>
      </header>

      <div className="ujian__kontrol">
        <label className="field">
          <span>Kategori materi</span>
          <select value={kategori} onChange={(e) => setKategori(e.target.value)}>
            {KATEGORI.map((item) => (
              <option key={item.nilai} value={item.nilai}>
                {item.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Tingkat kesulitan</span>
          <select value={tingkat} onChange={(e) => setTingkat(e.target.value)}>
            {TINGKAT.map((item) => (
              <option key={item.nilai} value={item.nilai}>
                {item.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Jumlah soal</span>
          <select
            value={jumlah}
            onChange={(e) => setJumlah(Number(e.target.value))}
          >
            {[3, 5, 10, 15, 20].map((nilai) => (
              <option key={nilai} value={nilai}>
                {nilai} soal
              </option>
            ))}
          </select>
        </label>

        <button
          type="button"
          className="btn btn--primary ujian__mulai"
          disabled={mulaiBusy || Boolean(sesiId)}
          onClick={() => void mulaiLatihan()}
        >
          {mulaiBusy ? "Menyiapkan soal…" : "Mulai latihan"}
        </button>
      </div>

      {pesan ? <p className="notice notice--kecil">{pesan}</p> : null}
      {infoAdaptif ? (
        <p className="notice notice--kecil">🎯 Latihan adaptif: {infoAdaptif}</p>
      ) : null}
      {error ? <p className="error error--kecil">⚠ {error}</p> : null}

      {sesiId && soal.length > 0 ? (
        <div className="ujian">
          <div className="ujian__bar">
            <span>
              Terjawab <strong>{terjawab}</strong> dari {soal.length}
            </span>
            <span className={`ujian__timer ${sisaDetik <= 30 ? "ujian__timer--kritis" : ""}`}>
              ⏱ {formatWaktu(sisaDetik)}
            </span>
          </div>

          <form
            className="ganti"
            onSubmit={(event) => {
              event.preventDefault();
              void gantiSoal(gantiTeks);
            }}
          >
            <div className="ganti__atas">
              <span className="ganti__judul">🔄 Ganti soal lewat prompt</span>
              {jatahGanti ? (
                <span
                  className={`ganti__jatah ${jatahGanti.sisa === 0 ? "ganti__jatah--habis" : ""}`}
                >
                  Jatah ganti: {jatahGanti.sisa}/{jatahGanti.batas}
                </span>
              ) : null}
            </div>
            <div className="ganti__baris">
              <input
                value={gantiTeks}
                maxLength={200}
                disabled={gantiBusy || jatahGanti?.sisa === 0}
                placeholder={
                  jatahGanti?.sisa === 0
                    ? "Jatah ganti soal sudah habis"
                    : "Contoh: ganti soal no 4, terlalu sulit"
                }
                onChange={(event) => setGantiTeks(event.target.value)}
              />
              <button
                type="submit"
                className="btn btn--kecil"
                disabled={gantiBusy || !gantiTeks.trim() || jatahGanti?.sisa === 0}
              >
                {gantiBusy ? "Mengganti…" : "Ganti"}
              </button>
            </div>
            <p className="ganti__aturan">
              Kategori soal tetap sama · bisa minta lebih mudah/sulit atau topik tertentu ·
              maks 40% soal · waktu tidak ditambah
            </p>
            {gantiPesan ? (
              <p className={`ganti__pesan ${gantiPesan.ok ? "ganti__pesan--ok" : "ganti__pesan--tolak"}`}>
                {gantiPesan.ok ? "✓" : "⚠"} {gantiPesan.teks}
              </p>
            ) : null}
          </form>

          {soal.map((item, index) => (
            <article
              className={`card card--tight ujian__soal ${
                soalBaru.includes(item.id) ? "ujian__soal--baru" : ""
              }`}
              key={item.id}
            >
              <div className="card__top">
                <h4>
                  {index + 1}. <TeksSoal teks={item.pertanyaan} />
                </h4>
                <span className="ujian__chips">
                  {soalBaru.includes(item.id) ? (
                    <span className="chip chip--baru">Soal baru</span>
                  ) : null}
                  <span className="chip">{item.label_kategori}</span>
                </span>
              </div>
              <div className="ujian__pilihan">
                {Object.entries(item.pilihan).map(([huruf, teks]) => (
                  <label
                    key={huruf}
                    className={`ujian__opsi ${
                      jawaban[item.id] === huruf ? "ujian__opsi--aktif" : ""
                    }`}
                  >
                    <input
                      type="radio"
                      name={item.id}
                      checked={jawaban[item.id] === huruf}
                      onChange={() =>
                        setJawaban((lama) => ({ ...lama, [item.id]: huruf }))
                      }
                    />
                    <span>
                      <strong>{huruf}.</strong> {teks}
                    </span>
                  </label>
                ))}
              </div>
            </article>
          ))}

          <div className="ujian__aksi">
            <button
              type="button"
              className="btn btn--primary"
              disabled={kumpulBusy}
              onClick={() => void kumpulkan(false)}
            >
              {kumpulBusy ? "Menilai…" : "Kumpulkan jawaban"}
            </button>
            <span className="muted">
              Belum terjawab: {soal.length - terjawab} soal (dihitung salah)
            </span>
          </div>
        </div>
      ) : null}

      {hasil && hasil.action === "graded" ? (
        <div className="ujian__hasil">
          <div className="ujian__skor">
            <strong>{hasil.skor}</strong>
            <span>/100</span>
            <p className="muted">
              Benar {hasil.benar} dari {hasil.total} soal
            </p>
          </div>

          {hasil.kategori_lemah?.length ? (
            <div className="chips">
              {hasil.kategori_lemah.map((item) => (
                <span key={item.kategori} className="chip chip--warn">
                  {item.label}: {item.salah} salah / {item.total} soal
                </span>
              ))}
            </div>
          ) : null}

          <div className="list">
            {(hasil.rincian ?? []).map((item, index) => (
              <article
                className={`card card--tight ujian__rincian ${
                  item.benar ? "ujian__rincian--benar" : "ujian__rincian--salah"
                }`}
                key={item.id}
              >
                <div className="card__top">
                  <h4>
                    {index + 1}. <TeksSoal teks={item.pertanyaan} />
                  </h4>
                  <span className={`chip ${item.benar ? "chip--ok" : "chip--warn"}`}>
                    {item.benar ? "Benar" : "Salah"}
                  </span>
                </div>
                <p className="muted">
                  Jawabanmu: <strong>{item.jawaban_user ?? "-"}</strong> · Kunci:{" "}
                  <strong>{item.jawaban_benar}</strong>
                  {item.pilihan?.[item.jawaban_benar] ? ` — ${item.pilihan[item.jawaban_benar]}` : ""}
                </p>
                {item.pembahasan ? (
                  <p className="ujian__pembahasan">
                    <strong>Pembahasan:</strong> {item.pembahasan}
                  </p>
                ) : null}
              </article>
            ))}
          </div>

          {hasil.rekomendasi?.length ? (
            <>
              <h4>Rekomendasi materi</h4>
              <ul className="list--plain">
                {hasil.rekomendasi.map((item) => (
                  <li key={item.kategori}>
                    • <strong>{item.label}</strong> — {item.saran}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </div>
      ) : null}

      <div className="sumber">
        <div className="sumber__head">
          <div>
            <h4>Riwayat latihan</h4>
            <p className="muted">Skor terakhir untuk melihat perkembangan.</p>
          </div>
          {riwayat.length > 0 ? (
            <button
              type="button"
              className="btn btn--kecil"
              disabled={Boolean(sesiId)}
              title={sesiId ? "Selesaikan latihan yang sedang berjalan dulu" : undefined}
              onClick={() => void resetRiwayat()}
            >
              Reset riwayat
            </button>
          ) : null}
        </div>
        {riwayat.length === 0 ? (
          <p className="muted">Belum ada riwayat. Mulai latihan pertama di atas.</p>
        ) : (
          <div className="list">
            {riwayat.map((item) => (
              <article className="card card--tight" key={item.id}>
                <div className="card__top">
                  <h4>
                    {item.kategori} ({item.tingkat})
                  </h4>
                  <span className="chip">
                    skor {item.skor === null ? "-" : item.skor}
                  </span>
                </div>
                <p className="muted">{item.mulai_at}</p>
                <div className="card__actions">
                  <button
                    type="button"
                    className="btn btn--kecil"
                    disabled={item.id === sesiId}
                    title={
                      item.id === sesiId ? "Latihan ini sedang berjalan" : undefined
                    }
                    onClick={() => void hapusRiwayat(item.id)}
                  >
                    🗑 Hapus
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

/** Teks soal: **kata** (kata yang ditekankan/digaris bawahi) ditebalkan, tanda ** tidak tampil. */
function TeksSoal({ teks }: { teks: string }) {
  const bagian = teks.split(/\*\*(.+?)\*\*/g);
  return (
    <>
      {bagian.map((isi, i) =>
        i % 2 === 1 ? (
          <strong key={i} className="soal-tekan">
            {isi}
          </strong>
        ) : (
          isi
        ),
      )}
    </>
  );
}
