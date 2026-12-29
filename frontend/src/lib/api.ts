export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Source = "youtube" | "google_trends" | "tiktok";

export interface Trend {
  source: Source;
  item_id: string;
  title: string;
  url: string;
  region: string | null;
  category: string | null;
  rank: number | null;
  views: number | null;
  metric_unit: "views" | "searches" | "hashtag_views";
  hashtags: string[];
  published_at: string | null;
  scraped_at: string;
  velocity_per_hour: number | null;
  growth_pct: number | null;
  snapshots: number;
  description: string | null;
}

export interface SourceStat {
  source: Source;
  snapshots: number;
  last_scraped_at: string | null;
}

export interface Job {
  id: number;
  type: string;
  status: "queued" | "running" | "done" | "failed";
  payload: Record<string, unknown>;
  result: Record<string, { ok: boolean; count?: number; error?: string }> | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {}
    throw new Error(`${res.status}: ${detail}`);
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await send(path, init)).json() as Promise<T>;
}

export type VideoStatus =
  | "suggested" | "scripting" | "script_ready" | "producing" | "rendering" | "review"
  | "approved" | "scheduled" | "publishing" | "published" | "failed" | "rejected";

export type Platform = "youtube" | "tiktok" | "facebook";

export interface Format {
  id: string;
  label: string;
  platform: Platform;
  min_sec: number;
  max_sec: number;
  default_sec: number;
  long: boolean;
  aspect: string;
}

export interface Account {
  platform: Platform;
  label: string;
  connected: boolean;
  name: string | null;
  connected_at: string | null;
}

export interface PlanInput {
  name: string;
  enabled: boolean;
  format: string;
  target_sec: number | null;
  mode: "trend" | "theme" | "series";
  theme: string;
  per_day: number;
  start_time: string;
  end_time: string;
  targets: Platform[];
  auto_publish: boolean;
}

export interface Plan extends PlanInput {
  id: number;
  note: string | null;
  counts: Partial<Record<VideoStatus, number>>;
  next_slots: string[];
}

export interface Video {
  id: number;
  channel_id: number | null;
  trend_source: string;
  trend_item_id: string;
  trend_title: string;
  idea: string | null;
  score: number | null;
  status: VideoStatus;
  current_revision: number;
  title: string | null;
  caption: string | null;
  hashtags: string[];
  output_path: string | null;
  duration_sec: number | null;
  error: string | null;
  failed_step?: string | null;
  format: string | null;
  target_sec: number | null;
  targets: Platform[] | null;
  auto_publish: boolean | null;
  autopilot_id: number | null;
  episode: number | null;
  scheduled_at: string | null;
  published: Partial<Record<Platform, { id: string; url: string | null; note: string | null }>>;
  created_at: string;
  updated_at: string;
}

export const MOODS = ["happy", "relaxed", "shocked", "bored", "worried", "wired", "proud", "shrug", "angry", "sad", "cry", "love", "evil", "laugh"] as const;

/** Directions for the drama cartoon. The word lists live in backend/app/media/direction.py. */
export interface Stage {
  location: string;
  light: string;
  camera: string;
  actors: { id: string; mood: string; [key: string]: unknown }[];
  speaker: string | null;
  effects: string[];
}

export interface Scene {
  n: number;
  narration: string;
  visual_prompt: string;
  visual_kind: "image" | "video";
  on_screen_text: string | null;
  mood: string;
  stage?: Stage | null;
}

export interface Script {
  title: string;
  caption: string;
  hashtags: string[];
  hook: string;
  scenes: Scene[];
  cta: string;
  cast?: { id: string; [key: string]: unknown }[];
  music?: string;
}

/** What the app understood from a pasted script. */
export interface ScriptPreview {
  title: string;
  words: number;
  seconds: number;
  scenes: { n: number; narration: string; has_visual: boolean }[];
}

export interface Revision {
  id: number;
  video_id: number;
  revision: number;
  script: Script;
  instruction: string | null;
  source: string;
  created_at: string;
}

export interface Notification {
  id: number;
  kind: string;
  video_id: number | null;
  revision: number | null;
  text: string;
  read_at: string | null;
  created_at: string;
}

export interface SettingField {
  key: string;
  group: string;
  label: string;
  type: "text" | "secret" | "select" | "number" | "bool" | "textarea";
  help: string | null;
  options: [string, string][] | null;
  value: string | number | boolean | null;
  is_set?: boolean;
  source: "db" | "env" | "default";
}

export interface SettingsView {
  groups: { id: string; label: string; desc: string }[];
  fields: SettingField[];
  default_models: Record<string, string>;
}

export type Action = "make" | "rewrite" | "edit" | "build" | "rebuild" | "approve" | "reject" | "restore" | "retry" | "publish" | "unschedule";

