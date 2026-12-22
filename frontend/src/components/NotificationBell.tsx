"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtTime, type Notification } from "@/lib/api";

const ICON: Record<string, string> = {
  topic_suggested: "💡",
  script_ready: "📝",
  video_ready: "🎬",
  published: "🚀",
  job_failed: "⚠️",
  info: "ℹ️",
};

function linkFor(n: Notification): string {
  if (n.kind === "video_ready") return "/approval";
  if (n.kind === "job_failed" && n.video_id) return "/videos";
  if (n.video_id) return "/topics";
  return "/jobs";
}

export default function NotificationBell() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["notifications"], queryFn: api.notifications, refetchInterval: 10_000 });
  const read = useMutation({
    mutationFn: (ids?: number[]) => api.markRead(ids),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const unread = q.data?.unread ?? 0;

  return (
    <div className="relative">
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-sm text-zinc-700 hover:bg-zinc-100"
        aria-label="Thông báo"
      >
        <span>🔔 Thông báo</span>
        {unread > 0 && (
          <span className="rounded-full bg-red-600 px-1.5 text-[11px] font-semibold text-white tabular-nums">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute left-full top-0 z-50 ml-2 w-96 rounded-lg border border-zinc-200 bg-white shadow-lg">
          <div className="flex items-center justify-between border-b border-zinc-200 px-3 py-2">
            <p className="text-sm font-medium">Thông báo</p>
            <div className="flex gap-2">
              <button className="text-xs text-zinc-600 hover:underline" onClick={() => read.mutate(undefined)}>
                Đánh dấu đã đọc
              </button>
              <button className="text-xs text-zinc-500" onClick={() => setOpen(false)}>
                Đóng
              </button>
            </div>
          </div>
          <ul className="max-h-[70vh] divide-y divide-zinc-100 overflow-y-auto">
            {(q.data?.items ?? []).map((n) => (
              <li key={n.id} className={n.read_at ? "bg-white" : "bg-amber-50/50"}>
                <Link
                  href={linkFor(n)}
                  onClick={() => {
                    setOpen(false);
                    if (!n.read_at) read.mutate([n.id]);
                  }}
                  className="block px-3 py-2 hover:bg-zinc-50"
                >
                  <p className="line-clamp-3 whitespace-pre-line text-sm text-zinc-800">
                    {ICON[n.kind] ?? "•"} {n.text.split("\n").slice(0, 3).join("\n")}
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">{fmtTime(n.created_at)}</p>
                </Link>
              </li>
            ))}
            {q.data && q.data.items.length === 0 && (
              <li className="px-3 py-6 text-sm text-zinc-500">Chưa có thông báo.</li>
            )}
            {q.isError && <li className="px-3 py-6 text-sm text-red-700">Không tải được thông báo.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
