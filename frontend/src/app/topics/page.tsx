"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtLen, fmtTime, type Action, type Script, type Video } from "@/lib/api";
import { Button, Card, Empty, ErrorBox, Field, inputCls, Notice, OfflineBox, PageHeader, StatusBadge } from "@/components/ui";
import { FormatPicker, LengthSlider, useFormats } from "@/components/FormatPicker";
import SceneList from "@/components/SceneList";

const ACTIVE = "suggested,scripting,script_ready,failed";

export default function Page() {
  return (
    <Suspense fallback={<p className="text-sm text-muted">Đang tải…</p>}>
      <TopicsPage />
    </Suspense>
  );
}

function TopicsPage() {
  const qc = useQueryClient();
  const router = useRouter();
  const selected = Number(useSearchParams().get("video")) || null;
  const setSelected = (id: number) => router.replace(`/topics?video=${id}`, { scroll: false });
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
      <PageHeader title="Chủ đề & kịch bản" desc="Chọn chủ đề, để AI viết kịch bản, kéo thả các cảnh cho ưng ý rồi dựng video.">
        <Button variant="secondary" icon="bulb" onClick={() => suggest.mutate()} disabled={suggest.isPending}>
          Gợi ý chủ đề từ xu hướng
        </Button>
      </PageHeader>
      {msg && <Notice msg={msg.text} tone={msg.tone} />}
      {videos.isError && <OfflineBox />}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[380px_1fr]">
        <div className="space-y-4">
          <NewVideo
            onCreated={(v) => {
              setSelected(v.id);
              refresh();
            }}
          />
          <Card>
            <h2 className="px-4 pb-2 pt-4 font-bold">Đang làm: {list.length}</h2>
            <ul className="max-h-[65vh] space-y-0.5 overflow-y-auto px-2 pb-2 pt-1">
              {list.map((v) => (
                <li key={v.id}>
                  <button
                    onClick={() => setSelected(v.id)}
                    className={`w-full rounded-xl px-3 py-2.5 text-left hover:bg-sunken ${selected === v.id ? "bg-sunken ring-2 ring-accent-strong" : ""}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="line-clamp-2 min-w-0 break-words text-sm font-bold">
                        {v.title || v.trend_title}
                      </p>
                      <StatusBadge status={v.status} />
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-xs text-muted">
                      {v.trend_source === "manual" ? "Ý tưởng của bạn" : v.trend_source === "import" ? "Kịch bản của bạn" : "Từ xu hướng"}
                      {v.score != null && `, điểm ${Math.round(v.score)}`}, {fmtTime(v.updated_at)}
                    </p>
                  </button>
                </li>
              ))}
              {videos.data && list.length === 0 && (
                <li className="px-3 py-4 text-sm text-muted">
                  Chưa có chủ đề. Nhập ý tưởng của bạn ở trên, hoặc bấm “Gợi ý chủ đề từ xu hướng”.
                </li>
              )}
            </ul>
          </Card>
        </div>

        {current ? (
          <VideoDetail key={current.id} video={current} onChanged={refresh} />
        ) : (
          <Card>
            <Empty mood="happy" title="Chọn một chủ đề để mở kịch bản" />
          </Card>
        )}
      </div>
    </div>
  );
}

function NewVideo({ onCreated }: { onCreated: (v: Video) => void }) {
  const [mode, setMode] = useState<"idea" | "script">("idea");
  const [text, setText] = useState("");
  return (
    <Card className="space-y-3 p-4">
      <div role="radiogroup" aria-label="Cách làm video" className="grid grid-cols-2 gap-1 rounded-xl bg-sunken p-1">
        {([["idea", "Từ ý tưởng"], ["script", "Kịch bản có sẵn"]] as const).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={mode === id}
            onClick={() => setMode(id)}
            className={`rounded-lg px-2 py-2 text-sm font-bold ${mode === id ? "bg-accent text-onaccent" : "hover:brightness-95"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {mode === "idea" ? (
        <NewIdea onCreated={onCreated} onScript={(t) => { setText(t); setMode("script"); }} />
      ) : (
        <ImportScript text={text} setText={setText} onCreated={onCreated} />
      )}
    </Card>
  );
}

/** Paste a finished script: every spoken word stays, the AI only directs the pictures. */
function ImportScript({ text, setText, onCreated }: { text: string; setText: (t: string) => void; onCreated: (v: Video) => void }) {
  const [title, setTitle] = useState("");
  const [format, setFormat] = useState("youtube_long");
  const chosen = useFormats().find((f) => f.id === format);
  const [settled, setSettled] = useState(text); // checked half a second after the last change
  useEffect(() => {
    const t = setTimeout(() => setSettled(text), 500);
    return () => clearTimeout(t);
  }, [text]);
  const ready = settled.trim().length > 20;
  const preview = useQuery({
    queryKey: ["script-preview", settled],
    queryFn: () => api.previewScript({ text: settled }),
    enabled: ready,
    retry: false,
    gcTime: 60_000,
  });
  const p = ready && settled === text ? preview.data : undefined;
  const create = useMutation({
    mutationFn: () => api.importScript({ text, title: title.trim() || undefined, format }),
    onSuccess: (v) => {
      setText("");
      setTitle("");
      onCreated(v);
    },
  });
  const outside = p && chosen && (p.seconds < chosen.min_sec * 0.9 || p.seconds > chosen.max_sec * 1.1);
  return (
    <div className="space-y-2.5">
      <p className="text-[13px] text-muted">
        Dán cả kịch bản vào đây. Tool giữ nguyên lời đọc, AI chỉ chọn nhân vật, bối cảnh và máy quay.
      </p>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-label="Kịch bản có sẵn"
        placeholder={"Cảnh 1\nLời đọc: …\nPrompt: …\n\nCảnh 2\nLời đọc: …\n\n(hoặc văn bản thường, tool tự chia cảnh)"}
        rows={8}
        className={inputCls}
      />
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        maxLength={110}
        aria-label="Tiêu đề"
        placeholder={p ? `Tiêu đề: ${p.title}` : "Tiêu đề, để trống thì lấy trong kịch bản"}
        className={inputCls}
      />
      {p && (
        <details className="rounded-xl bg-sunken p-3 text-sm">
          <summary>
            <b>{p.scenes.length} cảnh</b>, {p.words.toLocaleString("vi-VN")} từ, dài khoảng {fmtLen(p.seconds)}. Bấm để xem
          </summary>
          <ol className="mt-2 max-h-72 space-y-1.5 overflow-y-auto text-[13px]">
            {p.scenes.map((s) => (
              <li key={s.n}>
                <b>{s.n}.</b> {s.narration}
              </li>
            ))}
          </ol>
        </details>
      )}
      {ready && settled === text && preview.isError && <ErrorBox msg={(preview.error as Error).message} />}
      <FormatPicker value={format} onChange={(f) => setFormat(f.id)} />
      {outside && (
        <p className="text-[13px] font-medium text-accent-strong">
          Kịch bản dài khoảng {fmtLen(p.seconds)}, ngoài khoảng của {chosen.label}. Vẫn dựng đủ, nhưng nên chọn loại video khác.
        </p>
      )}
      <Button onClick={() => create.mutate()} disabled={!p || create.isPending}>
        {create.isPending ? "Đang tạo…" : "Dùng kịch bản này"}
      </Button>
      {create.isError && <ErrorBox msg={(create.error as Error).message} />}
    </div>
  );
}

function NewIdea({ onCreated, onScript }: { onCreated: (v: Video) => void; onScript: (text: string) => void }) {
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
  const [format, setFormat] = useState("tiktok");
  const [sec, setSec] = useState<number | null>(null);
  const chosen = useFormats().find((f) => f.id === format);
  const looksLikeScript = (idea.match(/(Cảnh|Scene)\s+\d+/gi)?.length ?? 0) >= 3;
  const create = useMutation({
    mutationFn: () => api.newVideo({ title, idea: idea || undefined, write_now: true, format, target_sec: sec }),
    onSuccess: (v) => {
      setTitle("");
      setIdea("");
      onCreated(v);
    },
  });
  return (
    <div className="space-y-2.5">
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        aria-label="Chủ đề"
        placeholder="Chủ đề, ví dụ: Tóm lại là… deadline"
        className={inputCls}
      />
      <textarea
        value={idea}
        onChange={(e) => setIdea(e.target.value)}
        aria-label="Dặn thêm cho AI"
        placeholder="Góc hài hoặc lời dặn thêm, không bắt buộc…"
        rows={2}
        className={inputCls}
      />
      {looksLikeScript && (
        <div className="space-y-2 rounded-xl bg-sunken p-3 text-sm">
          <p>Đây có vẻ là kịch bản hoàn chỉnh. Ở mục này AI sẽ viết lại thành kịch bản khác.</p>
          <Button small variant="secondary" onClick={() => { onScript(idea); setIdea(""); }}>
            Giữ nguyên kịch bản của tôi
          </Button>
        </div>
      )}
      <FormatPicker value={format} onChange={(f) => { setFormat(f.id); setSec(null); }} />
      {chosen && <LengthSlider format={chosen} value={sec} onChange={setSec} />}
      <Button onClick={() => create.mutate()} disabled={title.trim().length < 2 || create.isPending}>
        {create.isPending ? "Đang tạo…" : "AI viết kịch bản"}
      </Button>
      {create.isError && <ErrorBox msg={(create.error as Error).message} />}
    </div>
  );
}

function FormatRow({ video, onChanged }: { video: Video; onChanged: () => void }) {
  const format = useFormats().find((f) => f.id === (video.format ?? "tiktok"));
  const save = useMutation({
    mutationFn: (b: { format?: string; target_sec?: number | null }) => api.saveMeta(video.id, b),
    onSuccess: onChanged,
  });
  const [sec, setSec] = useState(video.target_sec);
  if (!format) return null;
  return (
    <details className="rounded-xl bg-sunken p-3">
      <summary className="text-sm">
        <b>{format.label}</b>, khoảng {fmtLen(video.target_sec ?? format.default_sec)}. Bấm để đổi
      </summary>
      <div className="mt-3 space-y-3 rounded-xl bg-surface p-3">
        <FormatPicker value={format.id} onChange={(f) => { setSec(null); save.mutate({ format: f.id }); }} />
        <LengthSlider format={format} value={sec} onChange={setSec} />
        <Button small variant="secondary" disabled={sec === video.target_sec || save.isPending} onClick={() => save.mutate({ target_sec: sec })}>
          Lưu độ dài
        </Button>
        {video.current_revision > 0 && <p className="text-[13px] text-muted">Kịch bản hiện tại không tự dài ra hay ngắn lại. Đổi xong hãy bấm “Viết lại khác hẳn”.</p>}
        {save.isError && <ErrorBox msg={(save.error as Error).message} />}
      </div>
    </details>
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
  const complete = !!draft && draft.scenes.every((s) => s.narration.trim() && s.visual_prompt.trim());
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);
  const busy = video.status === "scripting";

  return (
    <Card className="space-y-5 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[13px] text-muted">
            Video {video.id}
            {video.current_revision > 0 && `, bản ${video.current_revision}`}
          </p>
          <h2 className="break-words text-2xl font-black">{video.trend_title}</h2>
          {video.idea && <p className="mt-1 text-sm line-clamp-4 break-words text-muted">Ý tưởng: {video.idea}</p>}
        </div>
        <StatusBadge status={video.status} />
      </div>

      {msg && <Notice msg={msg.text} tone={msg.tone} />}
      {video.status === "failed" && video.error && <ErrorBox msg={video.error} />}

      <div className="flex flex-wrap gap-2">
        {video.status === "suggested" && (
          <Button onClick={() => act.mutate({ action: "make" })} disabled={act.isPending}>
            AI viết kịch bản
          </Button>
        )}
        {video.status === "script_ready" && (
          <>
            <Button icon="film" onClick={() => act.mutate({ action: "build" })} disabled={act.isPending || dirty}>
              Dựng video
            </Button>
            <Button variant="secondary" icon="retry" onClick={() => act.mutate({ action: "rewrite" })} disabled={act.isPending}>
              {video.trend_source === "import" ? "Chỉ đạo lại hình" : "Viết lại khác hẳn"}
            </Button>
          </>
        )}
        {video.status === "failed" && (
          <Button onClick={() => act.mutate({ action: "retry" })} disabled={act.isPending}>
            Thử lại
          </Button>
        )}
        {video.status !== "rejected" && (
          <Button variant="danger" icon="trash" onClick={() => act.mutate({ action: "reject" })} disabled={act.isPending}>
            Bỏ
          </Button>
        )}
      </div>
      {dirty && <p className="text-sm font-medium text-accent-strong">Bạn đang sửa dở. Lưu bản sửa trước khi dựng.</p>}

      {(video.status === "suggested" || video.status === "script_ready") && (
        <div className="space-y-2 rounded-xl bg-sunken p-3">
          <p className="text-sm font-bold">Nhờ AI sửa bằng lời</p>
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            rows={2}
            aria-label="Yêu cầu sửa"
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

      {(video.status === "suggested" || video.status === "script_ready") && <FormatRow video={video} onChanged={onChanged} />}
      {busy && <p className="text-sm font-medium text-accent-strong">{video.trend_source === "import" ? "AI đang chọn nhân vật, bối cảnh, máy quay. Lời đọc của bạn giữ nguyên." : "AI đang viết…"} Trang sẽ tự cập nhật.</p>}
      {detail.isLoading && <p className="text-sm text-muted">Đang tải kịch bản…</p>}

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

          <SceneList
            key={draftFor}
            scenes={draft.scenes}
            readOnly={video.status !== "script_ready"}
            onChange={(scenes) => setDraft({ ...draft, scenes })}
          />
          <Field label="Câu kết (CTA)">
            <input value={draft.cta} onChange={(e) => setDraft({ ...draft, cta: e.target.value })} className={inputCls} />
          </Field>
          {video.status === "script_ready" && (
            <div className="flex flex-wrap items-center gap-2">
              <Button icon="save" onClick={() => save.mutate()} disabled={!dirty || !complete || save.isPending}>
                Lưu bản sửa
              </Button>
              <Button variant="ghost" onClick={() => setDraftFor(null)} disabled={!dirty}>
                Hoàn tác
              </Button>
              {!complete && <span className="text-sm text-muted">Mỗi cảnh cần có lời đọc và mô tả hình.</span>}
            </div>
          )}
          {detail.data && detail.data.revisions.length > 1 && (
            <details className="text-sm text-muted">
              <summary>Lịch sử {detail.data.revisions.length} bản</summary>
              <ul className="mt-2 space-y-1">
                {detail.data.revisions.map((r) => (
                  <li key={r.id}>
                    Bản {r.revision}, {fmtTime(r.created_at)}
                    {r.instruction && <span>: “{r.instruction}”</span>}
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
