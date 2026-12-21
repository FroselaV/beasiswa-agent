import React, { useEffect, useState } from "react";
import { api } from "../api/client";

interface FinancePanelProps {
  refreshKey?: number;
}

interface CategoryDetail {
  kategori: string;
  label: string;
  alokasi: number;
  terpakai: number;
  sisa: number;
  persen_terpakai: number;
}

interface ExpenseItem {
  id: string;
  deskripsi: string;
  kategori: string;
  jumlah: number;
  tanggal: string;
}

interface FinanceSummary {
  mata_uang: string;
  anggaran_bulanan: number;
  total_terpakai: number;
  sisa_anggaran: number;
  rasio_terpakai_persen: number;
  status: string;
  rincian_kategori: CategoryDetail[];
  rekomendasi: string[];
  daftar_pengeluaran: ExpenseItem[];
}

const DEFAULT_CATEGORIES: CategoryDetail[] = [
  {
    kategori: "pokok",
    label: "Kebutuhan Pokok (50%)",
    alokasi: 0,
    terpakai: 0,
    sisa: 0,
    persen_terpakai: 0,
  },
  {
    kategori: "akademik",
    label: "Akademik & Beasiswa (20%)",
    alokasi: 0,
    terpakai: 0,
    sisa: 0,
    persen_terpakai: 0,
  },
  {
    kategori: "tabungan",
    label: "Tabungan & Darurat (20%)",
    alokasi: 0,
    terpakai: 0,
    sisa: 0,
    persen_terpakai: 0,
  },
  {
    kategori: "pribadi",
    label: "Kebutuhan Pribadi (10%)",
    alokasi: 0,
    terpakai: 0,
    sisa: 0,
    persen_terpakai: 0,
  },
];

const CATEGORY_BADGE: Record<string, { label: string; bg: string; color: string }> = {
  pokok: { label: "Pokok", bg: "#eff6ff", color: "#1d4ed8" },
  akademik: { label: "Akademik", bg: "#f5f3ff", color: "#6d28d9" },
  tabungan: { label: "Tabungan", bg: "#ecfdf5", color: "#047857" },
  pribadi: { label: "Pribadi", bg: "#fff7ed", color: "#c2410c" },
};

