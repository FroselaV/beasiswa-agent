import type {
  AgentChatResponse,
  ChatResponse,
  Health,
  ExamGantiResponse,
  KuotaPerubahan,
  CekKeterampilan,
  KeterampilanOptions,
  MinatOptions,
  ProfileChangeItem,
  ProfileChangeResponse,
  ProfileAnalysis,
  ActivityResponse,
  CampusCandidate,
  NotificationResult,
  NotificationStatus,
  ConflictResponse,
  ExamHasil,
  ExamJawaban,
  ExamMulai,
  ReminderResponse,
  ScheduleResponse,
  CampusSearchResult,
  ProgramSummary,
  RecommendationResponse,
  ResourceResponse,
  ProgramMatch,
  Scholarship,
  ScholarshipCandidate,
  StudentProfile,
  StudyProgram,
  SyncStatus,
  University,
} from "../types";

/** Kosong = memakai proxy Vite (/api -> 127.0.0.1:8000). */
const BASE_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? "";
let accessToken: string | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export interface AuthSession {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: { id: string; name: string; email: string };
  student: StudentProfile | null;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    let pesan = `Permintaan gagal (HTTP ${response.status})`;
    try {
      const data = (await response.json()) as {
        error?: string;
        detail?: string | { loc?: (string | number)[]; msg?: string }[];
      };

      if (typeof data.error === "string" && data.error) {
        pesan = data.error;
      } else if (typeof data.detail === "string") {
        pesan = data.detail;
      } else if (Array.isArray(data.detail)) {
        // Validasi FastAPI: tampilkan field yang bermasalah, bukan hanya kodenya.
        pesan = data.detail
          .map((item) => {
            const field = (item.loc ?? []).filter((x) => x !== "body").join(".");
            return `${field || "data"}: ${item.msg ?? "tidak sah"}`;
          })
          .join(" · ");
      }
    } catch {
      /* biarkan pesan bawaan */
    }
    throw new ApiError(pesan, response.status);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),

  register: (payload: { name: string; email: string; password: string }) =>
    request<AuthSession>("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),

  login: (payload: { email: string; password: string }) =>
    request<AuthSession>("/api/auth/login", { method: "POST", body: JSON.stringify(payload) }),

  me: () => request<{ user: AuthSession["user"]; student: StudentProfile | null }>("/api/auth/me"),

  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),

  chat: (message: string, sessionId?: string) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, session_id: sessionId }),
    }),

  currentProfile: () =>
    request<{ student: StudentProfile | null }>("/api/students/current"),

  chatAgent: (agent: string, message: string, history: string[] = []) =>
    request<AgentChatResponse>(`/api/chat/agent/${agent}`, {
      method: "POST",
      body: JSON.stringify({ message, history }),
    }),

  minatOptions: () => request<MinatOptions>("/api/students/minat-options"),

  keterampilanOptions: () => request<KeterampilanOptions>("/api/students/keterampilan-options"),

  cekKeterampilan: (nama: string) =>
    request<CekKeterampilan>("/api/students/keterampilan/cek", {
      method: "POST",
      body: JSON.stringify({ nama }),
    }),

  changePropose: (message: string) =>
    request<ProfileChangeResponse>("/api/students/changes/propose", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),

  changeConfirm: (id: string) =>
    request<ProfileChangeResponse>(`/api/students/changes/${id}/confirm`, { method: "POST" }),

  changeCancel: (id: string) =>
    request<ProfileChangeResponse>(`/api/students/changes/${id}/cancel`, { method: "POST" }),

  changeHistory: () =>
    request<{ items: ProfileChangeItem[]; kuota: KuotaPerubahan }>("/api/students/changes"),

  saveProfile: (profile: StudentProfile) =>
    request<{ student: StudentProfile }>("/api/students", {
      method: "POST",
      body: JSON.stringify(profile),
    }),

  analyzeProfile: () =>
    request<ProfileAnalysis>("/api/students/analyze", { method: "POST" }),

  analyses: () => request<Record<string, unknown>[]>("/api/students/analyses"),

  resources: (limit = 12, jurusan?: string | null, minat?: string | null) => {
    const bagian = [`limit=${limit}`];
    if (jurusan && jurusan.trim()) {
      bagian.push(`jurusan=${encodeURIComponent(jurusan.trim())}`);
    }
    if (minat && minat.trim()) {
      bagian.push(`minat=${encodeURIComponent(minat.trim())}`);
    }
    return request<ResourceResponse>(`/api/students/resources?${bagian.join("&")}`);
  },

  searchResources: (limit = 8) =>
    request<ResourceResponse>(`/api/students/resources/search?limit=${limit}`, {
      method: "POST",
    }),

  scholarships: (degree?: string) =>
    request<Scholarship[]>(
      `/api/scholarships${degree ? `?degree=${encodeURIComponent(degree)}` : ""}`,
    ),

  recommend: (limit: number | null = null, degree?: string) =>
    request<RecommendationResponse>("/api/scholarships/recommend", {
      method: "POST",
      body: JSON.stringify({ limit, degree }),
    }),

  syncStatus: () => request<SyncStatus>("/api/scholarships/sync-status"),

  syncNow: () =>
    request<{
      ok: boolean;
      pages_fetched?: number;
      candidates_new?: number;
      pending_total?: number;
      error?: string;
      errors?: string[];
    }>("/api/scholarships/sync", { method: "POST" }),

  candidates: () => request<ScholarshipCandidate[]>("/api/scholarships/candidates"),

  approveCandidate: (id: string) =>
    request<{ approved: boolean; scholarship: Scholarship }>(
      `/api/scholarships/candidates/${id}/approve`,
      { method: "POST" },
    ),

  rejectCandidate: (id: string) =>
    request<{ rejected: boolean }>(`/api/scholarships/candidates/${id}/reject`, {
      method: "POST",
    }),

  programsForProfile: (limit = 10) =>
    request<{
      action: string;
      jurusan?: string;
      count?: number;
      total_cocok?: number;
      items?: ProgramMatch[];
      error?: string;
      tersedia?: string[];
    }>(`/api/programs/rekomendasi?limit=${limit}`),

  deadlines: (limit = 5) =>
    request<{ count: number; items: { name: string; deadline: string; sisa_hari: number }[] }>(
      `/api/scholarships/deadlines?limit=${limit}`,
    ),

  notificationStatus: () => request<NotificationStatus>("/api/notifications/status"),

  sendScholarshipNotif: () =>
    request<NotificationResult>("/api/notifications/scholarship", { method: "POST" }),

  sendActivityNotif: () =>
    request<NotificationResult>("/api/notifications/activities", { method: "POST" }),

  activities: (limit = 30, hanyaBelum = true) =>
    request<ActivityResponse>(`/api/activities?limit=${limit}&hanya_belum=${hanyaBelum}`),

  createActivity: (payload: {
    nama: string;
    jenis: string;
    mulai?: string | null;
    selesai?: string | null;
    tenggat?: string | null;
    kepentingan?: number;
    catatan?: string | null;
  }) =>
    request<ActivityResponse>("/api/activities", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  activityPriority: (limit = 8) =>
    request<ActivityResponse>(`/api/activities/priority?limit=${limit}`),

  activityConflicts: () => request<ConflictResponse>("/api/activities/conflicts"),

  activitySchedule: (hari = 7) =>
    request<ScheduleResponse>(`/api/activities/schedule?hari=${hari}`),

  activityReminders: (hari = 7) =>
    request<ReminderResponse>(`/api/activities/reminders?hari=${hari}`),

  financeSummary: () =>
    request<{
      mata_uang: string;
      anggaran_bulanan: number;
      total_terpakai: number;
      sisa_anggaran: number;
      rasio_terpakai_persen: number;
      status: string;
    }>("/api/finance/summary"),

  financeCountryCost: (negara: string) =>
    request<Record<string, unknown>>(`/api/finance/country-cost?negara=${encodeURIComponent(negara)}`),

  saveFinanceBudget: (payload: { anggaran_bulanan: number; mata_uang: string }) =>
    request<Record<string, unknown>>("/api/finance/budget", { method: "POST", body: JSON.stringify(payload) }),

  addFinanceExpense: (payload: { deskripsi: string; kategori: string; jumlah: number }) =>
    request<Record<string, unknown>>("/api/finance/expenses", { method: "POST", body: JSON.stringify(payload) }),

  deleteFinanceExpense: (id: string) =>
    request<Record<string, unknown>>(`/api/finance/expenses/${encodeURIComponent(id)}`, { method: "DELETE" }),

  simulateFinanceTarget: (payload: { nama_target: string; target_biaya: number; dana_terkumpul: number; deadline_bulan: number }) =>
    request<{ catatan: string }>("/api/finance/simulate", { method: "POST", body: JSON.stringify(payload) }),

  finishActivity: (id: string) =>
    request<ActivityResponse>(`/api/activities/${id}/done`, { method: "POST" }),

  deleteActivity: (id: string) =>
    request<ActivityResponse>(`/api/activities/${id}`, { method: "DELETE" }),

  examStart: (payload: { kategori: string; tingkat: string; jumlah: number }) =>
    request<ExamMulai>(
      `/api/exam/start?kategori=${encodeURIComponent(payload.kategori)}` +
        `&tingkat=${encodeURIComponent(payload.tingkat)}&jumlah=${payload.jumlah}`,
      { method: "POST" },
    ),

  examSubmit: (sessionId: string, jawaban: ExamJawaban) =>
    request<ExamHasil>(`/api/exam/${sessionId}/submit`, {
      method: "POST",
      body: JSON.stringify({ jawaban }),
    }),

  examReplace: (sessionId: string, permintaan: string) =>
    request<ExamGantiResponse>(`/api/exam/${sessionId}/replace`, {
      method: "POST",
      body: JSON.stringify({ permintaan }),
    }),

  examHistory: (limit = 5) => request<ExamHasil>(`/api/exam/history?limit=${limit}`),

  examDeleteHistory: (sessionId: string) =>
    request<{ action: string; session_id: string }>(
      `/api/exam/history/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" },
    ),

  examResetHistory: () =>
    request<{ action: string; deleted: number }>("/api/exam/history", {
      method: "DELETE",
    }),

  universities: () => request<University[]>("/api/universities"),

  campusSearch: (nama: string, limit = 2) => {
    const bagian = [`limit=${limit}`];
    if (nama.trim()) bagian.push(`nama_kampus=${encodeURIComponent(nama.trim())}`);
    return request<CampusSearchResult>(`/api/campus/search?${bagian.join("&")}`, {
      method: "POST",
    });
  },

  campusCandidates: (status = "pending") =>
    request<CampusCandidate[]>(`/api/campus/candidates?status=${status}`),

  approveCampus: (id: string) =>
    request<{ ok: boolean; university: string; programs: number }>(
      `/api/campus/candidates/${id}/approve`,
      { method: "POST" },
    ),

  rejectCampus: (id: string) =>
    request<{ ok: boolean }>(`/api/campus/candidates/${id}/reject`, { method: "POST" }),

  university: (id: string) => request<University>(`/api/universities/${id}`),

  programs: (universityId?: string) =>
    request<ProgramSummary[]>(
      `/api/programs${universityId ? `?university_id=${encodeURIComponent(universityId)}` : ""}`,
    ),

  program: (id: string) => request<StudyProgram>(`/api/programs/${id}`),
};
