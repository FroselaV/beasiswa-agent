import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type {
  KuotaPerubahan,
  PilihanPerubahan,
  ProfileChangeResponse,
  StudentProfile,
} from "../types";
import { Markdown } from "./Markdown";

interface Props {
  /** Dipanggil setelah perubahan disetujui & disimpan. */
  onApplied: (student: StudentProfile) => void;
  onClose: () => void;
}

interface Pesan {
  id: string;
  role: "user" | "bot";
  text: string;
  status?: ProfileChangeResponse["status"];
  usulan?: ProfileChangeResponse["usulan"];
  pilihan?: PilihanPerubahan | null;
  /** Usulan sudah dijawab (ya/batal) sehingga tombolnya disembunyikan. */
  selesai?: boolean;
}

const CONTOH = [
  "ganti Amerika Serikat jadi Jepang",
  "tambah minat Data Science",
  "tambah skill Python level 4",
  "minat apa yang berhubungan dengan komputer?",
  "ubah jenjang jadi S2",
  "tambah prestasi juara 2 lomba UI/UX nasional 2025",
  "riwayat perubahan",
];

const BOLEH = ["Negara tujuan", "Bidang minat", "Jenjang dicari", "Keterampilan", "Pengalaman & prestasi"];
const TERKUNCI = ["Nama", "Kampus", "Jurusan", "Semester", "IPK", "Skor TOEFL"];

let urut = 0;
const idBaru = () => `pc-${++urut}`;

/**
 * Chatbot khusus mengubah profil yang sudah dikunci.
 * Hanya MENGUSULKAN; perubahan disimpan setelah tombol "Ya, ubah" ditekan.
 */
export function ProfileChangeBot({ onApplied, onClose }: Props) {
  const [pesan, setPesan] = useState<Pesan[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [kuota, setKuota] = useState<KuotaPerubahan | null>(null);
  const akhirRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .changeHistory()
      .then((data) => setKuota(data.kuota))
      .catch(() => setKuota(null));
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    akhirRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [pesan, loading]);

  function tambahBot(hasil: ProfileChangeResponse) {
    if (hasil.kuota) setKuota(hasil.kuota);
    setPesan((lama) => [
      ...lama,
      {
        id: idBaru(),
        role: "bot",
        text: hasil.answer,
        status: hasil.status,
        usulan: hasil.usulan,
        pilihan: hasil.pilihan,
      },
    ]);
  }

  function tandaiSelesai(usulanId: string) {
    setPesan((lama) =>
      lama.map((item) => (item.usulan?.id === usulanId ? { ...item, selesai: true } : item)),
    );
  }

  async function kirim(teks: string) {
    const isi = teks.trim();
    if (!isi || loading) return;
    setInput("");
    // Usulan lama otomatis tidak berlaku saat mengajukan yang baru.
    setPesan((lama) => [
      ...lama.map((item) => (item.usulan || item.pilihan ? { ...item, selesai: true } : item)),
      { id: idBaru(), role: "user", text: isi },
    ]);
    setLoading(true);
    try {
      tambahBot(await api.changePropose(isi));
    } catch (cause) {
      tambahBot({
        status: "ditolak",
        answer: `⚠ ${cause instanceof Error ? cause.message : "Gagal menghubungi server."}`,
      });
    } finally {
      setLoading(false);
    }
  }

  async function setujui(usulanId: string) {
    tandaiSelesai(usulanId);
    setLoading(true);
    try {
      const hasil = await api.changeConfirm(usulanId);
      tambahBot(hasil);
      if (hasil.status === "diterapkan" && hasil.student) onApplied(hasil.student);
    } catch (cause) {
      tambahBot({
        status: "ditolak",
        answer: `⚠ ${cause instanceof Error ? cause.message : "Gagal menyimpan."}`,
      });
    } finally {
      setLoading(false);
    }
  }

  async function batal(usulanId: string) {
    tandaiSelesai(usulanId);
    try {
      tambahBot(await api.changeCancel(usulanId));
    } catch {
      /* abaikan: usulan tetap tidak diterapkan */
    }
  }

  return (
    <section className="ubah" aria-label="Chatbot perubahan profil">
      <header className="ubah__head">
        <div className="ubah__ikon" aria-hidden="true">
          ✎
        </div>
        <div className="ubah__judul">
          <strong>Ajukan perubahan profil</strong>
          <span>Tulis perubahan yang kamu mau. Bot mengecek aturan, kamu yang menyetujui.</span>
        </div>
        {kuota ? (
          <span
            className={`ubah__kuota ${kuota.sisa === 0 ? "ubah__kuota--habis" : ""}`}
            title="Batas perubahan dalam 24 jam"
          >
            Sisa {kuota.sisa}/{kuota.batas} hari ini
          </span>
        ) : null}
        <button type="button" className="ubah__tutup" onClick={onClose} aria-label="Tutup">
          ×
        </button>
      </header>

      <div className="ubah__aturan">
        <div>
          <span className="ubah__label ubah__label--ok">Bisa diubah</span>
          {BOLEH.map((item) => (
            <span key={item} className="ubah__tag">
              {item}
            </span>
          ))}
        </div>
        <div>
          <span className="ubah__label ubah__label--kunci">Terkunci</span>
          {TERKUNCI.map((item) => (
            <span key={item} className="ubah__tag ubah__tag--kunci">
              {item}
            </span>
          ))}
        </div>
      </div>

      <div className="ubah__isi">
        {pesan.length === 0 ? (
          <div className="ubah__contoh">
            {CONTOH.map((item) => (
              <button key={item} type="button" onClick={() => void kirim(item)}>
                {item}
              </button>
            ))}
          </div>
        ) : null}

        {pesan.map((item) => (
          <article
            key={item.id}
            className={`ubah__pesan ubah__pesan--${item.role}${
              item.status ? ` ubah__pesan--${item.status}` : ""
            }`}
          >
            <Markdown text={item.text} />
            {item.usulan && !item.selesai ? (
              <div className="ubah__tombol">
                <button
                  type="button"
                  className="btn btn--primary btn--kecil"
                  disabled={loading}
                  onClick={() => void setujui(item.usulan!.id)}
                >
                  Ya, ubah
                </button>
                <button
                  type="button"
                  className="btn btn--kecil"
                  disabled={loading}
                  onClick={() => void batal(item.usulan!.id)}
                >
                  Batal
                </button>
              </div>
            ) : null}
            {item.pilihan && !item.selesai ? (
              <PilihanDropdown
                pilihan={item.pilihan}
                disabled={loading}
                onPakai={(perintah) => void kirim(perintah)}
              />
            ) : null}
          </article>
        ))}

        {loading ? (
          <article className="ubah__pesan ubah__pesan--bot bubble--loading">
            <span className="dot" />
            <span className="dot" />
            <span className="dot" />
          </article>
        ) : null}
        <div ref={akhirRef} />
      </div>

      <form
        className="ubah__form"
        onSubmit={(event) => {
          event.preventDefault();
          void kirim(input);
        }}
      >
        <input
          ref={inputRef}
          value={input}
          maxLength={300}
          placeholder="Contoh: ganti negara tujuan jadi Jepang"
          onChange={(event) => setInput(event.target.value)}
        />
        <button type="submit" className="btn btn--primary" disabled={loading || !input.trim()}>
          Kirim
        </button>
      </form>
    </section>
  );
}

