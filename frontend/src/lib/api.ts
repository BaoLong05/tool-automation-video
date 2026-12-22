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