export function FinancePanel({ refreshKey = 0 }: FinancePanelProps) {
  const [summary, setSummary] = useState<FinanceSummary | null>(null);
  const [budgetInput, setBudgetInput] = useState("");
  const [currency, setCurrency] = useState("IDR");

  const [desc, setDesc] = useState("");
  const [category, setCategory] = useState("pokok");
  const [amount, setAmount] = useState("");

  const [targetName, setTargetName] = useState("Tes IELTS / TOEFL iBT");
  const [targetCost, setTargetCost] = useState("3200000");
  const [savedNow, setSavedNow] = useState("500000");
  const [monthsLeft, setMonthsLeft] = useState("4");
  const [simResult, setSimResult] = useState("");

  const [country, setCountry] = useState("Inggris");
  const [countryInfo, setCountryInfo] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadSummary = async () => {
    try {
      const data = await api.financeSummary() as FinanceSummary;
      setSummary(data);
      setCurrency(data.mata_uang || "IDR");
      if (data.anggaran_bulanan > 0 && !budgetInput) {
        setBudgetInput(String(data.anggaran_bulanan));
      }
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Gagal memuat ringkasan keuangan.");
    }
  };

  const loadCountryCost = async (selected: string) => {
    try {
      setCountryInfo(await api.financeCountryCost(selected));
    } catch {
      // Abaikan jika backend belum aktif
    }
  };

  useEffect(() => {
    void loadSummary();
    void loadCountryCost(country);
  }, [refreshKey]);

  const formatMoney = (val: number, cur = currency) =>
    new Intl.NumberFormat("id-ID", {
      style: "currency",
      currency: cur,
      maximumFractionDigits: 0,
    }).format(val || 0);

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.saveFinanceBudget({ anggaran_bulanan: Number(budgetInput) || 0, mata_uang: currency });
      await loadSummary();
    } catch (err: any) {
      setError(err.message || "Gagal menyimpan anggaran");
    } finally {
      setBusy(false);
    }
  };

  const handleAddExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!desc.trim() || Number(amount) <= 0) return;
    setBusy(true);
    setError("");
    try {
      await api.addFinanceExpense({ deskripsi: desc, kategori: category, jumlah: Number(amount) });
      setDesc("");
      setAmount("");
      await loadSummary();
    } catch (err: any) {
      setError(err.message || "Gagal mencatat pengeluaran");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteExpense = async (id: string) => {
    setError("");
    try {
      await api.deleteFinanceExpense(id);
      await loadSummary();
    } catch (err: any) {
      setError(err.message || "Gagal menghapus pengeluaran");
    }
  };

  const handleSimulate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const data = await api.simulateFinanceTarget({
        nama_target: targetName,
        target_biaya: Number(targetCost) || 0,
        dana_terkumpul: Number(savedNow) || 0,
        deadline_bulan: Number(monthsLeft) || 6,
      });
      setSimResult(data.catatan);
    } catch (err: any) {
      setError(err.message || "Gagal menghitung simulasi");
    }
  };

  const statusBadge = (() => {
    const st = summary?.status || "belum_diatur";
    if (st === "aman") return { text: "Arus Kas Aman", bg: "#dcfce7", color: "#15803d" };
    if (st === "waspada") return { text: "Waspada (>=80%)", bg: "#fef3c7", color: "#b45309" };
    if (st === "defisit") return { text: "Defisit Anggaran", bg: "#fee2e2", color: "#b91c1c" };
    return { text: "Anggaran Belum Diatur", bg: "#f1f5f9", color: "#475569" };
  })();

  const kategoriList = summary?.rincian_kategori?.length
    ? summary.rincian_kategori
    : DEFAULT_CATEGORIES;

  return (
    <div className="fin-wrap">
      <style>{`
        .fin-wrap {
          display: grid;
          gap: 1.25rem;
          color: #0f172a;
        }
        .fin-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          gap: 12px;
          flex-wrap: wrap;
        }
        .fin-title {
          margin: 0;
          font-size: 1.25rem;
          font-weight: 700;
          color: #0f172a;
        }
        .fin-subtitle {
          margin: 4px 0 0;
          font-size: 0.875rem;
          color: #64748b;
        }
        .fin-status-pill {
          padding: 6px 12px;
          border-radius: 999px;
          font-size: 0.78rem;
          font-weight: 600;
          white-space: nowrap;
        }
        .fin-alert {
          padding: 10px 14px;
          border-radius: 10px;
          background: #fef2f2;
          border: 1px solid #fecaca;
          color: #b91c1c;
          font-size: 0.85rem;
        }
        .fin-kpi-grid {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: 12px;
        }
        .fin-kpi {
          background: #f8fafc;
          border: 1px solid #e2e8f0;
          border-radius: 12px;
          padding: 14px 16px;
        }
        .fin-kpi-label {
          font-size: 0.78rem;
          font-weight: 600;
          color: #64748b;
          text-transform: uppercase;
          letter-spacing: 0.03em;
        }
        .fin-kpi-val {
          margin-top: 6px;
          font-size: 1.2rem;
          font-weight: 700;
          color: #0f172a;
        }
        .fin-section {
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 14px;
          padding: 16px;
          display: grid;
          gap: 12px;
        }
        .fin-sec-title {
          margin: 0;
          font-size: 0.92rem;
          font-weight: 700;
          color: #1e293b;
        }
        .fin-field {
          display: flex;
          flex-direction: column;
          gap: 5px;
        }
        .fin-label {
          font-size: 0.78rem;
          font-weight: 600;
          color: #475569;
        }
        .fin-input, .fin-select {
          width: 100%;
          box-sizing: border-box;
          height: 40px;
          padding: 0 12px;
          border: 1px solid #cbd5e1;
          border-radius: 10px;
          background: #ffffff;
          color: #0f172a;
          font-size: 0.875rem;
          outline: none;
          transition: border-color 0.15s, box-shadow 0.15s;
        }
        .fin-input:focus, .fin-select:focus {
          border-color: #2563eb;
          box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
        }
        .fin-btn {
          height: 40px;
          padding: 0 16px;
          border: none;
          border-radius: 10px;
          background: #2563eb;
          color: #ffffff;
          font-size: 0.875rem;
          font-weight: 600;
          cursor: pointer;
          white-space: nowrap;
          transition: background 0.15s;
        }
        .fin-btn:hover {
          background: #1d4ed8;
        }
        .fin-btn:disabled {
          opacity: 0.6;
          cursor: not-allowed;
        }
        .fin-btn-secondary {
          background: #0f172a;
        }
        .fin-btn-secondary:hover {
          background: #1e293b;
        }
        .fin-budget-row {
          display: grid;
          grid-template-columns: 130px 1fr auto;
          gap: 10px;
          align-items: end;
        }
        .fin-cat-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 10px;
        }
        .fin-cat-card {
          background: #f8fafc;
          border: 1px solid #e2e8f0;
          border-radius: 10px;
          padding: 12px;
        }
        .fin-cat-top {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          gap: 8px;
          font-size: 0.82rem;
        }
        .fin-bar-track {
          height: 7px;
          background: #e2e8f0;
          border-radius: 999px;
          margin-top: 8px;
          overflow: hidden;
        }
        .fin-bar-fill {
          height: 100%;
          border-radius: 999px;
          transition: width 0.25s ease;
        }
        .fin-expense-form {
          display: grid;
          grid-template-columns: 1.6fr 1fr 1fr auto;
          gap: 10px;
          align-items: end;
        }
        .fin-expense-list {
          list-style: none;
          margin: 4px 0 0;
          padding: 0;
          display: grid;
          gap: 8px;
        }
        .fin-expense-item {
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 12px;
          padding: 10px 12px;
          background: #f8fafc;
          border: 1px solid #e2e8f0;
          border-radius: 10px;
          font-size: 0.875rem;
        }
        .fin-del-btn {
          padding: 5px 10px;
          border: 1px solid #fecaca;
          border-radius: 8px;
          background: #fff;
          color: #dc2626;
          font-size: 0.78rem;
          font-weight: 600;
          cursor: pointer;
        }
        .fin-del-btn:hover {
          background: #fef2f2;
        }
        .fin-two-col {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 12px;
        }
        .fin-sim-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 10px;
        }
        .fin-callout {
          padding: 10px 12px;
          border-radius: 10px;
          background: #eff6ff;
          border: 1px solid #bfdbfe;
          color: #1e40af;
          font-size: 0.85rem;
          line-height: 1.45;
        }
        .fin-note-box {
          padding: 10px 14px;
          border-radius: 10px;
          background: #f8fafc;
          border: 1px solid #e2e8f0;
          font-size: 0.85rem;
          color: #334155;
        }
        @media (max-width: 860px) {
          .fin-kpi-grid,
          .fin-cat-grid,
          .fin-two-col,
          .fin-budget-row,
          .fin-expense-form {
            grid-template-columns: 1fr;
          }
        }
      `}</style>

      {/* Header */}
      <div className="fin-header">
        <div className="fin-brand-heading">
          <img src="/agents/agen keuangan.png" alt="" />
          <div><span className="agent-tab-heading__eyebrow">AGEN FINANSIAL</span>
          <h2 className="fin-title">Perencanaan Keuangan Mahasiswa</h2>
          <p className="fin-subtitle">
            Alokasi otomatis 50% Pokok · 20% Akademik &amp; Beasiswa · 20% Tabungan · 10% Pribadi
          </p>
          </div>
        </div>
        <span
          className="fin-status-pill"
          style={{ background: statusBadge.bg, color: statusBadge.color }}
        >
          {statusBadge.text}
        </span>
      </div>

      {error && <div className="fin-alert">{error}</div>}

      {/* 3 Kartu Ringkasan Utama */}
      <div className="fin-kpi-grid">
        <div className="fin-kpi">
          <div className="fin-kpi-label">Anggaran Bulanan</div>
          <div className="fin-kpi-val">
            {formatMoney(summary?.anggaran_bulanan ?? 0)}
          </div>
        </div>
        <div className="fin-kpi">
          <div className="fin-kpi-label">
            Total Terpakai ({summary?.rasio_terpakai_persen ?? 0}%)
          </div>
          <div className="fin-kpi-val">
            {formatMoney(summary?.total_terpakai ?? 0)}
          </div>
        </div>
        <div className="fin-kpi">
          <div className="fin-kpi-label">Sisa Anggaran</div>
          <div
            className="fin-kpi-val"
            style={{
              color: (summary?.sisa_anggaran ?? 0) < 0 ? "#dc2626" : "#16a34a",
            }}
          >
            {formatMoney(summary?.sisa_anggaran ?? 0)}
          </div>
        </div>
      </div>

      {/* Section 1: Atur Anggaran & Pos Alokasi */}
      <div className="fin-section">
        <h3 className="fin-sec-title">Anggaran Bulanan &amp; Pembagian Pos</h3>
        <form onSubmit={handleSaveBudget} className="fin-budget-row">
          <div className="fin-field">
            <label className="fin-label">Mata Uang</label>
            <select
              className="fin-select"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              <option value="IDR">IDR (Rp)</option>
              <option value="USD">USD ($)</option>
              <option value="GBP">GBP (£)</option>
              <option value="AUD">AUD (A$)</option>
              <option value="EUR">EUR (€)</option>
              <option value="JPY">JPY (¥)</option>
            </select>
          </div>
          <div className="fin-field">
            <label className="fin-label">Total Anggaran per Bulan</label>
            <input
              className="fin-input"
              type="number"
              min="0"
              placeholder="Contoh: 2500000"
              value={budgetInput}
              onChange={(e) => setBudgetInput(e.target.value)}
            />
          </div>
          <button type="submit" className="fin-btn" disabled={busy}>
            Simpan Anggaran
          </button>
        </form>

        <div className="fin-cat-grid">
          {kategoriList.map((kat) => {
            const barWidth = Math.min(100, kat.persen_terpakai);
            const over = kat.persen_terpakai > 100;
            return (
              <div key={kat.kategori} className="fin-cat-card">
                <div className="fin-cat-top">
                  <strong style={{ color: "#1e293b" }}>{kat.label}</strong>
                  <span style={{ color: "#64748b", fontWeight: 600 }}>
                    {kat.persen_terpakai}%
                  </span>
                </div>
                <div style={{ marginTop: 4, fontSize: "0.82rem", color: "#334155" }}>
                  {formatMoney(kat.terpakai)} / {formatMoney(kat.alokasi)}
                </div>
                <div className="fin-bar-track">
                  <div
                    className="fin-bar-fill"
                    style={{
                      width: `${barWidth}%`,
                      background: over ? "#dc2626" : "#2563eb",
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        {summary && summary.rekomendasi.length > 0 && (
          <div className="fin-note-box">
            <strong>Evaluasi Arus Kas:</strong>
            <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
              {summary.rekomendasi.map((r, idx) => (
                <li key={idx}>{r}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Section 2: Catat & Riwayat Pengeluaran */}
      <div className="fin-section">
        <h3 className="fin-sec-title">Catat Pengeluaran Bulan Ini</h3>
        <form onSubmit={handleAddExpense} className="fin-expense-form">
          <div className="fin-field">
            <label className="fin-label">Keterangan</label>
            <input
              className="fin-input"
              type="text"
              placeholder="Mis. Makan siang / Tryout IELTS"
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              required
            />
          </div>
          <div className="fin-field">
            <label className="fin-label">Kategori Pos</label>
            <select
              className="fin-select"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="pokok">Kebutuhan Pokok</option>
              <option value="akademik">Akademik &amp; Beasiswa</option>
              <option value="tabungan">Tabungan</option>
              <option value="pribadi">Pribadi</option>
            </select>
          </div>
          <div className="fin-field">
            <label className="fin-label">Nominal ({currency})</label>
            <input
              className="fin-input"
              type="number"
              min="1"
              placeholder="Contoh: 35000"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="fin-btn" disabled={busy}>
            + Catat
          </button>
        </form>

        {summary && summary.daftar_pengeluaran.length > 0 ? (
          <ul className="fin-expense-list">
            {summary.daftar_pengeluaran.map((item) => {
              const badge = CATEGORY_BADGE[item.kategori] || {
                label: item.kategori,
                bg: "#f1f5f9",
                color: "#475569",
              };
              return (
                <li key={item.id} className="fin-expense-item">
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <span
                      style={{
                        padding: "3px 8px",
                        borderRadius: 6,
                        fontSize: "0.75rem",
                        fontWeight: 600,
                        background: badge.bg,
                        color: badge.color,
                      }}
                    >
                      {badge.label}
                    </span>
                    <strong>{item.deskripsi}</strong>
                    <span style={{ color: "#94a3b8", fontSize: "0.78rem" }}>{item.tanggal}</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <strong>{formatMoney(item.jumlah)}</strong>
                    <button
                      type="button"
                      className="fin-del-btn"
                      onClick={() => handleDeleteExpense(item.id)}
                    >
                      Hapus
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        ) : (
          <p style={{ margin: 0, fontSize: "0.84rem", color: "#94a3b8" }}>
            Belum ada pengeluaran tercatat untuk bulan ini.
          </p>
        )}
      </div>

      {/* Section 3: Simulasi Tabungan & Estimasi Negara Tujuan */}
      <div className="fin-two-col">
        <div className="fin-section">
          <h3 className="fin-sec-title">Simulasi Dana Persiapan Beasiswa</h3>
          <form onSubmit={handleSimulate} style={{ display: "grid", gap: 10 }}>
            <div className="fin-field">
              <label className="fin-label">Nama Target</label>
              <input
                className="fin-input"
                type="text"
                placeholder="Mis. Tes IELTS / TOEFL iBT"
                value={targetName}
                onChange={(e) => setTargetName(e.target.value)}
              />
            </div>
            <div className="fin-sim-grid">
              <div className="fin-field">
                <label className="fin-label">Biaya Target</label>
                <input
                  className="fin-input"
                  type="number"
                  value={targetCost}
                  onChange={(e) => setTargetCost(e.target.value)}
                />
              </div>
              <div className="fin-field">
                <label className="fin-label">Dana Terkumpul</label>
                <input
                  className="fin-input"
                  type="number"
                  value={savedNow}
                  onChange={(e) => setSavedNow(e.target.value)}
                />
              </div>
            </div>
            <div className="fin-budget-row" style={{ gridTemplateColumns: "1fr auto" }}>
              <div className="fin-field">
                <label className="fin-label">Target Waktu (Bulan)</label>
                <input
                  className="fin-input"
                  type="number"
                  min="1"
                  max="60"
                  value={monthsLeft}
                  onChange={(e) => setMonthsLeft(e.target.value)}
                />
              </div>
              <button type="submit" className="fin-btn fin-btn-secondary">
                Hitung Simulasi
              </button>
            </div>
          </form>
          {simResult && <div className="fin-callout">{simResult}</div>}
        </div>

        <div className="fin-section" style={{ alignContent: "start" }}>
          <h3 className="fin-sec-title">Estimasi Biaya Hidup Negara Tujuan</h3>
          <div className="fin-field">
            <label className="fin-label">Pilih Negara Tujuan</label>
            <select
              className="fin-select"
              value={country}
              onChange={(e) => {
                setCountry(e.target.value);
                void loadCountryCost(e.target.value);
              }}
            >
              <option value="Indonesia">Indonesia</option>
              <option value="Inggris">Inggris</option>
              <option value="Amerika Serikat">Amerika Serikat</option>
              <option value="Australia">Australia</option>
              <option value="Jepang">Jepang</option>
              <option value="Korea Selatan">Korea Selatan</option>
              <option value="Belanda">Belanda</option>
            </select>
          </div>
          {countryInfo ? (
            <div className="fin-callout">
              <div>
                <strong>Biaya Hidup:</strong> {countryInfo.biaya_hidup_bulanan} / bulan
              </div>
              <div style={{ marginTop: 4 }}>
                <strong>Dana Persiapan Awal:</strong> Rp{" "}
                {Number(countryInfo.dana_persiapan_awal).toLocaleString("id-ID")}
              </div>
              <div style={{ marginTop: 6, fontSize: "0.8rem", opacity: 0.9 }}>
                {countryInfo.rincian}
              </div>
            </div>
          ) : (
            <div className="fin-note-box">
              Pilih negara untuk melihat estimasi biaya hidup bulanan dan dana persiapan awal.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
