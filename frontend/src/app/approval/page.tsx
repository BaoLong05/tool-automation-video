"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtLen, mediaUrl, type Action, type Platform, type Video } from "@/lib/api";
import { btnCls, Button, Card, Empty, Field, inputCls, Notice, OfflineBox, PageHeader } from "@/components/ui";
import Icon from "@/components/Icon";
import { TargetPicker, useFormats } from "@/components/FormatPicker";

export default function ApprovalPage() {
  const videos = useQuery({ queryKey: ["videos", "review"], queryFn: () => api.videos("review"), refetchInterval: 5_000 });
  const list = videos.data ?? [];
  return (
    <div className="space-y-6">
      <PageHeader
        title="Hàng chờ duyệt"
        desc="Xem video, sửa caption và hashtag, rồi bấm Duyệt. Cũng duyệt được trên Telegram."
      />
      {videos.isError && <OfflineBox />}
      {videos.data && list.length === 0 && (
        <Card>
          <Empty mood="relaxed" title="Không còn video nào chờ duyệt">Video dựng xong sẽ hiện ở đây và được gửi qua Telegram.</Empty>
        </Card>
      )}
      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-2">
        {list.map((v) => (
          <ReviewCard key={`${v.id}-${v.current_revision}`} video={v} />
        ))}
      </div>
    </div>
  );
}

function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  if (d.getTime() < Date.now()) return "";
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function ReviewCard({ video }: { video: Video }) {
  const qc = useQueryClient();
  const [title, setTitle] = useState(video.title ?? "");
  const [caption, setCaption] = useState(video.caption ?? "");
  const [tags, setTags] = useState(video.hashtags.join(" "));
  const format = useFormats().find((f) => f.id === (video.format ?? "tiktok"));
  const initial = video.targets ?? (format ? [format.platform] : []);
  const [picked, setPicked] = useState<Platform[] | null>(null);
  const targets = picked ?? initial;
  const [when, setWhen] = useState(toLocalInput(video.scheduled_at));
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts }).data ?? [];
  const ready = targets.some((t) => accounts.find((a) => a.platform === t)?.connected);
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
    mutationFn: async (body: { action: Action; instruction?: string }) => {
      if (body.action === "approve")
        await api.saveMeta(video.id, { targets, scheduled_at: when ? new Date(when).toISOString() : null });
      return api.action(video.id, { ...body, revision: video.current_revision });
    },
    onSuccess: (r) => done(r.message),
    onError: fail,
  });
  const src = mediaUrl(video.output_path);
  const dirty = title !== (video.title ?? "") || caption !== (video.caption ?? "") || tags !== video.hashtags.join(" ");

  return (
    <Card className="flex flex-col gap-5 p-5 sm:flex-row">
      <div className={`w-full shrink-0 ${format?.long ? "sm:w-80" : "sm:w-64"}`}>
        {src ? (
          <video src={src} controls playsInline className={`${format?.long ? "aspect-video" : "aspect-[9/16]"} w-full rounded-xl bg-black`} />
        ) : (
          <div className="flex aspect-[9/16] items-center justify-center rounded-xl bg-sunken text-sm text-muted">
            Chưa có file video
          </div>
        )}
        {src && (
          <a href={src} download className={`${btnCls("ghost")} mt-2 w-full`}>
            <Icon name="download" size={17} />
            Tải video
          </a>
        )}
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        <p className="text-[13px] text-muted">
          Video {video.id}, bản {video.current_revision}
          {video.duration_sec ? `, ${fmtLen(video.duration_sec)}` : ""}
          {format ? `, ${format.label}` : ""}
        </p>
        {msg && <Notice msg={msg.text} tone={msg.tone} />}
        <Field label="Tiêu đề">
          <input value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
        </Field>
        <Field label="Caption">
          <textarea value={caption} rows={3} onChange={(e) => setCaption(e.target.value)} className={inputCls} />
        </Field>
        <Field label="Hashtag">
          <input value={tags} onChange={(e) => setTags(e.target.value)} className={inputCls} />
        </Field>
        <TargetPicker value={targets} onChange={setPicked} />
        <Field label="Giờ đăng (để trống là đăng ngay khi duyệt)">
          <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} className={`${inputCls} sm:!w-60`} />
        </Field>
        {!ready && (
          <p className="text-sm text-muted">
            Kênh đã chọn chưa được kết nối, nên duyệt xong bạn sẽ tải video về đăng tay.{" "}
            <Link href="/accounts" className="font-bold text-accent-strong underline">Kết nối kênh</Link>
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button icon="check" onClick={() => act.mutate({ action: "approve" })} disabled={act.isPending || dirty}>
            {!ready ? "Duyệt" : when ? "Duyệt và hẹn giờ" : "Duyệt và đăng ngay"}
          </Button>
          <Button variant="secondary" icon="save" onClick={() => saveMeta.mutate()} disabled={!dirty || saveMeta.isPending}>
            Lưu chữ
          </Button>
          <Button variant="secondary" icon="retry" onClick={() => act.mutate({ action: "rebuild" })} disabled={act.isPending}>
            Dựng lại
          </Button>
          <Button variant="danger" icon="trash" onClick={() => act.mutate({ action: "reject" })} disabled={act.isPending}>
            Bỏ
          </Button>
        </div>
        {dirty && <p className="text-sm font-medium text-accent-strong">Lưu chữ trước khi duyệt.</p>}
        <div className="space-y-2 rounded-xl bg-sunken p-3">
          <p className="text-sm font-bold">Nhờ AI sửa kịch bản, rồi bạn dựng lại</p>
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            rows={2}
            aria-label="Yêu cầu sửa"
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
