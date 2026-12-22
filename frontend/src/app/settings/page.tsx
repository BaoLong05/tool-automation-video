"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type SettingField, type SettingsView } from "@/lib/api";
import { Button, Card, ErrorBox, inputCls, Notice, PageHeader } from "@/components/ui";

type Values = Record<string, unknown>;

/** Show a field only when it applies to the provider chosen in its group. */
function visible(key: string, v: (k: string) => unknown): boolean {
  const content = v("content.provider");
  const tts = v("tts.provider");
  const image = v("image.provider");
  const clip = v("clip.provider");
  if (key === "content.api_key") return content !== "ollama";
  if (key === "content.base_url") return content === "ollama";
  if (key === "tts.piper_voice") return tts === "piper";
  if (key.startsWith("tts.openai_")) return tts === "openai";
  if (key.startsWith("image.comfyui_")) return image === "comfyui";
  if (key.startsWith("image.openai_")) return image === "openai";
  if (key.startsWith("image.replicate_")) return image === "replicate";
  if (key === "image.style") return image !== "builtin";
  if (key.startsWith("clip.") && key !== "clip.provider") return clip !== "none";
  return true;
}

const FREE_HINT: Record<string, string> = {
  content:
    "Claude cần API key trả phí (platform.claude.com). Miễn phí: Gemini hoặc Groq (gói free), hoặc Ollama chạy trên máy.",
  voice: "Miễn phí: Piper (tự tải giọng ~60 MB lần đầu).",
  image: "Miễn phí: linh vật vẽ sẵn, hoặc ComfyUI nếu bạn đã cài.",
  clip: "Tùy chọn trả phí. Để tắt nếu dùng bản miễn phí.",
};

export default function SettingsPage() {
  const q = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  if (q.isError) return <ErrorBox msg="Không kết nối được backend (uvicorn cổng 8000)." />;
  if (!q.data) return <p className="text-sm text-zinc-500">Đang tải…</p>;
  return <SettingsForm key={JSON.stringify(q.data.fields.map((f) => [f.key, f.value]))} data={q.data} />;
}

function SettingsForm({ data }: { data: SettingsView }) {
  const qc = useQueryClient();
  const [edits, setEdits] = useState<Values>({});
  const [msg, setMsg] = useState<{ text: string; tone: "ok" | "error" } | null>(null);
  const [tests, setTests] = useState<Record<string, { ok: boolean; message: string } | "pending">>({});
  const byKey = Object.fromEntries(data.fields.map((f) => [f.key, f]));
  const value = (k: string) => (k in edits ? edits[k] : byKey[k]?.value);
  const set = (k: string, v: unknown) => setEdits((e) => ({ ...e, [k]: v }));

  const save = useMutation({
    mutationFn: () => api.saveSettings(edits),
    onSuccess: (r) => {
      setMsg({ text: r.changed.length ? `Đã lưu ${r.changed.length} mục.` : "Không có gì thay đổi.", tone: "ok" });
      qc.setQueryData(["settings"], r);
      setEdits({});
    },
    onError: (e) => setMsg({ text: (e as Error).message, tone: "error" }),
  });
  const test = async (group: string) => {
    setTests((t) => ({ ...t, [group]: "pending" }));
    try {
      const r = await api.testSettings(group);
      setTests((t) => ({ ...t, [group]: r }));
    } catch (e) {
      setTests((t) => ({ ...t, [group]: { ok: false, message: (e as Error).message } }));
    }
  };
  const dirty = Object.keys(edits).length > 0;

  return (
    <div className="space-y-6 pb-24">
      <PageHeader
        title="Cài đặt AI & API key"
        desc="Chọn bản miễn phí hoặc nhập API key để dùng AI trả phí. Lưu xong là dùng ngay, không cần sửa code."
      />
      {msg && <Notice msg={msg.text} tone={msg.tone} />}

      {data.groups.map((g) => {
        const fields = data.fields.filter((f) => f.group === g.id && visible(f.key, value));
        const t = tests[g.id];
        return (
          <Card key={g.id} className="p-5">
            <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-semibold">{g.label}</h2>
                <p className="text-sm text-zinc-500">{g.desc}</p>
                {FREE_HINT[g.id] && <p className="mt-1 text-xs text-emerald-700">{FREE_HINT[g.id]}</p>}
              </div>
              {g.id !== "render" && (
                <Button variant="secondary" onClick={() => test(g.id)} disabled={dirty || t === "pending"}>
                  {t === "pending" ? "Đang kiểm tra…" : "Kiểm tra"}
                </Button>
              )}
            </div>
            {dirty && t === undefined && g.id !== "render" && (
              <p className="mb-3 text-xs text-zinc-400">Lưu thay đổi trước khi kiểm tra.</p>
            )}
            {t && t !== "pending" && <div className="mb-3"><Notice msg={t.message} tone={t.ok ? "ok" : "error"} /></div>}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {fields.map((f) => (
                <FieldInput
                  key={f.key}
                  field={f}
                  value={value(f.key)}
                  edited={f.key in edits}
                  onChange={(v) => set(f.key, v)}
                  placeholder={
                    f.key === "content.model"
                      ? `mặc định: ${data.default_models[String(value("content.provider"))] ?? ""}`
                      : undefined
                  }
                />
              ))}
            </div>
          </Card>
        );
      })}

      <div className="fixed bottom-0 left-56 right-0 border-t border-zinc-200 bg-white/95 px-8 py-3 backdrop-blur">
        <div className="flex items-center gap-3">
          <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
            {save.isPending ? "Đang lưu…" : "💾 Lưu cài đặt"}
          </Button>
          <Button variant="ghost" onClick={() => setEdits({})} disabled={!dirty}>
            Hủy thay đổi
          </Button>
          <span className="text-xs text-zinc-500">
            {dirty ? `${Object.keys(edits).length} mục chưa lưu` : "Key được lưu trong database trên máy bạn và luôn hiển thị ẩn."}
          </span>
        </div>
      </div>
    </div>
  );
}

function FieldInput({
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
          placeholder={field.is_set ? `đã lưu ${field.value} · nhập để thay` : "dán API key vào đây"}
          autoComplete="off"
          className={inputCls}
        />
        <button type="button" onClick={() => setShow(!show)} className="text-xs text-zinc-500" title="Hiện/ẩn">
          {show ? "Ẩn" : "Hiện"}
        </button>
        {field.is_set && field.source === "db" && (
          <button type="button" onClick={() => onChange(null)} className="text-xs text-red-600" title="Xóa key đã lưu">
            Xóa
          </button>
        )}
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
        step={field.type === "number" ? "0.05" : undefined}
        value={value == null ? "" : String(value)}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={inputCls}
      />
    );
  }

  return (
    <label className={`block space-y-1 ${wide ? "md:col-span-2" : ""}`}>
      <span className="flex items-center gap-2 text-xs font-medium text-zinc-600">
        {field.label}
        {edited && <span className="rounded bg-amber-100 px-1 text-[10px] text-amber-800">chưa lưu</span>}
        {!edited && source && <span className="text-[10px] font-normal text-zinc-400">({source})</span>}
      </span>
      {input}
      {field.help && <span className="block text-xs text-zinc-400">{field.help}</span>}
    </label>
  );
}
