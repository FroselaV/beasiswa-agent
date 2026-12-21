export type AgentName = "profile_agent" | "scholarship_agent" | "campus_agent";

export interface Experience {
  kind: "organisasi" | "prestasi" | "kegiatan" | "kerja" | "lainnya";
  title: string;
  role?: string | null;
  year?: number | null;
  level?: string | null;
  description?: string | null;
}

export interface Skill {
  name: string;
  level: number;
}

export interface CampusCandidate {
  id: string;
  name: string;
  country?: string | null;
  city?: string | null;
  website?: string | null;
  source_url?: string | null;
  admission_requirements: string[];
  programs: {
    name: string;
    degree: string;
    faculty?: string;
    accreditation?: string;
    courses: { semester: number; name: string; credits: number }[];
    careers: { position: string; industry?: string; salary_range?: string }[];
  }[];
  status: string;
  confidence: number;
  notes?: string | null;
  found_at: string;
}

export interface CampusSearchResult {
  action: string;
  count?: number;
  baru?: number;
  items?: CampusCandidate[];
  errors?: string[];
  error?: string;
}

/** Daftar bidang minat resmi (GET /api/students/minat-options). */
export interface MinatOptions {
  maks: number;
  kategori: { nama: string; minat: string[] }[];
}

export interface KeterampilanOptions {
  maks: number;
  boleh_tambah_sendiri: boolean;
  kategori: { nama: string; keterampilan: string[] }[];
}

export interface CekKeterampilan {
  ok: boolean;
  nama: string;
  resmi: boolean;
  alasan: string;
  saran?: string[];
}

export interface StudentProfile {
  id?: string | null;
  name: string;
  email?: string | null;
  university?: string | null;
  major: string;
  degree: string;
  student_status?: string;
  target_degree?: string;
  grade_average?: number | null;
  semester?: number | null;
  gpa: number;
  destination_country?: string | null;
  /** Boleh lebih dari satu negara tujuan. */
  destination_countries?: string[];
  field_interest: string[];
  english_score?: number | null;
  experiences: Experience[];
  skills: Skill[];
  /** Diisi server saat profil disimpan; terisi = profil terkunci (tidak bisa diubah). */
  locked_at?: string | null;
}

export interface DevelopmentItem {
  activity: string;
  kind: string;
  reason: string;
  priority: "tinggi" | "sedang" | "rendah";
  target?: string | null;
}

export interface ProfileAnalysis {
  action: string;
  analysis_id?: string;
  strengths: string[];
  weaknesses: string[];
  skill_gaps: string[];
  development: DevelopmentItem[];
  readiness_score: number;
  summary: string;
  komponen_skor?: Record<string, number>;
}

export interface Scholarship {
  id: string;
  name: string;
  provider: string;
  country: string;
  degree_levels: string[];
  fields: string[];
  min_gpa: number;
  funding: string;
  funding_amount?: number | null;
  deadline?: string | null;
  requirements: string[];
  benefits: string[];
  language_requirement?: string | null;
  source_url?: string | null;
  apply_url?: string | null;
  cari_pendaftaran_url?: string | null;
}

export interface MatchResult {
  id: string;
  apply_url?: string | null;
  cari_pendaftaran_url?: string | null;
  name: string;
  provider: string;
  country: string;
  degree_levels: string[];
  fields: string[];
  deadline?: string | null;
  sisa_hari?: number | null;
  funding: string;
  funding_amount?: number | null;
  language_requirement?: string | null;
  benefits: string[];
  requirements: string[];
  score: number;
  breakdown: Record<string, number>;
  reasons: string[];
  gaps: string[];
  source_url?: string | null;
}

export interface ScholarshipCandidate {
  id: string;
  name: string;
  provider: string;
  country?: string | null;
  deadline?: string | null;
  min_gpa?: number;
  funding?: string;
  source_url?: string | null;
  found_at?: string;
  status?: string;
  confidence?: number;
}

