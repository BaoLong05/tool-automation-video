"use client";

import { useState } from "react";
import type { SettingField } from "@/lib/api";
import { inputCls } from "./ui";
import Mascot from "./Mascot";

/** One setting: text, number, list, colour, or a secret that is only ever shown masked. */
export default function FieldInput({
  field,
  value,
  edited,
  onChange,
  placeholder,
}: {
  field: SettingField;
  value: unknown;
  edited: boolean;
  onChange: (v: unknown) => void;
  placeholder?: string;
}) {
  const [show, setShow] = useState(false);
  const wide = field.type === "textarea" || field.key === "image.comfyui_workflow";
  const source =
    field.source === "env" ? "đang lấy từ .env" : field.source === "default" ? "mặc định" : null;

  let input: React.ReactNode;
  if (field.type === "select") {
    input = (
      <select value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} className={inputCls}>
        {(field.options ?? []).map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
    );
  } else if (field.type === "secret") {
    const current = edited ? String(value ?? "") : "";
    input = (
      <div className="flex gap-2">
        <input
          type={show ? "text" : "password"}
          value={current}
          onChange={(e) => onChange(e.target.value)}
          placeholder={field.is_set ? `đã lưu ${field.value}, nhập để thay` : "dán API key vào đây"}
          autoComplete="off"
          className={inputCls}
        />
        <button type="button" onClick={() => setShow(!show)} className="px-1 text-[13px] text-muted hover:text-ink" title="Hiện hoặc ẩn key">
          {show ? "Ẩn" : "Hiện"}
        </button>
        {field.is_set && field.source === "db" && (
          <button type="button" onClick={() => onChange(null)} className="px-1 text-[13px] text-accent-strong hover:underline" title="Xóa key đã lưu">
            Xóa
          </button>
        )}
      </div>
    );
  } else if (field.key === "render.mascot_color") {
    input = (
      <div className="flex items-center gap-3">
        <input type="color" value={String(value || "#ff9f45")} onChange={(e) => onChange(e.target.value)} className="h-11 w-16 cursor-pointer rounded-lg border border-line bg-surface p-1" />
        <Mascot size={62} mood="proud" color={String(value || "#ff9f45")} />
      </div>
    );
  } else if (field.type === "textarea") {
    input = (
      <textarea value={String(value ?? "")} rows={3} onChange={(e) => onChange(e.target.value)} className={inputCls} />
    );
  } else {
    input = (
      <input
        type={field.type === "number" ? "number" : "text"}
        min={field.type === "number" ? 0 : undefined}
        step={field.type === "number" ? "any" : undefined}
        spellCheck={false}
        value={value == null ? "" : String(value)}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={inputCls}
      />
    );
  }

  return (
    <label className={`block space-y-1 ${wide ? "md:col-span-2" : ""}`}>
      <span className="flex items-center gap-2 text-[13px] font-medium">
        {field.label}
        {edited && <span className="rounded bg-accent px-1.5 text-[11px] font-bold text-onaccent">chưa lưu</span>}
        {!edited && source && <span className="text-xs font-normal text-muted">({source})</span>}
      </span>
      {input}
      {field.help && <span className="block text-xs text-muted">{field.help}</span>}
    </label>
  );
}
