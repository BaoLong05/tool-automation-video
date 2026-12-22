"use client";

import { useQuery } from "@tanstack/react-query";
import { api, fmtLen, type Format, type Platform } from "@/lib/api";

export const useFormats = () =>
  useQuery({ queryKey: ["formats"], queryFn: api.formats, staleTime: Infinity }).data?.formats ?? [];

export const PLATFORM_LABEL: Record<Platform, string> = { youtube: "YouTube", tiktok: "TikTok", facebook: "Facebook" };
export const PLATFORMS = Object.keys(PLATFORM_LABEL) as Platform[];

/** Pick where the video goes: each option is drawn in its real frame shape. */
export function FormatPicker({ value, onChange }: { value: string; onChange: (f: Format) => void }) {
  const formats = useFormats();
  return (
    <div role="radiogroup" aria-label="Loại video" className="grid grid-cols-[repeat(auto-fit,minmax(104px,1fr))] gap-2">
      {formats.map((f) => (
        <button
          key={f.id}
          type="button"
          role="radio"
          aria-checked={f.id === value}
          onClick={() => onChange(f)}
          className={`flex flex-col items-center gap-1.5 rounded-xl p-2.5 text-center ${
            f.id === value ? "bg-accent text-onaccent" : "bg-sunken hover:brightness-95"
          }`}
        >
          <span className="flex h-9 items-center" aria-hidden="true">
            <span className={`block rounded border-[2.5px] border-current ${f.long ? "h-6 w-10" : "h-9 w-5"}`} />
          </span>
          <span className="text-[13px] font-bold leading-tight">{f.label}</span>
          <span className="text-xs">
            {fmtLen(f.min_sec)}–{fmtLen(f.max_sec)}
          </span>
        </button>
      ))}
    </div>
  );
}

export function LengthSlider({ format, value, onChange }: { format: Format; value: number | null; onChange: (s: number) => void }) {
  const sec = value ?? format.default_sec;
  return (
    <label className="block">
      <span className="flex justify-between text-[13px] font-medium text-muted">
        Độ dài mong muốn <b className="text-ink tabular-nums">khoảng {fmtLen(sec)}</b>
      </span>
      <input
        type="range"
        min={format.min_sec}
        max={format.max_sec}
        step={format.long ? 30 : 5}
        value={sec}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-1 w-full accent-[var(--accent-strong)]"
      />
    </label>
  );
}

/** Checkboxes for the channels to publish to, saying which ones are not connected yet. */
export function TargetPicker({ value, onChange }: { value: Platform[]; onChange: (v: Platform[]) => void }) {
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts }).data ?? [];
  return (
    <fieldset className="flex flex-wrap gap-2">
      <legend className="mb-1 text-[13px] font-medium text-muted">Đăng lên</legend>
      {PLATFORMS.map((p) => {
        const acc = accounts.find((a) => a.platform === p);
        const on = value.includes(p);
        return (
          <label key={p} className={`flex cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm ${on ? "bg-sunken ring-2 ring-accent-strong" : "bg-sunken"}`}>
            <input
              type="checkbox"
              checked={on}
              onChange={(e) => onChange(e.target.checked ? [...value, p] : value.filter((x) => x !== p))}
              className="size-4 accent-[var(--accent-strong)]"
            />
            <span className="font-bold">{PLATFORM_LABEL[p]}</span>
            <span className="text-xs text-muted">{acc?.connected ? acc.name : "chưa kết nối"}</span>
          </label>
        );
      })}
    </fieldset>
  );
}
