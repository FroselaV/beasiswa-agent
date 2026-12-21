import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { AgentChatResponse } from "../types";
import { Markdown } from "./Markdown";

export interface AgentInfo {
  agent: string;
  label: string;
  /** Nama pendek untuk tombol, mis. "Agent Ujian". */
  short: string;
  contoh: string[];
}

export interface PesanAgent {
  id: string;
  role: "user" | "assistant";
  text: string;
  status?: AgentChatResponse["status"];
  redirect?: AgentChatResponse["redirect"];
}

interface Props {
  info: AgentInfo;
  open: boolean;
  messages: PesanAgent[];
  /** Pertanyaan yang dibawa dari agent lain; dikirim otomatis sekali. */
  pending?: string | null;
  onOpenChange: (open: boolean) => void;
  onMessages: (updater: (prev: PesanAgent[]) => PesanAgent[]) => void;
  onPendingSent: () => void;
  onRedirect: (agent: string, question: string) => void;
  /** Dipanggil saat perintah lewat chatbot mengubah data agar dashboard ikut diperbarui. */
  onDataChanged?: () => void;
}

let counter = 0;
const nextId = () => `ac-${++counter}`;

function IkonChat() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.2 3.6c-.5.4-1.3.1-1.3-.6V16A2.5 2.5 0 0 1 4 13.5v-8Z"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinejoin="round"
      />
      <path d="M8.5 8.5h7M8.5 11.5h4.5" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
    </svg>
  );
}

/**
 * Chatbot mengambang (kanan bawah) yang terikat pada SATU agent.
 * Pertanyaan milik agent lain ditolak dan diberi tombol pindah.
 */
export function AgentChatWidget({
  info,
  open,
  messages,
  pending,
  onOpenChange,
  onMessages,
  onPendingSent,
  onRedirect,
  onDataChanged,
}: Props) {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, loading, open]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open, info.agent]);

  async function kirim(teks: string) {
    const isi = teks.trim();
    if (!isi || loading) return;
    setInput("");
    // Pertanyaan sebelumnya dikirim sebagai konteks, supaya pertanyaan lanjutan
    // seperti "aku belum paham" tetap dimengerti.
    const riwayat = messages
      .filter((pesan) => pesan.role === "user")
      .slice(-4)
      .map((pesan) => pesan.text);
    onMessages((prev) => [...prev, { id: nextId(), role: "user", text: isi }]);
    setLoading(true);
    try {
      const hasil = await api.chatAgent(info.agent, isi, riwayat);
      const aksi = hasil.aksi as unknown as
        | (Record<string, unknown> & { tipe?: string })
        | undefined;
      const soalDiganti = aksi?.tipe === "soal_diganti";
      const sesiDimulai = aksi?.tipe === "sesi_dimulai";
      // Soal latihan diganti lewat chatbot: beri tahu tab Ujian agar ikut berubah.
      if (soalDiganti) {
        window.dispatchEvent(new CustomEvent("soal-diganti", { detail: aksi }));
      }
      // Latihan dimulai lewat chatbot: buka sesinya langsung di tab Ujian.
      if (sesiDimulai) {
        window.dispatchEvent(new CustomEvent("ujian-dimulai", { detail: aksi }));
      }
      const dataBerubah =
        Boolean((hasil as AgentChatResponse & { data_changed?: boolean }).data_changed) ||
        soalDiganti ||
        sesiDimulai;
      if (dataBerubah) {
        onDataChanged?.();
      }
      onMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "assistant",
          text: hasil.answer,
          status: hasil.status,
          redirect: hasil.redirect,
        },
      ]);
    } catch (cause) {
      onMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "assistant",
          text: `⚠ ${cause instanceof Error ? cause.message : "Gagal menghubungi server."}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  // Pertanyaan yang dialihkan dari agent lain langsung dikirim ke agent ini.
  const terkirimRef = useRef<string | null>(null);
  useEffect(() => {
    if (!pending) {
      terkirimRef.current = null;
      return;
    }
    // Ref mencegah pengiriman ganda (React StrictMode menjalankan efek dua kali).
    if (open && terkirimRef.current !== pending) {
      terkirimRef.current = pending;
      onPendingSent();
      void kirim(pending);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, pending, info.agent]);

  // Pertanyaan user tepat sebelum balasan "dialihkan" (untuk dibawa pindah).
  function pertanyaanSebelum(index: number): string {
    for (let i = index - 1; i >= 0; i -= 1) {
      if (messages[i].role === "user") return messages[i].text;
    }
    return "";
  }

  if (!open) {
    return (
      <button
        type="button"
        className="agent-chat__fab"
        onClick={() => onOpenChange(true)}
        aria-label={`Buka chatbot ${info.label}`}
      >
        <IkonChat />
        <span>Tanya {info.short}</span>
      </button>
    );
  }

  return (
    <section className="agent-chat" aria-label={`Chatbot ${info.label}`}>
      <header className="agent-chat__head">
        <div className="agent-chat__ikon" aria-hidden="true">
          <IkonChat />
        </div>
        <div className="agent-chat__judul">
          <strong>Chatbot {info.short}</strong>
          <span>Hanya menjawab seputar {info.label}</span>
        </div>
        <button
          type="button"
          className="agent-chat__tutup"
          onClick={() => onOpenChange(false)}
          aria-label="Tutup chatbot"
        >
          ×
        </button>
      </header>

      <div className="agent-chat__isi">
        {messages.length === 0 ? (
          <div className="agent-chat__sapa">
            <p>
              Halo! Saya khusus membantu <strong>{info.label}</strong>. Pertanyaan di luar
              bidang ini akan saya arahkan ke agent yang tepat.
            </p>
            <div className="agent-chat__contoh">
              {info.contoh.map((item) => (
                <button key={item} type="button" onClick={() => void kirim(item)}>
                  {item}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {messages.map((pesan, index) => (
          <article
            key={pesan.id}
            className={`agent-chat__pesan agent-chat__pesan--${pesan.role}${
              pesan.status === "dialihkan" || pesan.status === "di_luar_topik"
                ? " agent-chat__pesan--tolak"
                : ""
            }`}
          >
            <Markdown text={pesan.text} />
            {pesan.redirect?.tab ? (
              <button
                type="button"
                className="agent-chat__pindah"
                onClick={() => onRedirect(pesan.redirect!.agent, pertanyaanSebelum(index))}
              >
                Pindah ke {pesan.redirect.label} →
              </button>
            ) : null}
          </article>
        ))}

        {loading ? (
          <article className="agent-chat__pesan agent-chat__pesan--assistant bubble--loading">
            <span className="dot" />
            <span className="dot" />
            <span className="dot" />
          </article>
        ) : null}
        <div ref={endRef} />
      </div>

      <form
        className="agent-chat__form"
        onSubmit={(event) => {
          event.preventDefault();
          void kirim(input);
        }}
      >
        <textarea
          ref={inputRef}
          value={input}
          rows={1}
          placeholder={`Tanya soal ${info.short.replace("Agent ", "").toLowerCase()}…`}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void kirim(input);
            }
          }}
        />
        <button type="submit" className="btn btn--primary" disabled={loading || !input.trim()}>
          Kirim
        </button>
      </form>
    </section>
  );
}
