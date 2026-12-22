"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import {
  DndContext, DragOverlay, MouseSensor, pointerWithin, TouchSensor,
  useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent,
} from "@dnd-kit/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtLen, fmtTime, mediaUrl, type Action, type Video, type VideoStatus } from "@/lib/api";
import { btnCls, Button, Field, inputCls, OfflineBox, PageHeader, stageStyle } from "@/components/ui";
import Icon from "@/components/Icon";
import Mascot from "@/components/Mascot";
import { useToast } from "@/components/Toast";
import { PLATFORM_LABEL, PLATFORMS, useFormats } from "@/components/FormatPicker";
import { viAccessibility } from "@/lib/dnd";

type ColId = "idea" | "script" | "build" | "review" | "done";
const COLS: { id: ColId; title: string; stage: string; mood: string; empty: string }[] = [
  { id: "idea", title: "Ý tưởng", stage: "--s-idea", mood: "happy", empty: "Bấm “Gợi ý chủ đề” hoặc thêm ý tưởng của bạn." },
  { id: "script", title: "Kịch bản", stage: "--s-script", mood: "relaxed", empty: "Kéo một ý tưởng vào đây để AI viết kịch bản." },
  { id: "build", title: "Đang dựng", stage: "--s-build", mood: "wired", empty: "Kéo kịch bản đã ưng vào đây để dựng video." },
  { id: "review", title: "Chờ duyệt", stage: "--s-review", mood: "shocked", empty: "Video dựng xong sẽ tự về đây." },
  { id: "done", title: "Đã duyệt", stage: "--s-done", mood: "proud", empty: "Kéo video đã xem vào đây để duyệt." },
];
const DONE_LIMIT = 15;

function columnOf(v: Video): ColId | null {
  if (v.status === "suggested") return "idea";
  if (v.status === "scripting" || v.status === "script_ready") return "script";
  if (v.status === "producing" || v.status === "rendering") return "build";
  if (v.status === "review") return "review";
  if (v.status === "failed") return v.failed_step === "publish" ? "done" : v.failed_step === "produce" ? "build" : "script";
  if (v.status === "rejected") return null;
  return "done";
}

type Move = { action: Action; label: string; next: VideoStatus } | { ask: true; label: string } | { no: string };

/** What dropping a video on a column means. */
function moveFor(v: Video, to: ColId | "trash"): Move {
  if (to === "trash")
    return ["published", "publishing"].includes(v.status)
      ? { no: "Video đã đăng thì không bỏ được." }
      : { action: "reject", label: "Thả để bỏ", next: "rejected" };
  const s = v.status;
  if (s === "scripting" || s === "producing" || s === "rendering") return { no: "Đang chạy, chờ xong rồi mới chuyển được." };
  if (s === "publishing") return { no: "Video đang được đăng lên kênh." };
  if (s === "failed") return { no: "Video đang lỗi. Bấm “Thử lại” trên thẻ trước." };
  if (to === "script") {
    if (s === "suggested") return { action: "make", label: "Thả để AI viết kịch bản", next: "scripting" };
    if (s === "review") return { ask: true, label: "Thả để yêu cầu sửa" };
  }
  if (to === "build") {
    if (s === "script_ready") return { action: "build", label: "Thả để dựng video", next: "producing" };
    if (s === "review" || s === "approved") return { action: "rebuild", label: "Thả để dựng lại", next: "producing" };
    if (s === "suggested") return { no: "Cần có kịch bản trước. Kéo vào cột Kịch bản." };
  }
  if (to === "done" && s === "review") return { action: "approve", label: "Thả để duyệt và đăng", next: "approved" };
  if (to === "done") return { no: "Cần dựng và xem video trước khi duyệt." };
  if (to === "review") return { no: "Video tự về cột này khi dựng xong." };
  return { no: "Không chuyển ngược về bước này được." };
}

