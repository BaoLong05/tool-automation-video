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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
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
  return res.json() as Promise<T>;
}

export type VideoStatus =
  | "suggested" | "scripting" | "script_ready" | "producing" | "rendering" | "review"
  | "approved" | "scheduled" | "publishing" | "published" | "failed" | "rejected";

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
  created_at: string;
  updated_at: string;
}

export const MOODS = ["happy", "relaxed", "shocked", "bored", "worried", "wired", "proud", "shrug"] as const;

export interface Scene {
  n: number;
  narration: string;
  visual_prompt: string;
  visual_kind: "image" | "video";
  on_screen_text: string | null;
  mood: string;
}

export interface Script {
  title: string;
  caption: string;
  hashtags: string[];
  hook: string;
  scenes: Scene[];
  cta: string;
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

export type Action = "make" | "rewrite" | "edit" | "build" | "rebuild" | "approve" | "reject" | "retry";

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
  newVideo: (body: { title: string; idea?: string; write_now?: boolean }) =>
    request<Video>("/api/videos", { method: "POST", body: JSON.stringify(body) }),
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
  saveMeta: (id: number, body: { title?: string; caption?: string; hashtags?: string[] }) =>
    request<Video>(`/api/videos/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  notifications: () => request<{ items: Notification[]; unread: number }>("/api/notifications?limit=30"),
  markRead: (ids?: number[]) =>
    request<{ ok: boolean }>("/api/notifications/read", { method: "POST", body: JSON.stringify({ ids }) }),

  settings: () => request<SettingsView>("/api/settings"),
  saveSettings: (values: Record<string, unknown>) =>
    request<SettingsView & { changed: string[] }>("/api/settings", { method: "PUT", body: JSON.stringify(values) }),
  testSettings: (group: string) =>
    request<{ ok: boolean; message: string }>(`/api/settings/test/${group}`, { method: "POST" }),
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

export const STATUS_STYLE: Record<VideoStatus, string> = {
  suggested: "bg-zinc-100 text-zinc-700 ring-zinc-300",
  scripting: "bg-blue-50 text-blue-700 ring-blue-200",
  script_ready: "bg-amber-50 text-amber-800 ring-amber-200",
  producing: "bg-blue-50 text-blue-700 ring-blue-200",
  rendering: "bg-blue-50 text-blue-700 ring-blue-200",
  review: "bg-violet-50 text-violet-700 ring-violet-200",
  approved: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  scheduled: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  publishing: "bg-blue-50 text-blue-700 ring-blue-200",
  published: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  failed: "bg-red-50 text-red-700 ring-red-200",
  rejected: "bg-zinc-100 text-zinc-500 ring-zinc-200",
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

const nf = new Intl.NumberFormat("vi-VN", { notation: "compact", maximumFractionDigits: 1 });
export const fmtNum = (n: number | null | undefined) => (n == null ? "—" : nf.format(n));

export const fmtTime = (iso: string | null | undefined) =>
  iso ? new Date(iso.endsWith("Z") || /[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`).toLocaleString("vi-VN") : "—";
