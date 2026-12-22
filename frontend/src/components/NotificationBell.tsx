"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtTime, type Notification } from "@/lib/api";
import Icon from "./Icon";

function linkFor(n: Notification): string {
  if (n.kind === "video_ready") return "/approval";
  if (n.kind === "job_failed" && n.video_id) return "/videos";
  if (n.video_id) return `/topics?video=${n.video_id}`;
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
        className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-[15px] hover:bg-sunken"
        aria-expanded={open}
      >
        <Icon name="bell" />
        <span>Thông báo</span>
        {unread > 0 && (
          <span className="ml-auto rounded-full bg-[#c4243a] px-2 text-xs font-bold text-white tabular-nums">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute bottom-full left-0 z-50 mb-2 w-full overflow-hidden rounded-2xl border border-line bg-surface shadow-2xl lg:bottom-0 lg:left-full lg:mb-0 lg:ml-3 lg:w-96">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <p className="font-bold">Thông báo</p>
            <div className="flex gap-2">
              <button className="text-[13px] text-accent-strong hover:underline" onClick={() => read.mutate(undefined)}>
                Đánh dấu đã đọc
              </button>
              <button className="text-[13px] text-muted hover:underline" onClick={() => setOpen(false)}>
                Đóng
              </button>
            </div>
          </div>
          <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto overscroll-contain">
            {(q.data?.items ?? []).map((n) => (
              <li key={n.id} className={n.read_at ? "" : "bg-sunken"}>
                <Link
                  href={linkFor(n)}
                  onClick={() => {
                    setOpen(false);
                    if (!n.read_at) read.mutate([n.id]);
                  }}
                  className="block px-4 py-2.5 hover:bg-sunken"
                >
                  <p className="line-clamp-3 whitespace-pre-line break-words text-sm">
                    {n.text.split("\n").slice(0, 3).join("\n")}
                  </p>
                  <p className="mt-0.5 text-xs text-muted">{fmtTime(n.created_at)}</p>
                </Link>
              </li>
            ))}
            {q.data && q.data.items.length === 0 && (
              <li className="px-4 py-6 text-sm text-muted">Chưa có thông báo.</li>
            )}
            {q.isError && <li className="px-4 py-6 text-sm">Không tải được thông báo.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
