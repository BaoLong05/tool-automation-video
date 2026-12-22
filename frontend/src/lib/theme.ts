"use client";

import { useSyncExternalStore } from "react";

export type Mode = "light" | "dark" | "system";
export const COLORS = [
  { id: "cam", label: "Cam", hex: "#ff9f45" },
  { id: "dau", label: "Dâu", hex: "#ff7d95" },
  { id: "nho", label: "Nho", hex: "#ae92ff" },
  { id: "vietquat", label: "Việt quất", hex: "#6fabff" },
  { id: "bacha", label: "Bạc hà", hex: "#4fd1b0" },
  { id: "chanh", label: "Chanh", hex: "#ffd34f" },
] as const;
export type ColorId = (typeof COLORS)[number]["id"];

const listeners = new Set<() => void>();
let memory: Record<string, string> = {};

function read(key: string): string | null {
  try {
    return localStorage.getItem(key) ?? memory[key] ?? null;
  } catch {
    return memory[key] ?? null;
  }
}

function write(key: string, value: string) {
  memory = { ...memory, [key]: value };
  try {
    localStorage.setItem(key, value);
  } catch {}
  apply();
  listeners.forEach((l) => l());
}

function apply() {
  const mode = read("tav-mode") ?? "system";
  const dark = mode === "dark" || (mode === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  const el = document.documentElement;
  el.dataset.theme = dark ? "dark" : "light";
  el.dataset.color = read("tav-color") ?? "cam";
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  const mq = matchMedia("(prefers-color-scheme: dark)");
  const sync = () => {
    apply();
    cb();
  };
  mq.addEventListener("change", sync);
  addEventListener("storage", sync);
  return () => {
    listeners.delete(cb);
    mq.removeEventListener("change", sync);
    removeEventListener("storage", sync);
  };
}

export function useTheme() {
  const mode = useSyncExternalStore(subscribe, () => (read("tav-mode") ?? "system") as Mode, () => "system" as Mode);
  const color = useSyncExternalStore(subscribe, () => (read("tav-color") ?? "cam") as ColorId, () => "cam" as ColorId);
  return {
    mode,
    color,
    setMode: (m: Mode) => write("tav-mode", m),
    setColor: (c: ColorId) => write("tav-color", c),
  };
}