export interface SyncStatus {
  enabled: boolean;
  llm_ready: boolean;
  tavily_ready: boolean;
  ttl_hours: number;
  last_sync: string | null;
  hours_since: number | null;
  pending: number;
  sources: number;
}

export interface RecommendationResponse {
  action: string;
  run_id?: string | null;
  count: number;
  ditutup?: number;
  total_katalog?: number;
  matches: MatchResult[];
}

export interface Course {
  semester: number;
  name: string;
  credits: number;
  competencies: string[];
}

export interface CareerProspect {
  position: string;
  industry?: string | null;
  salary_range?: string | null;
}

export interface StudyProgram {
  id: string;
  university_id: string;
  name: string;
  degree: string;
  faculty?: string | null;
  accreditation?: string | null;
  description: string;
  competencies: string[];
  courses: Course[];
  careers: CareerProspect[];
}

export interface NotificationStatus {
  smtp_ready: boolean;
  aktif: boolean;
  host?: string | null;
  pengirim?: string | null;
  penerima?: string | null;
  ambang_hari: number[];
  beasiswa_menunggu: number;
  kegiatan_menunggu: number;
  riwayat: {
    jenis: string;
    ref_id: string;
    ambang_hari: number;
    status: string;
    dibuat_at: string;
  }[];
}

export interface NotificationResult {
  action: string;
  penerima?: string;
  jumlah?: number;
  terkirim?: number;
  gagal?: number;
  simulasi?: number;
  status_smtp?: string;
  pesan?: string;
  error?: string | null;
  items?: unknown[];
}

export interface ActivityItem {
  id: string;
  nama: string;
  jenis: string;
  mulai?: string | null;
  selesai?: string | null;
  tenggat?: string | null;
  sisa_hari?: number | null;
  terlambat?: boolean;
  kepentingan: number;
  label_kepentingan: string;
  urgensi: number;
  skor_prioritas: number;
  kuadran: string;
  selesai_dikerjakan?: boolean;
}

export interface ActivityResponse {
  action: string;
  count?: number;
  items?: ActivityItem[];
  activity?: ActivityItem | null;
  error?: string;
}

export interface ConflictItem {
  pertama: string;
  kedua: string;
  waktu: string;
  menit_tumpang_tindih: number;
}

export interface SaranItem {
  geser: string;
  tetap: string;
  waktu_baru: string;
  alasan: string;
}

export interface ConflictResponse {
  action: string;
  count?: number;
  conflicts?: ConflictItem[];
  saran?: SaranItem[];
}

export interface ScheduleDay {
  tanggal: string;
  kegiatan: { nama: string; jam: string; selesai: string; jenis: string; skor_prioritas: number }[];
}

export interface ScheduleResponse {
  action: string;
  count?: number;
  jadwal?: ScheduleDay[];
}

export interface ReminderItem {
  nama: string;
  tenggat: string;
  sisa_hari: number;
  pesan: string;
  skor_prioritas: number;
}

export interface ReminderResponse {
  action: string;
  count?: number;
  items?: ReminderItem[];
}

export interface ExamSoal {
  id: string;
  kategori: string;
  label_kategori: string;
  tingkat: string;
  pertanyaan: string;
  pilihan: Record<string, string>;
}

export type ExamJawaban = Record<string, string>;

export interface ExamMulai {
  action: string;
  session_id?: string;
  kategori?: string;
  tingkat?: string;
  jumlah?: number;
  batas_detik?: number;
  sumber_soal?: string;
  catatan_llm?: string | null;
  jumlah_diminta?: number;
  adaptif?: {
    aktif: boolean;
    alasan?: string | null;
    pembagian?: Record<string, number>;
  } | null;
  soal?: ExamSoal[];
  error?: string;
}

export interface ExamRincian {
  id: string;
  kategori: string;
  label_kategori: string;
  pertanyaan: string;
  pilihan: Record<string, string>;
  jawaban_user: string | null;
  jawaban_benar: string;
  benar: boolean;
  pembahasan: string;
}

