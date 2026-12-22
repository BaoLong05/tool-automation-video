"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtNum, fmtTime, SOURCE_LABEL, UNIT_LABEL, type Source } from "@/lib/api";
import { Button, Card, Empty, ErrorBox, inputCls, OfflineBox, PageHeader, stageStyle, Tag } from "@/components/ui";

const SOURCE_STAGE: Record<Source, string> = {
  youtube: "--s-fail",
  google_trends: "--s-build",
  tiktok: "--s-review",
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
      <PageHeader title="Xu hướng" desc="Chủ đề đang lên, sắp theo tốc độ tăng giữa hai lần thu thập gần nhất. Thu thập không tốn tiền AI.">
        <Button icon="retry" onClick={() => crawl.mutate()} disabled={!chosen.length || crawl.isPending || !!activeJob}>
          {activeJob ? "Đang thu thập…" : "Thu thập ngay"}
        </Button>
      </PageHeader>

      {crawl.isError && <ErrorBox msg={(crawl.error as Error).message} />}
      {sources.isError && <OfflineBox />}

      <fieldset className="flex flex-wrap gap-3">
        <legend className="sr-only">Nguồn thu thập</legend>
        {(sources.data?.sources ?? []).map((s) => {
          const st = stats.data?.find((x) => x.source === s);
          const on = chosen.includes(s);
          return (
            <label
              key={s}
              style={stageStyle(SOURCE_STAGE[s])}
              className={`flex cursor-pointer items-center gap-3 rounded-2xl px-4 py-3 ${on ? "stage-tint" : "bg-surface"}`}
            >
              <input
                type="checkbox"
                className="size-5 accent-[var(--stage)]"
                checked={on}
                onChange={(e) => setPicked(e.target.checked ? [...chosen, s] : chosen.filter((x) => x !== s))}
              />
              <span>
                <span className="block font-bold">{SOURCE_LABEL[s]}</span>
                <span className="block text-[13px] text-muted">
                  {st?.last_scraped_at ? `Lần cuối ${fmtTime(st.last_scraped_at)}` : "Chưa thu thập lần nào"}
                </span>
              </span>
            </label>
          );
        })}
      </fieldset>

      <Card>
        <div className="flex flex-wrap items-center gap-3 px-4 py-4">
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            aria-label="Lọc theo nguồn"
            className={`${inputCls} !w-auto`}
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
            aria-label="Tìm xu hướng"
            className={`${inputCls} sm:!w-72`}
          />
          <span className="ml-auto text-[13px] text-muted">{rows.length} mục trong 48 giờ gần nhất</span>
        </div>

        {trends.isLoading ? (
          <p className="p-6 text-sm text-muted">Đang tải…</p>
        ) : rows.length === 0 ? (
          <Empty title="Chưa có xu hướng nào">Bấm Thu thập ngay để lấy dữ liệu mới.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-[13px] text-muted">
                <tr>
                  <th className="px-4 py-2">Hạng</th>
                  <th className="px-4 py-2">Chủ đề</th>
                  <th className="px-4 py-2">Nguồn</th>
                  <th className="px-4 py-2 text-right">Hiện tại</th>
                  <th className="px-4 py-2 text-right">Tăng / giờ</th>
                  <th className="px-4 py-2 text-right">% tăng</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((t) => (
                  <tr key={`${t.source}:${t.item_id}`} className="align-top hover:bg-sunken">
                    <td className="px-4 py-2.5 tabular-nums text-muted">{t.rank ?? "—"}</td>
                    <td className="max-w-xl px-4 py-2.5">
                      <a href={t.url} target="_blank" rel="noreferrer" className="break-words font-bold hover:underline">
                        {t.title}
                      </a>
                      {t.description && (
                        <p className="mt-0.5 line-clamp-1 text-xs text-muted">{t.description}</p>
                      )}
                      {t.hashtags.length > 0 && (
                        <p className="mt-1 line-clamp-1 text-xs text-muted">
                          {t.hashtags.slice(0, 6).join(" ")}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <Tag stage={SOURCE_STAGE[t.source]}>{SOURCE_LABEL[t.source]}</Tag>
                      {t.category && <p className="mt-1 text-xs text-muted">{t.category}</p>}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {fmtNum(t.views)}
                      <p className="text-xs text-muted">{UNIT_LABEL[t.metric_unit]}</p>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {t.velocity_per_hour == null ? (
                        <span className="text-xs text-muted">cần 2 lần thu thập</span>
                      ) : (
                        <span className={t.velocity_per_hour > 0 ? "font-bold" : "text-muted"}>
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
      </Card>
    </div>
  );
}
