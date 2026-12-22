"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmtLen, type Plan, type PlanInput } from "@/lib/api";
import { Button, Card, Empty, ErrorBox, Field, inputCls, OfflineBox, PageHeader, Tag } from "@/components/ui";
import { FormatPicker, LengthSlider, PLATFORM_LABEL, TargetPicker, useFormats } from "@/components/FormatPicker";
import { useToast } from "@/components/Toast";

const MODES: { id: PlanInput["mode"]; label: string; desc: string }[] = [
  { id: "trend", label: "Theo xu hướng", desc: "AI chọn trend tốt nhất trong ngày" },
  { id: "theme", label: "Theo chủ đề", desc: "Bạn cho chủ đề, AI tự nghĩ ý mới mỗi video" },
  { id: "series", label: "Phim nhiều tập", desc: "AI viết tiếp từng tập, nhớ các tập trước" },
];
const BLANK: PlanInput = {
  name: "", enabled: true, format: "tiktok", target_sec: null, mode: "trend", theme: "", per_day: 4,
  start_time: "09:00", end_time: "21:00", targets: ["tiktok"], auto_publish: false,
};
const slotFmt = new Intl.DateTimeFormat("vi-VN", { weekday: "short", hour: "2-digit", minute: "2-digit" });

export default function AutopilotPage() {
  const plans = useQuery({ queryKey: ["plans"], queryFn: api.plans, refetchInterval: 15_000 });
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  return (
    <div className="max-w-5xl space-y-6">
      <PageHeader title="Tự động mỗi ngày" desc="Chọn mỗi ngày bao nhiêu video, AI tự viết kịch bản, dựng và đăng theo giờ.">
        {editing === null && (
          <Button icon="plus" onClick={() => setEditing("new")}>
            Tạo lịch mới
          </Button>
        )}
      </PageHeader>
      {plans.isError && <OfflineBox />}
      {editing && <PlanForm key={editing === "new" ? "new" : editing.id} plan={editing === "new" ? null : editing} onDone={() => setEditing(null)} />}
      {plans.data?.map((p) => (editing !== "new" && editing?.id === p.id ? null : <PlanCard key={p.id} plan={p} onEdit={() => setEditing(p)} />))}
      {plans.data?.length === 0 && !editing && (
        <Card>
          <Empty mood="proud" title="Chưa có lịch nào">Tạo một lịch, ví dụ 4 video mỗi ngày từ 9 giờ đến 21 giờ.</Empty>
        </Card>
      )}
    </div>
  );
}

