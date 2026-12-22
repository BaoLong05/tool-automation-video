"use client";

import { useQuery } from "@tanstack/react-query";
import { api, fmtTime, type Job } from "@/lib/api";
import { Card, OfflineBox, PageHeader, Tag } from "@/components/ui";

const STATUS: Record<Job["status"], { label: string; stage: string }> = {
  queued: { label: "Đang chờ", stage: "--s-idea" },
  running: { label: "Đang chạy", stage: "--s-build" },
  done: { label: "Xong", stage: "--s-done" },
  failed: { label: "Lỗi", stage: "--s-fail" },
};
const TYPE: Record<string, string> = {
  crawl: "Thu thập xu hướng", suggest_topics: "Chọn chủ đề", script: "Viết kịch bản", produce: "Dựng video", publish: "Đăng lên kênh",
};

/** One readable line per job; crawl results are per source, the other jobs return plain numbers. */
function summary(j: Job): string {
  const r = (j.result ?? {}) as Record<string, unknown>;
  if (typeof r.skipped === "string") return `Bỏ qua: ${r.skipped}`;
  if (j.type === "suggest_topics" && j.result) return `Xem ${r.candidates} xu hướng, gợi ý ${r.suggested} chủ đề`;
  if (j.type === "script" && j.result) return `Video ${r.video_id}, bản ${r.revision}, ${r.scenes} cảnh`;
  if (j.type === "publish" && j.result) return `Đã đăng video ${r.video_id}`;
  if (j.type === "produce" && j.result) return `Video ${r.video_id}, dài ${r.duration} giây`;
  return "";
}

export default function JobsPage() {
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: api.jobs, refetchInterval: 3_000 });

  return (
    <div className="space-y-6">
      <PageHeader title="Việc đang chạy" desc="Các việc chạy nền. Nếu một việc cứ đứng ở “Đang chờ”, hãy mở cửa sổ chạy worker." />
      {jobs.isError && <OfflineBox />}

      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-[13px] text-muted">
            <tr>
              <th className="px-4 py-3 font-medium">ID</th>
              <th className="px-4 py-3 font-medium">Loại</th>
              <th className="px-4 py-3 font-medium">Trạng thái</th>
              <th className="px-4 py-3 font-medium">Kết quả</th>
              <th className="px-4 py-3 font-medium">Tạo lúc</th>
              <th className="px-4 py-3 font-medium">Xong lúc</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {(jobs.data ?? []).map((j) => (
              <tr key={j.id} className="align-top">
                <td className="px-4 py-2.5 tabular-nums text-muted">#{j.id}</td>
                <td className="px-4 py-2.5">
                  {TYPE[j.type] ?? j.type}
                  {j.payload?.scheduled ? <span className="text-muted"> (định kỳ)</span> : null}
                </td>
                <td className="px-4 py-2.5">
                  <Tag stage={STATUS[j.status].stage}>{STATUS[j.status].label}</Tag>
                </td>
                <td className="px-4 py-2.5">
                  {summary(j)}
                  {j.type === "crawl" && j.result &&
                    Object.entries(j.result).map(([src, r]) => (
                      <p key={src} className={r.ok ? "" : "font-medium"}>
                        {src}: {r.ok ? `${r.count} mục` : r.error}
                      </p>
                    ))}
                  {!j.result && j.error && <p className="max-w-md break-words font-medium">{j.error}</p>}
                </td>
                <td className="px-4 py-2.5 text-muted">{fmtTime(j.created_at)}</td>
                <td className="px-4 py-2.5 text-muted">{fmtTime(j.finished_at)}</td>
              </tr>
            ))}
            {jobs.data?.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-muted">
                  Chưa có job nào.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
