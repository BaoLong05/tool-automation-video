"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import NotificationBell from "./NotificationBell";

const NAV = [
  { href: "/", label: "Xu hướng", ready: true },
  { href: "/jobs", label: "Jobs", ready: true },
  { href: "/topics", label: "Topic & kịch bản", ready: true },
  { href: "/videos", label: "Video", ready: true },
  { href: "/approval", label: "Hàng chờ duyệt", ready: true },
  { href: "/settings", label: "Cài đặt AI & key", ready: true },
  { href: "/accounts", label: "Kênh kết nối", ready: false },
];

export default function Sidebar() {
  const path = usePathname();
  return (
    <aside className="w-56 shrink-0 border-r border-zinc-200 bg-white px-3 py-5">
      <div className="mb-6 px-2">
        <p className="text-sm font-semibold text-zinc-900">Auto Video</p>
        <p className="text-xs text-zinc-500">Trend → Kịch bản → Video → Đăng</p>
      </div>
      <nav className="flex flex-col gap-0.5">
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link
              key={n.href}
              href={n.href}
              className={`flex items-center justify-between rounded-md px-2 py-1.5 text-sm ${
                active ? "bg-zinc-900 text-white" : "text-zinc-700 hover:bg-zinc-100"
              }`}
            >
              {n.label}
              {!n.ready && (
                <span className={`text-[10px] ${active ? "text-zinc-300" : "text-zinc-400"}`}>sắp có</span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="mt-6 border-t border-zinc-200 pt-3">
        <NotificationBell />
      </div>
    </aside>
  );
}
