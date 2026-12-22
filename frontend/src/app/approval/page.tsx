"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, mediaUrl, type Action, type Video } from "@/lib/api";
import { Button, Card, ErrorBox, inputCls, Notice, PageHeader } from "@/components/ui";

export default function ApprovalPage() {
  const videos = useQuery({ queryKey: ["videos", "review"], queryFn: () => api.videos("review"), refetchInterval: 5_000 });
  const list = videos.data ?? [];
  return (
    <div className="space-y-6">
      <PageHeader
        title="Hàng chờ duyệt"
        desc="Xem video, sửa caption và hashtag, rồi bấm Duyệt. Cũng duyệt được trên Telegram."
      />
      {videos.isError && <ErrorBox msg="Không kết nối được backend (uvicorn cổng 8000)." />}
      {videos.data && list.length === 0 && (
        <Card className="p-8 text-sm text-zinc-500">Chưa có video nào chờ duyệt.</Card>
      )}
      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-2">
        {list.map((v) => (
          <ReviewCard key={`${v.id}-${v.current_revision}`} video={v} />
        ))}
      </div>
    </div>
  );
}

function ReviewCard({ video }: { video: Video }) {
  const qc = useQueryClient();
  const [title, setTitle] = useState(video.title ?? "");
  const [caption, setCaption] = useState(video.caption ?? "");
  const [tags, setTags] = useState(video.hashtags.join(" "));
  const [instruction, setInstruction] = useState("");
  const [msg, setMsg] = useState<{ text: string; tone: "ok" | "error" } | null>(null);
  const done = (text: string) => {
    setMsg({ text, tone: "ok" });
    qc.invalidateQueries({ queryKey: ["videos"] });
    qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const fail = (e: unknown) => setMsg({ text: (e as Error).message, tone: "error" });

  const saveMeta = useMutation({
    mutationFn: () => api.saveMeta(video.id, { title, caption, hashtags: tags.split(/\s+/).filter(Boolean) }),
    onSuccess: () => done("Đã lưu tiêu đề, caption, hashtag."),
    onError: fail,
  });
  const act = useMutation({
    mutationFn: (body: { action: Action; instruction?: string }) =>
      api.action(video.id, { ...body, revision: video.current_revision }),
    onSuccess: (r) => done(r.message),
    onError: fail,
  });
  const src = mediaUrl(video.output_path);
  const dirty = title !== (video.title ?? "") || caption !== (video.caption ?? "") || tags !== video.hashtags.join(" ");

  return (
    <Card className="flex flex-col gap-4 p-4 sm:flex-row">
      <div className="w-full shrink-0 sm:w-64">
        {src ? (
          <video src={src} controls playsInline className="aspect-[9/16] w-full rounded-md bg-black" />
        ) : (
          <div className="flex aspect-[9/16] items-center justify-center rounded-md bg-zinc-100 text-sm text-zinc-500">
            Chưa có file video
          </div>
        )}
        {src && (
          <a href={src} download className="mt-2 block text-center text-xs text-zinc-600 hover:underline">
            ⬇️ Tải video
          </a>
        )}
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        <p className="text-xs text-zinc-500">
          Video #{video.id} · bản {video.current_revision}
          {video.duration_sec ? ` · ${Math.round(video.duration_sec)} giây` : ""}
        </p>
        {msg && <Notice msg={msg.text} tone={msg.tone} />}
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-500">Tiêu đề</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-500">Caption</span>
          <textarea value={caption} rows={3} onChange={(e) => setCaption(e.target.value)} className={inputCls} />
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium text-zinc-500">Hashtag</span>
          <input value={tags} onChange={(e) => setTags(e.target.value)} className={inputCls} />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => act.mutate({ action: "approve" })} disabled={act.isPending || dirty}>
            ✅ Duyệt
          </Button>
          <Button variant="secondary" onClick={() => saveMeta.mutate()} disabled={!dirty || saveMeta.isPending}>
            💾 Lưu chữ
          </Button>
          <Button variant="secondary" onClick={() => act.mutate({ action: "rebuild" })} disabled={act.isPending}>
            🔁 Dựng lại
          </Button>
          <Button variant="danger" onClick={() => act.mutate({ action: "reject" })} disabled={act.isPending}>
            🗑 Bỏ
          </Button>
        </div>
        {dirty && <p className="text-xs text-amber-700">Lưu chữ trước khi duyệt.</p>}
        <div className="space-y-2 rounded-md bg-zinc-50 p-3">
          <p className="text-sm font-medium">Sửa nội dung video (AI viết lại kịch bản, sau đó bạn dựng lại)</p>
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            rows={2}
            placeholder='Ví dụ: "cảnh 2 hài hơn", "thêm một câu chốt bất ngờ"'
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
      </div>
    </Card>
  );
}