function PlanCard({ plan, onEdit }: { plan: Plan; onEdit: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const format = useFormats().find((f) => f.id === plan.format);
  const refresh = () => qc.invalidateQueries({ queryKey: ["plans"] });
  const fail = (e: unknown) => toast({ text: (e as Error).message, tone: "error" });
  const { id, note, counts, next_slots, ...input } = plan;
  const save = useMutation({ mutationFn: (p: PlanInput) => api.savePlan(id, p), onSuccess: refresh, onError: fail });
  const run = useMutation({
    mutationFn: () => api.runPlan(id),
    onSuccess: () => { toast({ text: "AI đang làm thử một video. Xong sẽ chờ bạn duyệt." }); refresh(); },
    onError: fail,
  });
  const del = useMutation({
    mutationFn: () => api.deletePlan(id),
    onSuccess: () => {
      toast({ text: `Đã xóa lịch “${plan.name}”. Video đã làm vẫn còn.`, action: { label: "Lấy lại", run: () => { api.savePlan(null, { ...input, enabled: false }).then(refresh, fail); } } });
      refresh();
    },
    onError: fail,
  });
  const done = (counts.published ?? 0) + (counts.approved ?? 0);
  return (
    <Card className="space-y-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="break-words text-xl font-black">{plan.name}</h2>
          <p className="mt-0.5 text-sm text-muted">
            {plan.per_day} video mỗi ngày, {plan.start_time}–{plan.end_time}, {MODES.find((m) => m.id === plan.mode)?.label.toLowerCase()}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={plan.enabled}
          onClick={() => save.mutate({ ...input, enabled: !plan.enabled })}
          disabled={save.isPending}
          className="flex items-center gap-2 text-sm font-bold"
        >
          {plan.enabled ? "Đang chạy" : "Đang tắt"}
          <span className={`flex h-7 w-12 items-center rounded-full p-1 ${plan.enabled ? "justify-end bg-[var(--s-done)]" : "bg-line"}`}>
            <span className="size-5 rounded-full bg-white" />
          </span>
        </button>
      </div>
      <div className="flex flex-wrap gap-2">
        {format && <Tag stage="--s-build">{format.label}, khoảng {fmtLen(plan.target_sec ?? format.default_sec)}</Tag>}
        <Tag stage="--s-review">{plan.targets.length ? plan.targets.map((t) => PLATFORM_LABEL[t]).join(", ") : "Không đăng"}</Tag>
        <Tag stage={plan.auto_publish ? "--s-script" : "--s-idea"}>{plan.auto_publish ? "Tự đăng, không cần duyệt" : "Chờ bạn duyệt"}</Tag>
        <Tag stage="--s-done">Đã xong {done}, chờ duyệt {counts.review ?? 0}, lỗi {counts.failed ?? 0}</Tag>
      </div>
      {plan.theme && <p className="line-clamp-3 break-words text-sm text-muted">{plan.theme}</p>}
      {note && <ErrorBox msg={note} />}
      {plan.enabled && (
        <p className="text-sm">
          <b>Giờ đăng sắp tới:</b> {next_slots.slice(0, 4).map((s) => slotFmt.format(new Date(s))).join("; ")}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" icon="play" onClick={() => run.mutate()} disabled={run.isPending}>Làm thử 1 video ngay</Button>
        <Button variant="secondary" icon="pencil" onClick={onEdit}>Sửa</Button>
        <Button variant="danger" icon="trash" onClick={() => del.mutate()} disabled={del.isPending}>Xóa lịch</Button>
      </div>
    </Card>
  );
}

function PlanForm({ plan, onDone }: { plan: Plan | null; onDone: () => void }) {
  const qc = useQueryClient();
  const [v, setV] = useState<PlanInput>(() => {
    if (!plan) return BLANK;
    return {
      name: plan.name, enabled: plan.enabled, format: plan.format, target_sec: plan.target_sec, mode: plan.mode, theme: plan.theme,
      per_day: plan.per_day, start_time: plan.start_time, end_time: plan.end_time, targets: plan.targets, auto_publish: plan.auto_publish,
    };
  });
  const set = (p: Partial<PlanInput>) => setV((x) => ({ ...x, ...p }));
  const format = useFormats().find((f) => f.id === v.format);
  const save = useMutation({
    mutationFn: () => api.savePlan(plan?.id ?? null, v),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["plans"] }); onDone(); },
  });
  const minutes = ((v.target_sec ?? format?.default_sec ?? 0) * v.per_day) / 60;
  return (
    <Card className="p-5">
      <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <h2 className="text-xl font-black">{plan ? "Sửa lịch" : "Lịch mới"}</h2>

        <fieldset>
          <legend className="mb-2 font-bold">Mỗi ngày bao nhiêu video?</legend>
          <div className="flex flex-wrap items-center gap-2">
            {[1, 2, 3, 4, 6, 8].map((n) => (
              <button key={n} type="button" aria-pressed={v.per_day === n} onClick={() => set({ per_day: n })}
                className={`size-12 rounded-xl text-lg font-black tabular-nums ${v.per_day === n ? "bg-accent text-onaccent" : "bg-sunken hover:brightness-95"}`}>
                {n}
              </button>
            ))}
            <label className="flex items-center gap-2 text-sm text-muted">
              hoặc nhập
              <input type="number" min={1} max={12} required value={v.per_day || ""} onChange={(e) => set({ per_day: Number(e.target.value) })} className={`${inputCls} !w-20`} />
            </label>
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <Field label="Video đầu lúc"><input type="time" required value={v.start_time} onChange={(e) => set({ start_time: e.target.value })} className={inputCls} /></Field>
            {v.per_day > 1 && <Field label="Video cuối lúc"><input type="time" required value={v.end_time} onChange={(e) => set({ end_time: e.target.value })} className={inputCls} /></Field>}
            <p className="pb-2 text-sm text-muted">Giờ Việt Nam, các video chia đều ở giữa.</p>
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-2 font-bold">Loại video</legend>
          <FormatPicker value={v.format} onChange={(f) => set({ format: f.id, target_sec: null, targets: [f.platform] })} />
          {format && <div className="mt-3"><LengthSlider format={format} value={v.target_sec} onChange={(s) => set({ target_sec: s })} /></div>}
        </fieldset>

        <fieldset className="space-y-3">
          <legend className="mb-2 font-bold">Nội dung</legend>
          <div role="radiogroup" aria-label="Nguồn nội dung" className="grid gap-2 sm:grid-cols-3">
            {MODES.map((m) => (
              <button key={m.id} type="button" role="radio" aria-checked={v.mode === m.id} onClick={() => set({ mode: m.id })}
                className={`rounded-xl p-3 text-left ${v.mode === m.id ? "bg-accent text-onaccent" : "bg-sunken hover:brightness-95"}`}>
                <span className="block font-bold">{m.label}</span>
                <span className="block text-[13px]">{m.desc}</span>
              </button>
            ))}
          </div>
          <Field label={v.mode === "series" ? "Tên phim" : "Tên lịch"}>
            <input value={v.name} required minLength={2} maxLength={120} onChange={(e) => set({ name: e.target.value })} className={inputCls}
              placeholder={v.mode === "series" ? "Ví dụ: Thám tử Mèo Cam…" : "Ví dụ: Video hài mỗi ngày…"} />
          </Field>
          <Field label={v.mode === "series" ? "Bối cảnh và nhân vật (AI bám theo ở mọi tập)" : v.mode === "theme" ? "Chủ đề" : "Dặn thêm cho AI (không bắt buộc)"}>
            <textarea rows={v.mode === "series" ? 5 : 3} value={v.theme} onChange={(e) => set({ theme: e.target.value })} className={inputCls}
              placeholder={v.mode === "series" ? "Mèo Cam mập, đội mũ thám tử nâu, lười nhưng thông minh. Cộng sự là Chuột Bi nhút nhát. Mỗi tập phá một vụ án nhỏ trong khu phố…" : "Ví dụ: chuyện dở khóc dở cười của dân văn phòng…"} />
          </Field>
        </fieldset>

        <fieldset className="space-y-3">
          <legend className="mb-2 font-bold">Đăng bài</legend>
          <TargetPicker value={v.targets} onChange={(targets) => set({ targets })} />
          <label className="flex cursor-pointer items-start gap-3 rounded-xl bg-sunken p-3">
            <input type="checkbox" checked={v.auto_publish} onChange={(e) => set({ auto_publish: e.target.checked })} className="mt-0.5 size-5 accent-[var(--accent-strong)]" />
            <span>
              <span className="block font-bold">Tự đăng, không cần tôi duyệt</span>
              <span className="block text-[13px] text-muted">
                {v.auto_publish
                  ? "Video lên kênh ngay cả khi bạn chưa xem. Nên chạy vài ngày ở chế độ duyệt trước."
                  : "AI làm sẵn rồi gửi qua web và Telegram, bạn bấm Duyệt thì mới đăng."}
              </span>
            </span>
          </label>
          <p className="text-[13px] text-muted">
            Chế độ riêng tư hay công khai chọn ở trang <Link href="/accounts" className="font-bold text-accent-strong underline">Kênh kết nối</Link>.
          </p>
        </fieldset>

        {format?.long && <p className="text-sm font-medium">Lịch này cần dựng khoảng {Math.round(minutes)} phút video mỗi ngày. Thời gian dựng gần bằng độ dài video, máy phải bật suốt.</p>}
        {save.isError && <ErrorBox msg={(save.error as Error).message} />}
        <div className="flex gap-2">
          <Button type="submit" icon="save" disabled={save.isPending}>{plan ? "Lưu thay đổi" : v.enabled ? "Tạo và chạy lịch" : "Tạo lịch"}</Button>
          <Button variant="ghost" onClick={onDone}>Hủy</Button>
        </div>
      </form>
    </Card>
  );
}
