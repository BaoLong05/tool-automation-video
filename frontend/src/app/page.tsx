"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtNum, fmtTime, SOURCE_LABEL, UNIT_LABEL, type Source } from "@/lib/api";

const SOURCE_STYLE: Record<Source, string> = {
  youtube: "bg-red-50 text-red-700 ring-red-200",
  google_trends: "bg-blue-50 text-blue-700 ring-blue-200",
  tiktok: "bg-zinc-100 text-zinc-800 ring-zinc-300",
};

export default function TrendsPage() {
  const qc = useQueryClient();
  const [source, setSource] = useState<string>("");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<Source[] | null>(null);

  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources });
  const stats = useQuery({ queryKey: ["stats"], queryFn: api.stats, refetchInterval: 30_000 });
  const trends = useQuery({
    queryKey: ["trends", source],
    queryFn: () => api.trends({ source: source || undefined }),
    refetchInterval: 30_000,
  });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: api.jobs, refetchInterval: 5_000 });
  const activeJob = jobs.data?.find((j) => j.status === "queued" || j.status === "running");

  const chosen = picked ?? sources.data?.default ?? [];
  const crawl = useMutation({
    mutationFn: () => api.crawl({ sources: chosen }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = trends.data ?? [];
    if (!q) return list;
    return list.filter(
      (t) => t.title.toLowerCase().includes(q) || t.hashtags.some((h) => h.toLowerCase().includes(q)),
    );
  }, [trends.data, search]);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold">Xu hướng</h1>
          <p className="text-sm text-zinc-500">
            Topic đang lên, sắp theo tốc độ tăng giữa hai lần thu thập gần nhất.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-zinc-200 bg-white px-3 py-2">
          {(sources.data?.sources ?? []).map((s) => (
            <label key={s} className="flex items-center gap-1.5 text-sm">
              <input
                type="checkbox"
                checked={chosen.includes(s)}
                onChange={(e) =>
                  setPicked(e.target.checked ? [...chosen, s] : chosen.filter((x) => x !== s))
                }
              />
              {SOURCE_LABEL[s]}
            </label>
          ))}
          <button
            onClick={() => crawl.mutate()}
            disabled={!chosen.length || crawl.isPending || !!activeJob}
            className="rounded-md bg-zinc-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40"
          >
            {activeJob ? `Đang thu thập (job #${activeJob.id})…` : "Thu thập ngay"}
          </button>
        </div>
      </header>

      {crawl.isError && <ErrorBox msg={(crawl.error as Error).message} />}
      {sources.isError && (
        <ErrorBox msg="Không kết nối được backend. Kiểm tra uvicorn đang chạy ở cổng 8000." />
      )}

      <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {(["google_trends", "youtube", "tiktok"] as Source[]).map((s) => {
          const st = stats.data?.find((x) => x.source === s);
          return (
            <div key={s} className="rounded-lg border border-zinc-200 bg-white p-4">
              <p className="text-sm text-zinc-500">{SOURCE_LABEL[s]}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">{fmtNum(st?.snapshots ?? 0)}</p>
              <p className="text-xs text-zinc-500">
                bản ghi · lần cuối {st?.last_scraped_at ? fmtTime(st.last_scraped_at) : "chưa có"}
              </p>
            </div>
          );
        })}
      </section>

      <section className="rounded-lg border border-zinc-200 bg-white">
        <div className="flex flex-wrap items-center gap-3 border-b border-zinc-200 px-4 py-3">
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            className="rounded-md border border-zinc-300 px-2 py-1 text-sm"
          >
            <option value="">Tất cả nguồn</option>
            {(sources.data?.sources ?? []).map((s) => (
              <option key={s} value={s}>
                {SOURCE_LABEL[s]}
              </option>
            ))}
          </select>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm theo tiêu đề hoặc hashtag…"
            className="w-72 rounded-md border border-zinc-300 px-2 py-1 text-sm"
          />
          <span className="ml-auto text-xs text-zinc-500">{rows.length} mục · 48 giờ gần nhất</span>
        </div>

        {trends.isLoading ? (
          <p className="p-6 text-sm text-zinc-500">Đang tải…</p>
        ) : rows.length === 0 ? (
          <p className="p-6 text-sm text-zinc-500">
            Chưa có dữ liệu. Bấm <b>Thu thập ngay</b> (cần worker đang chạy).
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-zinc-50 text-left text-xs uppercase text-zinc-500">
                <tr>
                  <th className="px-4 py-2">#</th>
                  <th className="px-4 py-2">Topic</th>
                  <th className="px-4 py-2">Nguồn</th>
                  <th className="px-4 py-2 text-right">Hiện tại</th>
                  <th className="px-4 py-2 text-right">Tăng / giờ</th>
                  <th className="px-4 py-2 text-right">% tăng</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {rows.map((t) => (
                  <tr key={`${t.source}:${t.item_id}`} className="align-top hover:bg-zinc-50">
                    <td className="px-4 py-2.5 tabular-nums text-zinc-500">{t.rank ?? "—"}</td>
                    <td className="max-w-xl px-4 py-2.5">
                      <a href={t.url} target="_blank" rel="noreferrer" className="font-medium hover:underline">
                        {t.title}
                      </a>
                      {t.description && (
                        <p className="mt-0.5 line-clamp-1 text-xs text-zinc-500">{t.description}</p>
                      )}
                      {t.hashtags.length > 0 && (
                        <p className="mt-1 line-clamp-1 text-xs text-zinc-400">
                          {t.hashtags.slice(0, 6).join(" ")}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={`rounded px-1.5 py-0.5 text-xs ring-1 ${SOURCE_STYLE[t.source]}`}>
                        {SOURCE_LABEL[t.source]}
                      </span>
                      {t.category && <p className="mt-1 text-xs text-zinc-500">{t.category}</p>}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {fmtNum(t.views)}
                      <p className="text-xs text-zinc-400">{UNIT_LABEL[t.metric_unit]}</p>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {t.velocity_per_hour == null ? (
                        <span className="text-xs text-zinc-400">cần 2 lần thu thập</span>
                      ) : (
                        <span className={t.velocity_per_hour > 0 ? "text-emerald-700" : "text-zinc-500"}>
                          {t.velocity_per_hour > 0 ? "+" : ""}
                          {fmtNum(t.velocity_per_hour)}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {t.growth_pct == null ? "—" : `${t.growth_pct > 0 ? "+" : ""}${t.growth_pct}%`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function ErrorBox({ msg }: { msg: string }) {
  return <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{msg}</p>;
}