export const api = {
  trends: (params: { source?: string; hours?: number; limit?: number }) => {
    const q = new URLSearchParams();
    if (params.source) q.set("source", params.source);
    q.set("hours", String(params.hours ?? 48));
    q.set("limit", String(params.limit ?? 200));
    return request<Trend[]>(`/api/trends?${q}`);
  },
  stats: () => request<SourceStat[]>("/api/trends/stats"),
  sources: () => request<{ sources: Source[]; default: Source[]; region: string }>("/api/sources"),
  jobs: () => request<Job[]>("/api/jobs"),
  crawl: (body: { sources: string[]; region?: string; limit?: number }) =>
    request<Job>("/api/jobs/crawl", { method: "POST", body: JSON.stringify(body) }),
  suggest: (n?: number) =>
    request<Job>("/api/jobs/suggest", { method: "POST", body: JSON.stringify(n ? { n } : {}) }),

  videos: (status?: string) => request<Video[]>(`/api/videos${status ? `?status=${status}` : ""}`),
  video: (id: number) => request<{ video: Video; revisions: Revision[] }>(`/api/videos/${id}`),
  newVideo: (body: { title: string; idea?: string; write_now?: boolean; format?: string; target_sec?: number | null }) =>
    request<Video>("/api/videos", { method: "POST", body: JSON.stringify(body) }),
  previewScript: (body: { text: string; title?: string }) =>
    request<ScriptPreview>("/api/scripts/preview", { method: "POST", body: JSON.stringify(body) }),
  importScript: (body: { text: string; title?: string; format: string }) =>
    request<Video>("/api/videos/import", { method: "POST", body: JSON.stringify(body) }),
  action: (id: number, body: { action: Action; revision?: number; instruction?: string }) =>
    request<{ ok: boolean; message: string }>(`/api/videos/${id}/actions`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  saveScript: (id: number, script: Script) =>
    request<{ ok: boolean; revision: number }>(`/api/videos/${id}/script`, {
      method: "PATCH",
      body: JSON.stringify(script),
    }),
  saveMeta: (
    id: number,
    body: {
      title?: string;
      caption?: string;
      hashtags?: string[];
      format?: string;
      target_sec?: number | null;
      targets?: Platform[];
      scheduled_at?: string | null;
    },
  ) =>
    request<Video>(`/api/videos/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  formats: () => request<{ formats: Format[] }>("/api/formats"),
  accounts: () => request<Account[]>("/api/accounts"),
  disconnect: (p: Platform) => request<{ ok: boolean }>(`/api/accounts/${p}`, { method: "DELETE" }),
  connectFacebook: (token: string, page_id?: string) =>
    request<{ connected?: string; pages?: { id: string; name: string }[] }>("/api/accounts/facebook", {
      method: "POST",
      body: JSON.stringify({ token, page_id }),
    }),
  plans: () => request<Plan[]>("/api/autopilots"),
  savePlan: (id: number | null, body: PlanInput) =>
    request<Plan>(id ? `/api/autopilots/${id}` : "/api/autopilots", { method: id ? "PUT" : "POST", body: JSON.stringify(body) }),
  deletePlan: (id: number) => request<{ ok: boolean }>(`/api/autopilots/${id}`, { method: "DELETE" }),
  runPlan: (id: number) => request<Video>(`/api/autopilots/${id}/run`, { method: "POST" }),

  notifications: () => request<{ items: Notification[]; unread: number }>("/api/notifications?limit=30"),
  markRead: (ids?: number[]) =>
    request<{ ok: boolean }>("/api/notifications/read", { method: "POST", body: JSON.stringify({ ids }) }),

  settings: () => request<SettingsView>("/api/settings"),
  saveSettings: (values: Record<string, unknown>) =>
    request<SettingsView & { changed: string[] }>("/api/settings", { method: "PUT", body: JSON.stringify(values) }),
  testSettings: (group: string) =>
    request<{ ok: boolean; message: string }>(`/api/settings/test/${group}`, { method: "POST" }),
  previewVoice: async (values: Record<string, unknown>) =>
    (await send("/api/settings/voice/preview", { method: "POST", body: JSON.stringify({ values }) })).blob(),
};

/** URL of a rendered video ("data/videos/1/r1/final.mp4" is served at /media/1/r1/final.mp4). */
export const mediaUrl = (path: string | null | undefined) =>
  path ? `${API_URL}/media/${path.replace(/^data\/videos\//, "")}` : null;

export const STATUS_LABEL: Record<VideoStatus, string> = {
  suggested: "Chờ chọn",
  scripting: "Đang viết kịch bản",
  script_ready: "Kịch bản chờ duyệt",
  producing: "Đang tạo giọng & hình",
  rendering: "Đang dựng",
  review: "Video chờ duyệt",
  approved: "Đã duyệt",
  scheduled: "Đã hẹn giờ",
  publishing: "Đang đăng",
  published: "Đã đăng",
  failed: "Lỗi",
  rejected: "Đã bỏ",
};


export const SOURCE_LABEL: Record<Source, string> = {
  youtube: "YouTube",
  google_trends: "Google Trends",
  tiktok: "TikTok",
};

export const UNIT_LABEL: Record<Trend["metric_unit"], string> = {
  views: "lượt xem",
  searches: "lượt tìm",
  hashtag_views: "lượt xem hashtag",
};

/** 45 -> "45 giây", 480 -> "8 phút" */
export const fmtLen = (sec: number) => {
  const s = Math.round(sec);
  if (s <= 60) return s === 60 ? "1 phút" : `${s} giây`;
  return s % 60 ? `${Math.floor(s / 60)} phút ${s % 60}` : `${s / 60} phút`;
};

const nf = new Intl.NumberFormat("vi-VN", { notation: "compact", maximumFractionDigits: 1 });
export const fmtNum = (n: number | null | undefined) => (n == null ? "—" : nf.format(n));

export const fmtTime = (iso: string | null | undefined) =>
  iso ? new Date(iso.endsWith("Z") || /[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`).toLocaleString("vi-VN") : "—";
