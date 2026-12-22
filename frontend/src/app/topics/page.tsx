"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtTime, MOODS, type Action, type Script, type Video } from "@/lib/api";
import { Button, Card, ErrorBox, inputCls, Notice, PageHeader, StatusBadge } from "@/components/ui";

const ACTIVE = "suggested,scripting,script_ready,failed";

export default function TopicsPage() {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<number | null>(null);
  const [msg, setMsg] = useState<{ text: string; tone: "ok" | "error" } | null>(null);
  const videos = useQuery({ queryKey: ["videos", ACTIVE], queryFn: () => api.videos(ACTIVE), refetchInterval: 4_000 });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["videos"] });
    qc.invalidateQueries({ queryKey: ["video"] });
    qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const suggest = useMutation({
    mutationFn: () => api.suggest(),
    onSuccess: () => setMsg({ text: "Đang chọn chủ đề từ xu hướng… (cần worker đang chạy)", tone: "ok" }),
    onError: (e) => setMsg({ text: (e as Error).message, tone: "error" }),
  });

  const list = videos.data ?? [];
  const current = list.find((v) => v.id === selected) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader title="Topic & kịch bản" desc="Chọn chủ đề, cho AI viết kịch bản, sửa rồi bấm Dựng video.">
        <Button variant="secondary" onClick={() => suggest.mutate()} disabled={suggest.isPending}>
          💡 Gợi ý chủ đề từ xu hướng
        </Button>
      </PageHeader>
      {msg && <Notice msg={msg.text} tone={msg.tone} />}
      {videos.isError && <ErrorBox msg="Không kết nối được backend (uvicorn cổng 8000)." />}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[380px_1fr]">
        <div className="space-y-4">
          <NewIdea
            onCreated={(v) => {
              setSelected(v.id);
              refresh();
            }}
          />
          <Card>
            <p className="border-b border-zinc-200 px-4 py-2 text-xs font-medium uppercase text-zinc-500">
              Đang làm ({list.length})
            </p>
            <ul className="max-h-[65vh] divide-y divide-zinc-100 overflow-y-auto">
              {list.map((v) => (
                <li key={v.id}>
                  <button
                    onClick={() => setSelected(v.id)}
                    className={`w-full px-4 py-2.5 text-left hover:bg-zinc-50 ${selected === v.id ? "bg-zinc-100" : ""}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="line-clamp-2 text-sm font-medium">
                        #{v.id} {v.title || v.trend_title}
                      </p>
                      <StatusBadge status={v.status} />
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-xs text-zinc-500">
                      {v.trend_source === "manual" ? "Ý tưởng của bạn" : v.trend_source}
                      {v.score != null && ` · điểm ${Math.round(v.score)}`} · {fmtTime(v.updated_at)}
                    </p>
                  </button>
                </li>
              ))}
              {videos.data && list.length === 0 && (
                <li className="px-4 py-6 text-sm text-zinc-500">
                  Chưa có chủ đề. Nhập ý tưởng của bạn ở trên, hoặc bấm “Gợi ý chủ đề từ xu hướng”.
                </li>
              )}
            </ul>
          </Card>
        </div>

        {current ? (
          <VideoDetail key={current.id} video={current} onChanged={refresh} />
        ) : (
          <Card className="p-8 text-sm text-zinc-500">Chọn một chủ đề bên trái để xem và sửa kịch bản.</Card>
        )}
      </div>
    </div>
  );
}

function NewIdea({ onCreated }: { onCreated: (v: Video) => void }) {
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
  const create = useMutation({
    mutationFn: () => api.newVideo({ title, idea: idea || undefined, write_now: true }),
    onSuccess: (v) => {
      setTitle("");
      setIdea("");
      onCreated(v);
    },
  });
  return (
    <Card className="space-y-2 p-4">
      <p className="text-sm font-medium">✍️ Làm video từ ý tưởng của bạn</p>
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="Chủ đề, ví dụ: Tóm lại là… deadline"
        className={inputCls}
      />
      <textarea
        value={idea}
        onChange={(e) => setIdea(e.target.value)}
        placeholder="Góc hài / dặn thêm (không bắt buộc)"
        rows={2}
        className={inputCls}
      />
      <Button onClick={() => create.mutate()} disabled={title.trim().length < 2 || create.isPending}>
        {create.isPending ? "Đang tạo…" : "AI viết kịch bản"}
      </Button>
      {create.isError && <ErrorBox msg={(create.error as Error).message} />}
    </Card>
  );
}

function VideoDetail({ video, onChanged }: { video: Video; onChanged: () => void }) {
  const detail = useQuery({
    queryKey: ["video", video.id, video.current_revision, video.status],
    queryFn: () => api.video(video.id),
  });
  const latest = detail.data?.revisions[0];
  const [draft, setDraft] = useState<Script | null>(null);
  const [instruction, setInstruction] = useState("");
  const [msg, setMsg] = useState<{ text: string; tone: "ok" | "error" } | null>(null);

  // Reset the editor when a new revision arrives (adjusting state while rendering, not in an effect).
  const [draftFor, setDraftFor] = useState<number | null>(null);
  if (latest && draftFor !== latest.id) {
    setDraftFor(latest.id);
    setDraft(structuredClone(latest.script));
  }

  const act = useMutation({
    mutationFn: (body: { action: Action; instruction?: string }) =>
      api.action(video.id, { ...body, revision: video.current_revision || undefined }),
    onSuccess: (r) => {
      setMsg({ text: r.message, tone: "ok" });
      setInstruction("");
      onChanged();
    },
    onError: (e) => setMsg({ text: (e as Error).message, tone: "error" }),
  });
  const save = useMutation({
    mutationFn: () => api.saveScript(video.id, draft as Script),
    onSuccess: (r) => {
      setMsg({ text: `Đã lưu thành bản ${r.revision}.`, tone: "ok" });
      onChanged();
    },
    onError: (e) => setMsg({ text: (e as Error).message, tone: "error" }),
  });

  const dirty = !!latest && !!draft && JSON.stringify(draft) !== JSON.stringify(latest.script);
  const busy = video.status === "scripting";
  const setScene = (i: number, patch: Partial<Script["scenes"][number]>) =>
    draft && setDraft({ ...draft, scenes: draft.scenes.map((s, k) => (k === i ? { ...s, ...patch } : s)) });

  return (
    <Card className="space-y-5 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs text-zinc-500">
            Video #{video.id} · {video.trend_source === "manual" ? "ý tưởng của bạn" : `trend ${video.trend_source}`}
            {video.current_revision > 0 && ` · bản ${video.current_revision}`}
          </p>
          <h2 className="text-lg font-semibold">{video.trend_title}</h2>
          {video.idea && <p className="mt-1 text-sm text-zinc-600">Góc hài: {video.idea}</p>}
        </div>
        <StatusBadge status={video.status} />
      </div>

      {msg && <Notice msg={msg.text} tone={msg.tone} />}
      {video.status === "failed" && video.error && <ErrorBox msg={video.error} />}

      <div className="flex flex-wrap gap-2">
        {video.status === "suggested" && (
          <Button onClick={() => act.mutate({ action: "make" })} disabled={act.isPending}>
            ✅ AI viết kịch bản
          </Button>
        )}
        {video.status === "script_ready" && (
          <>
            <Button onClick={() => act.mutate({ action: "build" })} disabled={act.isPending || dirty}>
              🎬 Dựng video
            </Button>
            <Button variant="secondary" onClick={() => act.mutate({ action: "rewrite" })} disabled={act.isPending}>
              🔄 Viết lại khác hẳn
            </Button>
          </>
        )}
        {video.status === "failed" && (
          <Button onClick={() => act.mutate({ action: "retry" })} disabled={act.isPending}>
            🔁 Thử lại
          </Button>
        )}
        {video.status !== "rejected" && (
          <Button variant="danger" onClick={() => act.mutate({ action: "reject" })} disabled={act.isPending}>
            🗑 Bỏ
          </Button>
        )}
      </div>
      {dirty && <p className="text-xs text-amber-700">Bạn đã sửa kịch bản: bấm “Lưu bản sửa” trước khi dựng.</p>}

      {(video.status === "suggested" || video.status === "script_ready") && (
        <div className="space-y-2 rounded-md bg-zinc-50 p-3">
          <p className="text-sm font-medium">Nhờ AI sửa bằng lời</p>
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            rows={2}
            placeholder='Ví dụ: "hài hơn", "bỏ cảnh 3", "đổi tiêu đề ngắn hơn"'
            className={inputCls}
          />
          <Button
            variant="secondary"
            onClick={() => act.mutate({ action: "edit", instruction })}
            disabled={!instruction.trim() || act.isPending}
          >
            Gửi yêu cầu sửa
          </Button>
        </div>
      )}

      {busy && <p className="text-sm text-blue-700">AI đang viết… trang sẽ tự cập nhật.</p>}
      {detail.isLoading && <p className="text-sm text-zinc-500">Đang tải kịch bản…</p>}

      {draft && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Field label="Tiêu đề">
              <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} className={inputCls} />
            </Field>
            <Field label="Câu mở đầu (hook)">
              <input value={draft.hook} onChange={(e) => setDraft({ ...draft, hook: e.target.value })} className={inputCls} />
            </Field>
            <Field label="Caption">
              <textarea value={draft.caption} rows={2} onChange={(e) => setDraft({ ...draft, caption: e.target.value })} className={inputCls} />
            </Field>
            <Field label="Hashtag (cách nhau bởi dấu cách)">
              <input
                value={draft.hashtags.join(" ")}
                onChange={(e) => setDraft({ ...draft, hashtags: e.target.value.split(/\s+/).filter(Boolean) })}
                className={inputCls}
              />
            </Field>
          </div>

          <div className="space-y-3">
            {draft.scenes.map((s, i) => (
              <div key={i} className="rounded-md border border-zinc-200 p-3">
                <p className="mb-2 text-xs font-medium text-zinc-500">Cảnh {i + 1}</p>
                <div className="grid grid-cols-1 gap-2 md:grid-cols-[1fr_220px]">
                  <textarea
                    value={s.narration}
                    rows={2}
                    onChange={(e) => setScene(i, { narration: e.target.value })}
                    className={inputCls}
                    aria-label="Lời đọc"
                  />
                  <div className="space-y-2">
                    <input
                      value={s.on_screen_text ?? ""}
                      onChange={(e) => setScene(i, { on_screen_text: e.target.value })}
                      placeholder="Chữ trên màn hình"
                      className={inputCls}
                    />
                    <select value={s.mood} onChange={(e) => setScene(i, { mood: e.target.value })} className={inputCls}>
                      {MOODS.map((m) => (
                        <option key={m} value={m}>
                          linh vật: {m}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <input
                  value={s.visual_prompt}
                  onChange={(e) => setScene(i, { visual_prompt: e.target.value })}
                  className={`${inputCls} mt-2 text-xs text-zinc-600`}
                  aria-label="Mô tả hình (tiếng Anh)"
                  title="Mô tả hình cho AI tạo ảnh (tiếng Anh)"
                />
              </div>
            ))}
          </div>
          <Field label="Câu kết (CTA)">
            <input value={draft.cta} onChange={(e) => setDraft({ ...draft, cta: e.target.value })} className={inputCls} />
          </Field>
          {video.status === "script_ready" && (
            <div className="flex gap-2">
              <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
                💾 Lưu bản sửa
              </Button>
              <Button variant="ghost" onClick={() => latest && setDraft(structuredClone(latest.script))} disabled={!dirty}>
                Hoàn tác
              </Button>
            </div>
          )}
          {detail.data && detail.data.revisions.length > 1 && (
            <details className="text-sm text-zinc-600">
              <summary className="cursor-pointer">Lịch sử {detail.data.revisions.length} bản</summary>
              <ul className="mt-2 space-y-1">
                {detail.data.revisions.map((r) => (
                  <li key={r.id}>
                    Bản {r.revision} · {r.source} · {fmtTime(r.created_at)}
                    {r.instruction && <span className="text-zinc-500"> · “{r.instruction}”</span>}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-zinc-500">{label}</span>
      {children}
    </label>
  );
}
