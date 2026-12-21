import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "../api/client";
import type { KeterampilanOptions, Skill } from "../types";

interface Props {
  value: Skill[];
  options: KeterampilanOptions | null;
  onChange: (skills: Skill[]) => void;
}

function normal(teks: string): string {
  return teks
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

/**
 * Pemilih keterampilan: dropdown yang bisa dicari + "tambah sendiri".
 *
 * Keterampilan di luar daftar boleh ditambahkan, tetapi dicek dulu ke server
 * (harus masuk akal untuk studi/kerja). Kalau ditolak, ditawarkan yang mirip.
 */
export function KeterampilanPicker({ value, options, onChange }: Props) {
  const [cari, setCari] = useState("");
  const [buka, setBuka] = useState(false);
  const [aktif, setAktif] = useState(0);
  const [mengecek, setMengecek] = useState(false);
  const [tolak, setTolak] = useState<{ alasan: string; saran: string[] } | null>(null);
  const daftarRef = useRef<HTMLDivElement>(null);

  const maks = options?.maks ?? 10;
  const penuh = value.length >= maks;
  const dimiliki = useMemo(() => new Set(value.map((s) => normal(s.name))), [value]);
  const resmi = useMemo(
    () => new Set((options?.kategori ?? []).flatMap((k) => k.keterampilan).map(normal)),
    [options],
  );

  const grup = useMemo(() => {
    if (!options) return [];
    const kata = normal(cari).split(/\s+/).filter(Boolean);
    return options.kategori
      .map((k) => ({
        nama: k.nama,
        isi: k.keterampilan.filter((nama) => {
          if (dimiliki.has(normal(nama))) return false;
          const teks = `${normal(nama)} ${normal(k.nama)}`;
          return kata.every((kk) => teks.includes(kk));
        }),
      }))
      .filter((k) => k.isi.length > 0);
  }, [options, cari, dimiliki]);

  const rata = useMemo(() => grup.flatMap((k) => k.isi), [grup]);
  const teksCari = cari.trim();
  const bolehSendiri =
    !!options?.boleh_tambah_sendiri &&
    teksCari.length >= 2 &&
    !resmi.has(normal(teksCari)) &&
    !dimiliki.has(normal(teksCari));

  useEffect(() => {
    if (buka) daftarRef.current?.scrollIntoView({ block: "nearest" });
  }, [buka]);

  function tambah(nama: string) {
    if (penuh || dimiliki.has(normal(nama))) return;
    onChange([...value, { name: nama, level: 3 }]);
    setCari("");
    setAktif(0);
    setTolak(null);
  }

  async function tambahSendiri() {
    if (!bolehSendiri || mengecek) return;
    setMengecek(true);
    setTolak(null);
    try {
      const hasil = await api.cekKeterampilan(teksCari);
      if (hasil.ok) {
        tambah(hasil.nama);
        setBuka(false);
      } else {
        setTolak({ alasan: hasil.alasan, saran: (hasil.saran ?? []).filter((s) => !dimiliki.has(normal(s))) });
      }
    } catch (cause) {
      setTolak({
        alasan: cause instanceof Error ? cause.message : "Gagal mengecek keterampilan.",
        saran: [],
      });
    } finally {
      setMengecek(false);
    }
  }

  function ubahLevel(index: number, level: number) {
    onChange(value.map((s, i) => (i === index ? { ...s, level } : s)));
  }

  function hapus(index: number) {
    onChange(value.filter((_, i) => i !== index));
  }

  function geser(langkah: number) {
    if (rata.length === 0) return;
    const berikut = (aktif + langkah + rata.length) % rata.length;
    setAktif(berikut);
    daftarRef.current
      ?.querySelector<HTMLElement>(`[data-indeks="${berikut}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }

  let indeks = -1;

  return (
    <div className="minat-picker">
      {value.length === 0 ? (
        <p className="blok__kosong">Belum ada. Cari dari daftar, mis. “Python”, “Public Speaking”.</p>
      ) : null}

      {value.map((item, index) => (
        <div className="baris" key={`${item.name}-${index}`}>
          <span className="skill-nama" title={item.name}>
            {item.name}
            {options && !resmi.has(normal(item.name)) ? (
              <span className="skill-tambahan" title="Ditambahkan sendiri (di luar daftar)">
                tambahan
              </span>
            ) : null}
          </span>
          <select
            value={item.level}
            title="Tingkat 1-5"
            onChange={(e) => ubahLevel(index, Number(e.target.value))}
          >
            {[1, 2, 3, 4, 5].map((nilai) => (
              <option key={nilai} value={nilai}>
                {nilai}
              </option>
            ))}
          </select>
          <button type="button" className="baris__hapus" title="Hapus" onClick={() => hapus(index)}>
            ×
          </button>
        </div>
      ))}

      <div className="minat-picker__kotak">
        <input
          value={cari}
          disabled={penuh || !options}
          placeholder={
            !options
              ? "Memuat daftar keterampilan…"
              : penuh
                ? `Maksimal ${maks} keterampilan`
                : "Cari keterampilan, mis. python, excel, desain…"
          }
          onFocus={() => setBuka(true)}
          onBlur={() => setBuka(false)}
          onChange={(e) => {
            setCari(e.target.value);
            setAktif(0);
            setBuka(true);
            setTolak(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setBuka(true);
              geser(1);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              geser(-1);
            } else if (e.key === "Enter") {
              e.preventDefault();
              if (rata[aktif]) tambah(rata[aktif]);
              else void tambahSendiri();
            } else if (e.key === "Escape") {
              setBuka(false);
            }
          }}
        />

        {buka && options && !penuh ? (
          <div className="minat-picker__daftar" ref={daftarRef} role="listbox">
            {grup.map((k) => (
              <div key={k.nama}>
                <p className="minat-picker__grup">{k.nama}</p>
                {k.isi.map((nama) => {
                  indeks += 1;
                  const nomor = indeks;
                  return (
                    <button
                      key={nama}
                      type="button"
                      role="option"
                      aria-selected={nomor === aktif}
                      data-indeks={nomor}
                      className={
                        nomor === aktif
                          ? "minat-picker__opsi minat-picker__opsi--aktif"
                          : "minat-picker__opsi"
                      }
                      onMouseDown={(e) => {
                        e.preventDefault();
                        tambah(nama);
                      }}
                      onMouseEnter={() => setAktif(nomor)}
                    >
                      {nama}
                    </button>
                  );
                })}
              </div>
            ))}
            {grup.length === 0 && !bolehSendiri ? (
              <p className="minat-picker__kosong">Tidak ada yang cocok.</p>
            ) : null}
            {bolehSendiri ? (
              <button
                type="button"
                className="minat-picker__opsi skill-sendiri"
                disabled={mengecek}
                onMouseDown={(e) => {
                  e.preventDefault();
                  void tambahSendiri();
                }}
              >
                {mengecek ? "Mengecek…" : `＋ Tambah “${teksCari}” sendiri (dicek dulu)`}
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      {tolak ? (
        <div className="skill-tolak">
          <p className="minat-picker__peringatan">✗ {tolak.alasan}</p>
          {tolak.saran.length ? (
            <div className="skill-saran">
              <span>Mungkin maksudmu:</span>
              {tolak.saran.map((nama) => (
                <button key={nama} type="button" className="chip" onClick={() => tambah(nama)}>
                  {nama}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <p className="minat-picker__info">
        {value.length}/{maks} · pilih dari daftar, atau tambah sendiri asal masuk akal
      </p>
    </div>
  );
}
