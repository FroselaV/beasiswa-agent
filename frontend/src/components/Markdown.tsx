import type { ReactNode } from "react";

/**
 * Perender markdown ringan untuk jawaban agent.
 *
 * Tanpa dependensi tambahan: hanya yang benar-benar dipakai agent —
 * **tebal**, `kode`, [tautan](url), URL mentah, judul ###, daftar (- / 1.),
 * dan baris menjorok sebagai rincian butir.
 *
 * Catatan penting: butir bernomor yang dipisah baris kosong atau rincian
 * menjorok HARUS tetap dalam satu <ol>, kalau tidak penomoran akan kembali ke 1.
 */

const POLA_INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\)|https?:\/\/[^\s)]+)/g;

function renderInline(teks: string, kunci: string): ReactNode[] {
  const bagian = teks.split(POLA_INLINE).filter((potongan) => potongan !== "");
  return bagian.map((potongan, index) => {
    const kunciBagian = `${kunci}-${index}`;

    if (potongan.startsWith("**") && potongan.endsWith("**")) {
      return <strong key={kunciBagian}>{potongan.slice(2, -2)}</strong>;
    }
    if (potongan.startsWith("`") && potongan.endsWith("`")) {
      return <code key={kunciBagian}>{potongan.slice(1, -1)}</code>;
    }

    const tautan = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(potongan);
    if (tautan) {
      return (
        <a key={kunciBagian} href={tautan[2]} target="_blank" rel="noreferrer">
          {tautan[1]}
        </a>
      );
    }

    if (/^https?:\/\//.test(potongan)) {
      const bersih = potongan.replace(/[.,;)]+$/, "");
      return (
        <a key={kunciBagian} href={bersih} target="_blank" rel="noreferrer">
          {bersih}
        </a>
      );
    }

    return <span key={kunciBagian}>{potongan}</span>;
  });
}

interface Butir {
  teks: string;
  rincian: string[];
}

export function Markdown({ text }: { text: string }) {
  const baris = (text ?? "").replace(/\r\n/g, "\n").split("\n");
  const blok: ReactNode[] = [];

  let daftar: Butir[] = [];
  let jenis: "ul" | "ol" | null = null;

  function tutupDaftar() {
    if (!jenis || daftar.length === 0) {
      daftar = [];
      jenis = null;
      return;
    }

    const kunci = `daftar-${blok.length}`;
    const isi = daftar.map((butir, index) => (
      <li key={`${kunci}-${index}`}>
        {renderInline(butir.teks, `${kunci}-${index}`)}
        {butir.rincian.map((rincian, i) => (
          <span key={`${kunci}-${index}-r${i}`} className="md__sub">
            {renderInline(rincian, `${kunci}-${index}-r${i}`)}
          </span>
        ))}
      </li>
    ));

    blok.push(jenis === "ul" ? <ul key={kunci}>{isi}</ul> : <ol key={kunci}>{isi}</ol>);
    daftar = [];
    jenis = null;
  }

  baris.forEach((mentah, index) => {
    const baris2 = mentah.trimEnd();
    const kunciBaris = `b-${index}`;

    // Baris kosong TIDAK menutup daftar: butir bernomor sering dipisah baris
    // kosong, dan menutup daftar akan mengulang penomoran dari 1.
    if (baris2.trim() === "") {
      return;
    }

    const butir = /^\s*[-•*]\s+(.*)$/.exec(baris2);
    if (butir) {
      if (jenis === "ol") tutupDaftar();
      jenis = "ul";
      daftar.push({ teks: butir[1], rincian: [] });
      return;
    }

    const nomor = /^\s*\d+[.)]\s+(.*)$/.exec(baris2);
    if (nomor) {
      if (jenis === "ul") tutupDaftar();
      jenis = "ol";
      daftar.push({ teks: nomor[1], rincian: [] });
      return;
    }

    // Rincian menjorok menempel pada butir terakhir.
    if (/^\s{2,}\S/.test(mentah) && daftar.length > 0) {
      daftar[daftar.length - 1].rincian.push(baris2.trim());
      return;
    }

    tutupDaftar();

    const judul = /^\s*#{1,4}\s+(.*)$/.exec(baris2);
    if (judul) {
      blok.push(
        <p key={kunciBaris} className="md__judul">
          {renderInline(judul[1], kunciBaris)}
        </p>,
      );
      return;
    }

    if (/^\s{2,}\S/.test(mentah)) {
      blok.push(
        <p key={kunciBaris} className="md__sub">
          {renderInline(baris2.trim(), kunciBaris)}
        </p>,
      );
      return;
    }

    blok.push(<p key={kunciBaris}>{renderInline(baris2.trim(), kunciBaris)}</p>);
  });

  tutupDaftar();

  return <div className="md">{blok}</div>;
}
