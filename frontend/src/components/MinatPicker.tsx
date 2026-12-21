import { useEffect, useMemo, useRef, useState } from "react";

import type { MinatOptions } from "../types";

interface Props {
  value: string[];
  options: MinatOptions | null;
  onChange: (minat: string[]) => void;
}

/** Huruf kecil + tanpa aksen, supaya pencarian tidak peka penulisan. */
function normal(teks: string): string {
  return teks
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

/**
 * Pemilih bidang minat: dropdown yang bisa dicari.
 *
 * Kotak ketik HANYA untuk mencari. Minat yang tidak ada di daftar tidak bisa
 * ditambahkan, sehingga profil tidak berisi minat asal-asalan.
 */
export function MinatPicker({ value, options, onChange }: Props) {
  const [cari, setCari] = useState("");
  const [buka, setBuka] = useState(false);
  const [aktif, setAktif] = useState(0);
  const daftarRef = useRef<HTMLDivElement>(null);

  const maks = options?.maks ?? 5;
  const penuh = value.length >= maks;

  // Hasil pencarian per kategori; minat yang sudah dipilih disembunyikan.
  const grup = useMemo(() => {
    if (!options) return [];
    const kata = normal(cari).split(/\s+/).filter(Boolean);
    return options.kategori
      .map((kategori) => ({
        nama: kategori.nama,
        minat: kategori.minat.filter((minat) => {
          if (value.includes(minat)) return false;
          const teks = normal(minat);
          return kata.every((k) => teks.includes(k));
        }),
      }))
      .filter((kategori) => kategori.minat.length > 0);
  }, [options, cari, value]);

  // Saat daftar dibuka, geser panel profil supaya daftar terlihat utuh.
  useEffect(() => {
    if (buka) daftarRef.current?.scrollIntoView({ block: "nearest" });
  }, [buka]);

  const rata = useMemo(() => grup.flatMap((kategori) => kategori.minat), [grup]);

  function pilih(minat: string) {
    if (penuh || value.includes(minat)) return;
    onChange([...value, minat]);
    setCari("");
    setAktif(0);
  }

  function hapus(minat: string) {
    onChange(value.filter((item) => item !== minat));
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
      {value.length > 0 ? (
        <div className="country-chips">
          {value.map((item) => (
            <span key={item} className="country-chip country-chip--kecil">
              {item}
              <button type="button" title="Hapus" onClick={() => hapus(item)}>
                ×
              </button>
            </span>
          ))}
        </div>
      ) : (
        <p className="blok__kosong">Belum dipilih.</p>
      )}

      <div className="minat-picker__kotak">
        <input
          value={cari}
          disabled={penuh || !options}
          placeholder={
            !options
              ? "Memuat daftar minat…"
              : penuh
                ? `Maksimal ${maks} minat`
                : "Cari minat, mis. data, hukum, desain…"
          }
          onFocus={() => setBuka(true)}
          onBlur={() => setBuka(false)}
          onChange={(e) => {
            setCari(e.target.value);
            setAktif(0);
            setBuka(true);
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
              // Enter hanya memilih dari daftar; teks bebas tidak pernah disimpan.
              e.preventDefault();
              if (rata[aktif]) pilih(rata[aktif]);
            } else if (e.key === "Escape") {
              setBuka(false);
            }
          }}
        />

        {buka && options && !penuh ? (
          <div className="minat-picker__daftar" ref={daftarRef} role="listbox">
            {grup.length === 0 ? (
              <p className="minat-picker__kosong">
                “{cari}” tidak ada di daftar. Pilih minat yang tersedia.
              </p>
            ) : (
              grup.map((kategori) => (
                <div key={kategori.nama}>
                  <p className="minat-picker__grup">{kategori.nama}</p>
                  {kategori.minat.map((minat) => {
                    indeks += 1;
                    const nomor = indeks;
                    return (
                      <button
                        key={minat}
                        type="button"
                        role="option"
                        aria-selected={nomor === aktif}
                        data-indeks={nomor}
                        className={
                          nomor === aktif
                            ? "minat-picker__opsi minat-picker__opsi--aktif"
                            : "minat-picker__opsi"
                        }
                        // mousedown supaya pilihan tercatat sebelum input kehilangan fokus
                        onMouseDown={(e) => {
                          e.preventDefault();
                          pilih(minat);
                        }}
                        onMouseEnter={() => setAktif(nomor)}
                      >
                        {minat}
                      </button>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        ) : null}
      </div>
      <p className="minat-picker__info">
        {value.length}/{maks} dipilih · ketik untuk mencari, klik untuk memilih
      </p>
    </div>
  );
}
