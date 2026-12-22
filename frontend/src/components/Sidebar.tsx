"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import Icon, { type IconName } from "./Icon";
import Mascot from "./Mascot";
import NotificationBell from "./NotificationBell";
import ThemePicker from "./ThemePicker";

const NAV: { href: string; label: string; icon: IconName; soon?: boolean }[] = [
  { href: "/board", label: "Bảng sản xuất", icon: "board" },
  { href: "/", label: "Xu hướng", icon: "trend" },
  { href: "/topics", label: "Chủ đề & kịch bản", icon: "script" },
  { href: "/videos", label: "Video", icon: "film" },
  { href: "/approval", label: "Hàng chờ duyệt", icon: "check" },
  { href: "/jobs", label: "Việc đang chạy", icon: "jobs" },
  { href: "/settings", label: "Cài đặt AI & key", icon: "gear" },
  { href: "/accounts", label: "Kênh kết nối", icon: "plug", soon: true },
];

export default function Sidebar() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  return (
    <aside className="z-40 bg-surface lg:sticky lg:top-0 lg:flex lg:h-dvh lg:w-60 lg:shrink-0 lg:flex-col lg:overflow-visible">
      <div className="flex items-center gap-2.5 px-4 py-3 lg:pb-2 lg:pt-6">
        <Mascot size={46} />
        <p className="text-lg font-black leading-none">Auto Video</p>
        <button
          className="ml-auto rounded-lg p-2 hover:bg-sunken lg:hidden"
          aria-expanded={open}
          aria-controls="side-menu"
          aria-label={open ? "Đóng menu" : "Mở menu"}
          onClick={() => setOpen(!open)}
        >
          <Icon name={open ? "x" : "menu"} size={22} />
        </button>
      </div>
      <div id="side-menu" className={`${open ? "flex" : "hidden"} min-h-0 flex-1 flex-col gap-4 px-3 pb-4 lg:flex`}>
        <nav aria-label="Trang" className="mt-2 flex flex-col gap-0.5">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                onClick={() => setOpen(false)}
                className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-[15px] ${
                  active ? "bg-accent font-bold text-onaccent" : "text-ink hover:bg-sunken"
                }`}
              >
                <Icon name={n.icon} />
                {n.label}
                {n.soon && <span className={`ml-auto text-xs ${active ? "" : "text-muted"}`}>sắp có</span>}
              </Link>
            );
          })}
        </nav>
        <div className="mt-auto space-y-3">
          <NotificationBell />
          <ThemePicker />
        </div>
      </div>
    </aside>
  );
}
