"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtTime, mediaUrl, STATUS_LABEL, type Action, type Video, type VideoStatus } from "@/lib/api";
import { Button, Card, ErrorBox, Notice, PageHeader, StatusBadge } from "@/components/ui";

const FILTERS: { label: string; statuses: VideoStatus[] }[] = [
  { label: "Đang dựng", statuses: ["producing", "rendering"] },
  { label: "Chờ duyệt", statuses: ["review"] },
  { label: "Đã duyệt", statuses: ["approved", "scheduled", "publishing", "published"] },
  { label: "Lỗi", statuses: ["failed"] },
  { label: "Tất cả", statuses: [] },
];
const STEPS: VideoStatus[] = ["script_ready", "producing", "rendering", "review", "approved"];

export default function VideosPage() {
  const [filter, setFilter] = useState(4);
  const st = FILTERS[filter].statuses.join(",");
  const videos = useQuery({ queryKey: ["videos", st || "all"], queryFn: () => api.videos(st || undefined), refetchInterval: 4_000 });
  return (
    <div className="space-y-6">
      <PageHeader title="Video" desc="Tiến độ dựng từng video: giọng đọc → hình → dựng → chờ duyệt.">
        <div className="flex flex-wrap gap-1 rounded-lg border border-zinc-200 bg-white p-1">
          {FILTERS.map((f, i) => (
            <button
              key={f.label}
              onClick={() => setFilter(i)}
              className={`rounded-md px-2.5 py-1 text-sm ${i === filter ? "bg-zinc-900 text-white" : "text-zinc-600 hover:bg-zinc-100"}`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </PageHeader>
      {videos.isError && <ErrorBox msg="Không kết nối được backend (uvicorn cổng 8000)." />}
      <div className="space-y-3">
        {(videos.data ?? []).map((v) => (
          <VideoRow key={v.id} video={v} />
        ))}
        {videos.data?.length === 0 && <Card className="p-8 text-sm text-zinc-500">Không có video nào.</Card>}
      </div>
    </div>
  );
}

function VideoRow({ video }: { video: Video }) {
  const qc = useQueryClient();
  const [msg, setMsg] = useState<{ text: string; tone: "ok" | "error" } | null>(null);
  const act = useMutation({
    mutationFn: (action: Action) => api.action(video.id, { action, revision: video.current_revision || undefined }),
    onSuccess: (r) => {
      setMsg({ text: r.message, tone: "ok" });
      qc.invalidateQueries({ queryKey: ["videos"] });
    },
    onError: (e) => setMsg({ text: (e as Error).message, tone: "error" }),
  });
  const src = mediaUrl(video.output_path);
  const stepIdx = STEPS.indexOf(video.status);
  const working = video.status === "producing" || video.status === "rendering";

  return (
    <Card className="flex flex-col gap-4 p-4 md:flex-row md:items-center">
      <div className="w-24 shrink-0">
        {src && !working ? (
          <video src={src} muted playsInline preload="metadata" className="aspect-[9/16] w-full rounded bg-black" controls />
        ) : (
          <div className="flex aspect-[9/16] items-center justify-center rounded bg-zinc-100 text-2xl">
            {working ? "⏳" : "🎞"}
          </div>
        )}
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-medium">
            #{video.id} {video.title || video.trend_title}
          </p>
          <StatusBadge status={video.status} />
        </div>
        <p className="text-xs text-zinc-500">
          Bản {video.current_revision}
          {video.duration_sec ? ` · ${Math.round(video.duration_sec)} giây` : ""} · cập nhật {fmtTime(video.updated_at)}
        </p>
        {stepIdx >= 0 && (
          <ol className="flex flex-wrap gap-1 text-[11px]">
            {STEPS.map((s, i) => (
              <li
                key={s}
                className={`rounded px-1.5 py-0.5 ${i < stepIdx ? "bg-emerald-100 text-emerald-800" : i === stepIdx ? "bg-blue-100 text-blue-800" : "bg-zinc-100 text-zinc-400"}`}
              >
                {STATUS_LABEL[s]}
              </li>
            ))}
          </ol>
        )}
        {video.status === "failed" && video.error && <ErrorBox msg={video.error} />}
        {msg && <Notice msg={msg.text} tone={msg.tone} />}
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {video.status === "script_ready" && (
          <Button onClick={() => act.mutate("build")} disabled={act.isPending}>
            🎬 Dựng
          </Button>
        )}
        {(video.status === "review" || video.status === "approved") && (
          <Button variant="secondary" onClick={() => act.mutate("rebuild")} disabled={act.isPending}>
            🔁 Dựng lại
          </Button>
        )}
        {video.status === "failed" && (
          <Button onClick={() => act.mutate("retry")} disabled={act.isPending}>
            🔁 Thử lại
          </Button>
        )}
        {src && (
          <a href={src} download className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm hover:bg-zinc-50">
            ⬇️ Tải
          </a>
        )}
      </div>
    </Card>
  );
}