export interface ExamHasil {
  action: string;
  session_id?: string;
  skor?: number;
  benar?: number;
  total?: number;
  rincian?: ExamRincian[];
  kategori_lemah?: {
    kategori: string;
    label: string;
    salah: number;
    total: number;
    akurasi: number;
  }[];
  rekomendasi?: { kategori: string; label: string; saran: string }[];
  items?: {
    id: string;
    kategori: string;
    tingkat: string;
    skor: number | null;
    mulai_at: string;
  }[];
  error?: string;
}

export interface DevelopmentResource {
  url: string;
  title: string;
  minat?: string | null;
  asal?: string | null;
  snippet?: string | null;
  kind?: string | null;
  jurusan?: string | null;
  found_at?: string | null;
}

export interface ResourceResponse {
  action: string;
  minat?: string | null;
  minat_items?: DevelopmentResource[];
  count_jurusan?: number;
  minat_count?: number;
  count?: number;
  items: DevelopmentResource[];
  errors?: string[];
  error?: string;
  tersimpan_total?: number;
}

export interface ProgramMatch {
  id: string;
  name: string;
  degree: string;
  university: string;
  faculty?: string | null;
  accreditation?: string | null;
  jumlah_mata_kuliah: number;
  kompetensi: string[];
  contoh_mata_kuliah: string[];
  careers: string[];
}

export interface ProgramSummary {
  id: string;
  name: string;
  degree: string;
}

export interface University {
  id: string;
  name: string;
  country: string;
  city?: string | null;
  ranking?: number | null;
  profile: string;
  admission_requirements: string[];
  website?: string | null;
  programs: ProgramSummary[];
}

export interface AgentResult {
  agent: AgentName;
  answer: string;
  confidence: number;
  data: Record<string, unknown>;
  error: string | null;
}

export interface ChatResponse {
  session_id: string;
  answer: string;
  agents_used: AgentName[];
  results: AgentResult[];
}

export interface Health {
  status: string;
  app: string;
  app_env: string;
  llm_provider: string;
  llm_model?: string | null;
  agents: string[];
  counts: { students: number; scholarships: number; universities: number; programs: number };
}

/** Jawaban chatbot per agent (POST /api/chat/agent/{agent}). */
export interface AgentChatResponse {
  agent: string;
  agent_label: string;
  status: "dijawab" | "dialihkan" | "sapaan" | "di_luar_topik";
  answer: string;
  redirect?: { agent: string; label: string; tab: string | null };
  /** Diisi bila chatbot ujian mengganti soal latihan yang sedang berjalan. */
  aksi?: SoalDigantiAksi;
}

export interface SoalDigantiAksi {
  tipe: "soal_diganti";
  session_id: string;
  soal: ExamSoal[];
  sisa_ganti: number;
  batas_ganti: number;
}

export interface ExamGantiResponse {
  action: "soal_diganti" | "ganti_ditolak" | "ganti_tanya_nomor";
  error?: string;
  session_id?: string;
  soal?: ExamSoal[];
  diganti?: { nomor: number; label_kategori: string; tingkat_lama: string; tingkat_baru: string }[];
  topik?: string | null;
  sisa_ganti?: number;
  batas_ganti?: number;
}

export interface KuotaPerubahan {
  batas: number;
  terpakai: number;
  sisa: number;
}

export interface PilihanPerubahan {
  bagian: "minat" | "keterampilan";
  aksi: "tambah" | "ganti";
  judul: string;
  opsi: string[];
  pakai_level: boolean;
}

export interface ProfileChangeResponse {
  status: "usulan" | "ditolak" | "info" | "diterapkan" | "dibatalkan";
  answer: string;
  usulan?: { id: string; bagian: string; label: string; ringkas: string };
  /** Dropdown saran dari daftar resmi (minat/keterampilan). */
  pilihan?: PilihanPerubahan | null;
  student?: StudentProfile | null;
  kuota?: KuotaPerubahan;
}

export interface ProfileChangeItem {
  id: string;
  bagian: string;
  ringkas: string;
  pesan: string;
  diterapkan_at: string | null;
}
