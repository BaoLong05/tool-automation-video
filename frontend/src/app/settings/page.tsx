"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type SettingsView } from "@/lib/api";
import SettingInput from "@/components/SettingInput";
import { Button, Card, Notice, OfflineBox, PageHeader } from "@/components/ui";

type Values = Record<string, unknown>;

/** Show a field only when it applies to the provider chosen in its group. */
function visible(key: string, v: (k: string) => unknown): boolean {
  const content = v("content.provider");
  const tts = v("tts.provider");
  const image = v("image.provider");
  const clip = v("clip.provider");
  if (key === "content.api_key") return content !== "ollama" && content !== "claude_code";
  if (key === "content.base_url") return content === "ollama";
  if (key.startsWith("tts.") && key !== "tts.provider" && key !== "tts.speed" && key !== "tts.character") return key.startsWith(`tts.${tts}_`);
  if (key.startsWith("image.comfyui_")) return image === "comfyui";
  if (key.startsWith("image.openai_")) return image === "openai";
  if (key.startsWith("image.replicate_")) return image === "replicate";
  if (key === "image.style" || key === "image.max_per_video") return image !== "builtin" && image !== "cartoon";
  if (key.startsWith("clip.") && key !== "clip.provider") return clip !== "none";
  return true;
}

const FREE_HINT: Record<string, string> = {
  content:
    "Có gói Claude Pro/Max: chọn “gói Pro/Max của bạn”, không cần API key (cài Claude Code và đăng nhập một lần). Claude API cần key trả phí (platform.claude.com). Miễn phí: Gemini hoặc Groq (gói free), hoặc Ollama chạy trên máy.",
  voice: "Chọn giọng, rồi chọn Chất giọng để biến tấu. Miễn phí: Supertonic (chạy trên máy nào cũng được), Gemini (gói free, diễn cảm nhất), VieNeu (nên có GPU). Bấm Nghe thử để so sánh.",
  image: "Miễn phí: phim hoạt hình kịch tính vẽ ngay trên máy, hoặc ComfyUI nếu bạn đã cài.",
  clip: "Tùy chọn trả phí. Để tắt nếu dùng bản miễn phí.",
};

export default function SettingsPage() {
  const q = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  if (q.isError) return <OfflineBox />;
  if (!q.data) return <p className="text-sm text-muted">Đang tải…</p>;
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
    <div className="max-w-5xl space-y-5">
      <PageHeader
        title="Cài đặt AI & API key"
        desc="Chọn bản miễn phí hoặc nhập API key để dùng AI trả phí. Lưu xong là dùng ngay, không cần sửa code."
      />
      {msg && <Notice msg={msg.text} tone={msg.tone} />}

      {data.groups.filter((g) => !["youtube", "facebook", "tiktok"].includes(g.id)).map((g) => {
        const fields = data.fields.filter((f) => f.group === g.id && visible(f.key, value));
        const t = tests[g.id];
        return (
          <Card key={g.id} className="p-5">
            <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-xl font-black">{g.label}</h2>
                <p className="text-sm text-muted">{g.desc}</p>
                {FREE_HINT[g.id] && <p className="mt-1 text-[13px] font-medium text-accent-strong">{FREE_HINT[g.id]}</p>}
              </div>
              {g.id === "voice" && <VoicePreview edits={edits} />}
              {g.id !== "render" && g.id !== "voice" && (
                <Button variant="secondary" onClick={() => test(g.id)} disabled={dirty || t === "pending"}>
                  {t === "pending" ? "Đang kiểm tra…" : "Kiểm tra"}
                </Button>
              )}
            </div>
            {dirty && t === undefined && g.id !== "render" && g.id !== "voice" && (
              <p className="mb-3 text-[13px] text-muted">Lưu thay đổi trước khi kiểm tra.</p>
            )}
            {t && t !== "pending" && <div className="mb-3"><Notice msg={t.message} tone={t.ok ? "ok" : "error"} /></div>}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {fields.map((f) => (
                <SettingInput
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

      <div className="sticky bottom-3 z-20 rounded-2xl border border-line bg-surface px-4 py-3 shadow-xl">
        <div className="flex flex-wrap items-center gap-3">
          <Button icon="save" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
            {save.isPending ? "Đang lưu…" : "Lưu cài đặt"}
          </Button>
          <Button variant="ghost" onClick={() => setEdits({})} disabled={!dirty}>
            Hủy thay đổi
          </Button>
          <span className="text-[13px] text-muted">
            {dirty ? `${Object.keys(edits).length} mục chưa lưu` : "Key được lưu trong database trên máy bạn và luôn hiển thị ẩn."}
          </span>
        </div>
      </div>
    </div>
  );
}

/** Reads a sample with the voice on screen, even before it is saved. */
function VoicePreview({ edits }: { edits: Values }) {
  const [url, setUrl] = useState<string | null>(null);
  const play = useMutation({
    mutationFn: () => api.previewVoice(edits),
    onSuccess: (blob) => setUrl(URL.createObjectURL(blob)),
    onError: () => setUrl(null),
  });
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  return (
    <div className="flex max-w-full flex-col items-start gap-2 sm:items-end">
      <Button variant="secondary" icon="play" onClick={() => play.mutate()} disabled={play.isPending}>
        {play.isPending ? "Đang tạo giọng…" : "Nghe thử"}
      </Button>
      {url && <audio src={url} controls autoPlay className="h-10 w-72 max-w-full" />}
      {play.isError && <p role="alert" className="max-w-sm text-[13px] text-accent-strong">{(play.error as Error).message}</p>}
    </div>
  );
}