/**
 * Dropdown saran dari daftar resmi. Memilih = mengirim perintah baku ke bot,
 * jadi tetap melewati aturan & tombol konfirmasi yang sama.
 */
function PilihanDropdown({
  pilihan,
  disabled,
  onPakai,
}: {
  pilihan: PilihanPerubahan;
  disabled: boolean;
  onPakai: (perintah: string) => void;
}) {
  const [nilai, setNilai] = useState(pilihan.opsi[0] ?? "");
  const [level, setLevel] = useState(3);

  function pakai() {
    if (!nilai) return;
    if (pilihan.bagian === "keterampilan") {
      onPakai(`tambah skill ${nilai} level ${level}`);
    } else {
      onPakai(pilihan.aksi === "ganti" ? `ganti minat jadi ${nilai}` : `tambah minat ${nilai}`);
    }
  }

  return (
    <div className="ubah__pilih">
      <span className="ubah__pilih-judul">{pilihan.judul}</span>
      <div className="ubah__pilih-baris">
        <select value={nilai} onChange={(e) => setNilai(e.target.value)} aria-label={pilihan.judul}>
          {pilihan.opsi.map((opsi) => (
            <option key={opsi} value={opsi}>
              {opsi}
            </option>
          ))}
        </select>
        {pilihan.pakai_level ? (
          <select
            className="ubah__pilih-level"
            value={level}
            title="Level 1-5"
            aria-label="Level"
            onChange={(e) => setLevel(Number(e.target.value))}
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                Level {n}
              </option>
            ))}
          </select>
        ) : null}
        <button type="button" className="btn btn--primary btn--kecil" disabled={disabled} onClick={pakai}>
          Pakai
        </button>
      </div>
    </div>
  );
}