export default function BoardPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [drag, setDrag] = useState<Video | null>(null);
  const [editing, setEditing] = useState<Video | null>(null);
  const [playing, setPlaying] = useState<Video | null>(null);
  const key = ["videos", "board"];
  const videos = useQuery({ queryKey: key, queryFn: () => api.videos(), refetchInterval: drag ? false : 4_000 });
  const list = videos.data ?? [];
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 220, tolerance: 8 } }),
  );

  const act = useMutation({
    mutationFn: (p: { v: Video; action: Action; next?: VideoStatus; instruction?: string }) =>
      api.action(p.v.id, { action: p.action, revision: p.v.current_revision || undefined, instruction: p.instruction }),
    onMutate: async (p) => {
      await qc.cancelQueries({ queryKey: key });
      const before = qc.getQueryData<Video[]>(key);
      if (p.next)
        qc.setQueryData<Video[]>(key, (l) => l?.map((x) => (x.id === p.v.id ? { ...x, status: p.next as VideoStatus } : x)));
      return { before };
    },
    onError: (e, _p, ctx) => {
      qc.setQueryData(key, ctx?.before);
      toast({ text: (e as Error).message, tone: "error" });
    },
    onSuccess: (r, p) =>
      toast({
        text: r.message,
        action: p.action === "reject" ? { label: "Lấy lại", run: () => act.mutate({ v: p.v, action: "restore" }) } : undefined,
      }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["videos"] }),
  });
  const suggest = useMutation({
    mutationFn: () => api.suggest(),
    onSuccess: () => toast({ text: "Đang chọn chủ đề từ xu hướng…" }),
    onError: (e) => toast({ text: (e as Error).message, tone: "error" }),
  });

  const run = (v: Video, to: ColId | "trash") => {
    const m = moveFor(v, to);
    if ("no" in m) toast({ text: m.no, tone: "error" });
    else if ("ask" in m) setEditing(v);
    else act.mutate({ v, action: m.action, next: m.next });
  };
  const onDragEnd = (e: DragEndEvent) => {
    const v = drag;
    setDrag(null);
    const to = e.over?.id as ColId | "trash" | undefined;
    if (v && to && to !== columnOf(v)) run(v, to);
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Bảng sản xuất" desc="Kéo thẻ sang cột kế tiếp để chạy bước đó. Trên điện thoại, giữ thẻ một chút rồi kéo.">
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" icon="bulb" onClick={() => suggest.mutate()} disabled={suggest.isPending}>
            Gợi ý chủ đề
          </Button>
          <Link href="/topics" className={btnCls()}>
            <Icon name="plus" size={17} />
            Thêm ý tưởng
          </Link>
        </div>
      </PageHeader>
      {videos.isError && <OfflineBox />}

      <DndContext
        id="board"
        accessibility={viAccessibility}
        sensors={sensors}
        collisionDetection={pointerWithin}
        onDragStart={(e) => setDrag(list.find((v) => v.id === e.active.id) ?? null)}
        onDragCancel={() => setDrag(null)}
        onDragEnd={onDragEnd}
      >
        <div className="-mx-4 flex snap-x scroll-px-4 gap-3 sm:scroll-px-8 overflow-x-auto px-4 pb-4 pt-2 sm:-mx-8 sm:px-8">
          {COLS.map((c) => {
            const items = list.filter((v) => columnOf(v) === c.id);
            return (
              <Column key={c.id} col={c} count={items.length} drag={drag} loading={videos.isLoading}>
                {items.slice(0, c.id === "done" ? DONE_LIMIT : undefined).map((v) => (
                  <DraggableCard key={v.id} v={v} onRun={(to) => run(v, to)} onPlay={() => setPlaying(v)} onRetry={() => act.mutate({ v, action: "retry" })} />
                ))}
                {c.id === "done" && items.length > DONE_LIMIT && (
                  <Link href="/videos" className="block py-2 text-center text-sm font-bold underline">
                    Xem cả {items.length} video
                  </Link>
                )}
              </Column>
            );
          })}
        </div>
        <Trash drag={drag} />
        <DragOverlay dropAnimation={null}>
          {drag && (
            <div className="rotate-3 cursor-grabbing">
              <VideoCard v={drag} />
            </div>
          )}
        </DragOverlay>
      </DndContext>

      {editing && (
        <EditDialog
          v={editing}
          onClose={() => setEditing(null)}
          onSend={(instruction) => {
            act.mutate({ v: editing, action: "edit", next: "scripting", instruction });
            setEditing(null);
          }}
        />
      )}
      {playing && (
        <Dialog title={playing.title || playing.trend_title} onClose={() => setPlaying(null)}>
          <video src={mediaUrl(playing.output_path) ?? undefined} controls autoPlay playsInline className="mx-auto max-h-[65dvh] rounded-xl bg-black" />
          {playing.status === "review" && (
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="secondary" icon="pencil" onClick={() => { setEditing(playing); setPlaying(null); }}>
                Yêu cầu sửa
              </Button>
              <Button icon="check" onClick={() => { run(playing, "done"); setPlaying(null); }}>
                Duyệt và đăng
              </Button>
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}

function Column({ col, count, drag, loading, children }: {
  col: (typeof COLS)[number]; count: number; drag: Video | null; loading: boolean; children: React.ReactNode;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: col.id });
  const own = drag && columnOf(drag) === col.id;
  const move = drag && !own ? moveFor(drag, col.id) : null;
  const can = move && !("no" in move);
  return (
    <section
      ref={setNodeRef}
      data-col={col.id}
      style={stageStyle(col.stage)}
      aria-label={`${col.title}, ${count} video`}
      className={`stage-tint flex min-h-[62dvh] w-[270px] shrink-0 snap-start flex-col rounded-[22px] p-3 transition-opacity xl:w-auto xl:min-w-[200px] xl:flex-1 ${
        move && !can ? "opacity-45" : ""
      } ${can ? "ring-3 ring-[var(--stage)]" : ""} ${can && isOver ? "ring-6" : ""}`}
    >
      <header className="mb-3 flex items-center gap-2 px-1">
        <Mascot mood={col.mood} size={38} className={col.id === "build" && count > 0 ? "wobble" : ""} />
        <h2 className="text-lg font-black">{col.title}</h2>
        <span className="stage-text ml-auto text-lg font-black tabular-nums">{count}</span>
      </header>
      {can && <p className="stage-solid mb-3 rounded-xl px-3 py-2.5 text-center text-sm font-bold text-onaccent">{move.label}</p>}
      <div className="flex flex-1 flex-col gap-3.5">
        {children}
        {count === 0 && !can && <p className="px-2 py-6 text-center text-sm">{loading ? "Đang tải…" : col.empty}</p>}
      </div>
    </section>
  );
}

function Trash({ drag }: { drag: Video | null }) {
  const { setNodeRef, isOver } = useDroppable({ id: "trash" });
  return (
    <div
      ref={setNodeRef}
      data-col="trash"
      inert={!drag}
      className={`fixed inset-x-0 bottom-5 z-30 mx-auto flex w-64 items-center justify-center gap-2 rounded-2xl border-3 border-dashed border-[var(--s-fail)] py-5 font-bold transition-opacity ${
        drag ? "opacity-100" : "pointer-events-none opacity-0"
      } ${isOver ? "bg-[#a3182c] text-white" : "bg-surface"}`}
    >
      <Icon name="trash" /> Thả vào đây để bỏ
    </div>
  );
}

type CardProps = { v: Video; onRun?: (to: ColId | "trash") => void; onPlay?: () => void; onRetry?: () => void };

function DraggableCard(p: CardProps) {
  const { setNodeRef, listeners, isDragging } = useDraggable({ id: p.v.id });
  return (
    <div ref={setNodeRef} {...listeners} data-card={p.v.id} className={`cursor-grab select-none ${isDragging ? "opacity-30" : ""}`}>
      <VideoCard {...p} />
    </div>
  );
}

const WORKING: Partial<Record<VideoStatus, string>> = {
  scripting: "AI đang viết…",
  producing: "Đang tạo giọng và hình…",
  rendering: "Đang ghép video…",
  publishing: "Đang đăng lên kênh…",
};
const NEXT: Partial<Record<VideoStatus, { to: ColId; label: string }>> = {
  suggested: { to: "script", label: "Viết kịch bản" },
  script_ready: { to: "build", label: "Dựng video" },
  review: { to: "done", label: "Duyệt" },
};

function VideoCard({ v, onRun, onPlay, onRetry }: CardProps) {
  const src = v.status === "review" || columnOf(v) === "done" ? mediaUrl(v.output_path) : null;
  const working = WORKING[v.status];
  const next = NEXT[v.status];
  const name = v.title || v.trend_title;
  const format = useFormats().find((f) => f.id === (v.format ?? "tiktok"));
  return (
    <article className="sign overflow-hidden rounded-xl bg-surface">
      {src && (
        <button type="button" onClick={onPlay} aria-label={`Xem video ${name}`} className="group relative block w-full bg-[#2b2d42]">
          <video src={`${src}#t=1`} muted playsInline preload="metadata" tabIndex={-1} className="pointer-events-none aspect-[4/3] w-full object-cover object-[50%_38%]" />
          <span className="absolute bottom-2 left-2 flex items-center gap-1 rounded-md bg-[#2b2d42] px-2 py-0.5 text-xs font-bold text-white group-hover:bg-black">
            <Icon name="play" size={12} />
            {v.duration_sec ? fmtLen(v.duration_sec) : "Xem"}
          </span>
        </button>
      )}
      <div className="space-y-2 p-3">
        {format && <p className="text-xs font-medium text-muted">{format.label}{v.episode ? `, tập ${v.episode}` : ""}</p>}
        <h3 className="line-clamp-3 break-words text-[15px] font-bold leading-snug">{name}</h3>
        {v.status === "suggested" && v.idea && <p className="line-clamp-3 text-[13px] text-muted">{v.idea}</p>}
        {v.status === "failed" && <p className="line-clamp-4 break-words text-[13px] font-medium text-[color-mix(in_oklab,var(--s-fail)_70%,var(--mix-text))]">Lỗi: {v.error}</p>}
        {v.status === "scheduled" && v.scheduled_at && <p className="text-[13px] font-medium">Sẽ đăng {fmtTime(v.scheduled_at)}</p>}
        {v.status === "published" && (
          <p className="flex flex-wrap gap-x-3 text-[13px]">
            {PLATFORMS.filter((p) => v.published[p]).map((p) =>
              v.published[p]?.url ? (
                <a key={p} href={v.published[p]?.url ?? ""} target="_blank" rel="noreferrer" className="font-bold underline">{PLATFORM_LABEL[p]}</a>
              ) : (
                <span key={p}>{PLATFORM_LABEL[p]}: đã gửi</span>
              ),
            )}
          </p>
        )}
        {working && <p className="text-[13px] font-medium text-muted">{working}</p>}
        <div className="flex items-center gap-1">
          {next && (
            <Button small onClick={() => onRun?.(next.to)}>
              {next.label}
            </Button>
          )}
          {v.status === "failed" && (
            <Button small icon="retry" onClick={onRetry}>
              Thử lại
            </Button>
          )}
          {src && columnOf(v) === "done" && (
            <a href={src} download className={btnCls("secondary", true)}>
              <Icon name="download" size={15} />
              Tải về
            </a>
          )}
          {v.current_revision > 0 && v.status === "script_ready" && (
            <Link href={`/topics?video=${v.id}`} draggable={false} className={btnCls("ghost", true)}>
              Sửa
            </Link>
          )}
          {!["published", "publishing"].includes(v.status) && (
            <button type="button" onClick={() => onRun?.("trash")} aria-label={`Bỏ video ${name}`} title="Bỏ" className="ml-auto rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink">
              <Icon name="trash" size={16} />
            </button>
          )}
        </div>
      </div>
    </article>
  );
}

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const opened = useRef(false);
  return (
    <dialog
      ref={(el) => {
        if (el && !opened.current) {
          opened.current = true;
          el.showModal();
        }
        if (!el) opened.current = false;
      }}
      onClose={onClose}
      onClick={(e) => e.target === e.currentTarget && onClose()}
      className="m-auto w-[min(94vw,30rem)] overscroll-contain rounded-2xl bg-surface p-0 text-ink backdrop:bg-black/55"
    >
      <div className="space-y-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-xl font-black">{title}</h2>
          <button type="button" aria-label="Đóng" onClick={onClose} className="rounded-lg p-1 hover:bg-sunken">
            <Icon name="x" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function EditDialog({ v, onClose, onSend }: { v: Video; onClose: () => void; onSend: (t: string) => void }) {
  const [text, setText] = useState("");
  return (
    <Dialog title="Cần sửa gì?" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) onSend(text);
        }}
      >
        <p className="text-sm text-muted">AI sẽ viết lại kịch bản của “{v.title || v.trend_title}”. Xong bạn kéo thẻ sang Đang dựng để làm video mới.</p>
        <Field label="Yêu cầu">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} placeholder="Ví dụ: cảnh 2 hài hơn, thêm câu chốt bất ngờ…" className={inputCls} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Đóng</Button>
          <Button type="submit" disabled={!text.trim()}>Gửi yêu cầu sửa</Button>
        </div>
      </form>
    </Dialog>
  );
}
