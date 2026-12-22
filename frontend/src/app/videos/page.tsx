"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtLen, fmtTime, mediaUrl, type Action, type Video, type VideoStatus } from "@/lib/api";
import { btnCls, Button, Card, Empty, ErrorBox, Notice, OfflineBox, PageHeader, StatusBadge } from "@/components/ui";
import Icon from "@/components/Icon";
import Mascot from "@/components/Mascot";
import { PLATFORM_LABEL, PLATFORMS, useFormats } from "@/components/FormatPicker";

const FILTERS: { label: string; statuses: VideoStatus[] }[] = [
  { label: "Đang dựng", statuses: ["producing", "rendering"] },
  { label: "Chờ duyệt", statuses: ["review"] },
  { label: "Đã duyệt", statuses: ["approved", "scheduled", "publishing", "published"] },
  { label: "Lỗi", statuses: ["failed"] },
  { label: "Tất cả", statuses: [] },
];

export default function VideosPage() {
  const [filter, setFilter] = useState(4);
  const st = FILTERS[filter].statuses.join(",");
  const videos = useQuery({ queryKey: ["videos", st || "all"], queryFn: () => api.videos(st || undefined), refetchInterval: 4_000 });
  return (
    <div className="space-y-6">
      <PageHeader title="Video" desc="Tất cả video, kể cả đã duyệt và đã bỏ.">
        <div className="flex flex-wrap gap-1 rounded-xl bg-surface p-1">
          {FILTERS.map((f, i) => (
            <button
              key={f.label}
              aria-pressed={i === filter}
              onClick={() => setFilter(i)}
              className={`rounded-lg px-3 py-1.5 text-sm ${i === filter ? "bg-accent font-bold text-onaccent" : "text-muted hover:bg-sunken"}`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </PageHeader>
      {videos.isError && <OfflineBox />}
      <div className="space-y-3">
        {(videos.data ?? []).map((v) => (
          <VideoRow key={v.id} video={v} />
        ))}
        {videos.data?.length === 0 && <Card>
            <Empty title="Không có video nào ở mục này" />
          </Card>}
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
  const format = useFormats().find((f) => f.id === (video.format ?? "tiktok"));
  const working = video.status === "producing" || video.status === "rendering";

  return (
    <Card className="flex flex-col gap-4 p-4 md:flex-row md:items-center">
      <div className="w-24 shrink-0">
        {src && !working ? (
          <video src={src} muted playsInline preload="metadata" className="aspect-[9/16] w-full rounded-lg bg-black" controls />
        ) : (
          <div className="flex aspect-[9/16] items-center justify-center rounded-lg bg-sunken">
            <Mascot size={62} mood={working ? "wired" : video.status === "failed" ? "worried" : "happy"} className={working ? "wobble" : ""} />
          </div>
        )}
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <p className="min-w-0 break-words text-lg font-bold">
            {video.title || video.trend_title}
          </p>
          <StatusBadge status={video.status} />
        </div>
        <p className="text-[13px] text-muted">
          Video {video.id}, bản {video.current_revision}
          {video.duration_sec ? `, ${fmtLen(video.duration_sec)}` : ""}
          {format ? `, ${format.label}` : ""}, cập nhật {fmtTime(video.updated_at)}
        </p>
        {video.status === "scheduled" && video.scheduled_at && <p className="text-sm font-medium">Sẽ đăng lúc {fmtTime(video.scheduled_at)}</p>}
        <ul className="space-y-0.5 text-sm">
          {PLATFORMS.filter((p) => video.published?.[p]).map((p) => (
            <li key={p}>
              Đã lên {PLATFORM_LABEL[p]}
              {video.published[p]?.url && (
                <>: <a href={video.published[p]?.url ?? ""} target="_blank" rel="noreferrer" className="font-bold text-accent-strong underline">xem video</a></>
              )}
              {video.published[p]?.note && <span className="text-muted"> ({video.published[p]?.note})</span>}
            </li>
          ))}
        </ul>
        {video.status === "failed" && video.error && <ErrorBox msg={video.error} />}
        {msg && <Notice msg={msg.text} tone={msg.tone} />}
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {video.status === "script_ready" && (
          <Button icon="film" onClick={() => act.mutate("build")} disabled={act.isPending}>
            Dựng video
          </Button>
        )}
        {(video.status === "review" || video.status === "approved") && (
          <Button variant="secondary" icon="retry" onClick={() => act.mutate("rebuild")} disabled={act.isPending}>
            Dựng lại
          </Button>
        )}
        {video.status === "failed" && (
          <Button icon="retry" onClick={() => act.mutate("retry")} disabled={act.isPending}>
            Thử lại
          </Button>
        )}
        {video.status === "approved" && (
          <Button onClick={() => act.mutate("publish")} disabled={act.isPending}>
            Đăng ngay
          </Button>
        )}
        {video.status === "scheduled" && (
          <Button variant="secondary" onClick={() => act.mutate("unschedule")} disabled={act.isPending}>
            Hủy lịch đăng
          </Button>
        )}
        {video.status === "rejected" && (
          <Button variant="secondary" onClick={() => act.mutate("restore")} disabled={act.isPending}>
            Lấy lại
          </Button>
        )}
        {src && (
          <a href={src} download className={btnCls("secondary")}>
            <Icon name="download" size={17} />
            Tải về
          </a>
        )}
      </div>
    </Card>
  );
}
