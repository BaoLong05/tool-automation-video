"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { STATUS_LABEL, type VideoStatus } from "@/lib/api";
import Icon, { type IconName } from "./Icon";
import Mascot from "./Mascot";

type Variant = "primary" | "secondary" | "danger" | "ghost";
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-onaccent hover:brightness-95",
  secondary: "btn-secondary bg-sunken text-ink hover:brightness-95",
  danger: "text-[color-mix(in_oklab,var(--s-fail)_75%,var(--mix-text))] hover:bg-sunken",
  ghost: "text-muted hover:bg-sunken hover:text-ink",
};
export const btnCls = (variant: Variant = "primary", small = false) =>
  `inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-[10px] font-bold disabled:cursor-not-allowed disabled:opacity-45 ${
    small ? "px-2.5 py-1 text-[13px]" : "px-3.5 py-2 text-sm"
  } ${VARIANT[variant]}`;

export function Button({
  variant = "primary",
  icon,
  small,
  className = "",
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; icon?: IconName; small?: boolean }) {
  return (
    <button type="button" {...props} className={`${btnCls(variant, small)} ${className}`}>
      {icon && <Icon name={icon} size={small ? 15 : 17} />}
      {children}
    </button>
  );
}

const STAGE: Record<VideoStatus, string> = {
  suggested: "--s-idea",
  scripting: "--s-script",
  script_ready: "--s-script",
  producing: "--s-build",
  rendering: "--s-build",
  review: "--s-review",
  approved: "--s-done",
  scheduled: "--s-done",
  publishing: "--s-done",
  published: "--s-done",
  failed: "--s-fail",
  rejected: "--s-off",
};
export const stageStyle = (name: string) => ({ "--stage": `var(${name})` }) as React.CSSProperties;

export function Tag({ stage, children }: { stage: string; children: ReactNode }) {
  return (
    <span style={stageStyle(stage)} className="stage-tint stage-text whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-bold">
      {children}
    </span>
  );
}
export const StatusBadge = ({ status }: { status: VideoStatus }) => <Tag stage={STAGE[status]}>{STATUS_LABEL[status]}</Tag>;

export function Notice({ msg, tone = "ok" }: { msg: string; tone?: "ok" | "error" }) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      style={stageStyle(tone === "error" ? "--s-fail" : "--s-done")}
      className="stage-tint stage-text break-words rounded-lg px-3 py-2 text-sm font-medium"
    >
      {msg}
    </p>
  );
}
export const ErrorBox = ({ msg }: { msg: string }) => <Notice msg={msg} tone="error" />;
export const OfflineBox = () => (
  <ErrorBox msg="Không kết nối được API. Mở cửa sổ chạy uvicorn (cổng 8000) rồi tải lại trang." />
);

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-2xl bg-surface ${className}`}>{children}</div>;
}

export function Empty({ mood = "shrug", title, children }: { mood?: string; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      <Mascot mood={mood} size={96} />
      <p className="mt-1 font-bold">{title}</p>
      {children && <div className="max-w-sm text-sm text-muted">{children}</div>}
    </div>
  );
}

export function PageHeader({ title, desc, children }: { title: string; desc?: string; children?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-black leading-tight">{title}</h1>
        {desc && <p className="mt-1 max-w-2xl text-[15px] text-muted">{desc}</p>}
      </div>
      {children}
    </header>
  );
}

export const inputCls =
  "w-full rounded-lg border border-line px-2.5 py-2 text-sm hover:border-muted focus:border-accent-strong focus:outline-2 focus:outline-offset-0 focus:outline-accent-strong";

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-[13px] font-medium text-muted">{label}</span>
      {children}
    </label>
  );
}
