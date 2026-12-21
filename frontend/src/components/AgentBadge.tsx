import type { AgentName } from "../types";

const LABELS: Record<AgentName, string> = {
  profile_agent: "Profil & Pengembangan",
  scholarship_agent: "Rekomendasi Beasiswa",
  campus_agent: "Kampus & Program Studi",
};

const KELAS: Record<AgentName, string> = {
  profile_agent: "badge badge--profile",
  scholarship_agent: "badge badge--scholarship",
  campus_agent: "badge badge--campus",
};

export function AgentBadge({ name }: { name: AgentName }) {
  return <span className={KELAS[name] ?? "badge"}>{LABELS[name] ?? name}</span>;
}
