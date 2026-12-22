"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { API_URL, api, type Account, type Platform, type SettingsView } from "@/lib/api";
import { btnCls, Button, Card, ErrorBox, Field, inputCls, OfflineBox, PageHeader, Tag } from "@/components/ui";
import SettingInput from "@/components/SettingInput";
import { useToast } from "@/components/Toast";

const CALLBACK = (p: Platform) => `${API_URL}/api/oauth/${p}/callback`;
const Code = ({ children }: { children: string }) => <code translate="no" className="break-all rounded bg-sunken px-1.5 py-0.5 text-[13px]">{children}</code>;
const Ext = ({ href, children }: { href: string; children: string }) => (
  <a href={href} target="_blank" rel="noreferrer" className="font-bold text-accent-strong underline">{children}</a>
);

const GUIDE: Record<Platform, React.ReactNode[]> = {
  youtube: [
    <>Vào <Ext href="https://console.cloud.google.com/apis/library/youtube.googleapis.com">Google Cloud</Ext>, chọn dự án bạn đã dùng để lấy YouTube API key và bật YouTube Data API v3.</>,
    <>Ở mục Google Auth Platform, tạo màn hình đồng ý loại External, rồi bấm Publish app. Nếu để ở chế độ Testing, kết nối sẽ hết hạn sau 7 ngày.</>,
    <>Tạo OAuth client loại Web application, thêm redirect URI: <Code>{CALLBACK("youtube")}</Code></>,
    <>Dán Client ID và Client secret vào đây, Lưu, rồi Kết nối. Google sẽ cảnh báo ứng dụng chưa xác minh, vì đó là ứng dụng của chính bạn: chọn Nâng cao để tiếp tục.</>,
  ],
  facebook: [
    <>Vào <Ext href="https://developers.facebook.com/apps">Meta for Developers</Ext>, tạo một app loại Business. Dán App ID và App secret vào đây rồi Lưu.</>,
    <>Mở <Ext href="https://developers.facebook.com/tools/explorer">Graph API Explorer</Ext>, chọn app đó, thêm quyền <Code>pages_show_list</Code>, <Code>pages_read_engagement</Code>, <Code>pages_manage_posts</Code>, bấm Generate Access Token và chọn Page của bạn.</>,
    <>Dán token vào ô bên dưới và bấm Kết nối. Phần mềm tự đổi thành token dài hạn của Page.</>,
    <>Chuyển app sang chế độ Live để người khác xem được bài đăng.</>,
  ],
  tiktok: [
    <>Vào <Ext href="https://developers.tiktok.com/apps">TikTok for Developers</Ext>, tạo app, thêm Login Kit (nền tảng Desktop) và Content Posting API.</>,
    <>Thêm redirect URI: <Code>{CALLBACK("tiktok")}</Code>, và các quyền <Code>user.info.basic</Code>, <Code>video.upload</Code>.</>,
    <>Dán Client key và Client secret vào đây, Lưu, rồi Kết nối.</>,
  ],
};
const LIMIT: Record<Platform, string> = {
  youtube: "Mặc định đăng ở chế độ riêng tư. Khi đã kiểm tra ổn, đổi ô Chế độ hiển thị sang Công khai.",
  facebook: "Chỉ đăng được lên Page, không đăng được lên trang cá nhân. Tối đa 30 Reels mỗi 24 giờ.",
  tiktok: "TikTok chưa cho app mới tự đăng công khai. Cách bản nháp: video vào app TikTok trên điện thoại, bạn bấm Đăng (tối đa 5 bản nháp chờ trong 24 giờ).",
};

export default function AccountsPage() {
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts, refetchOnWindowFocus: true });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  if (accounts.isError || settings.isError) return <OfflineBox />;
  return (
    <div className="max-w-5xl space-y-6">
      <PageHeader title="Kênh kết nối" desc="Kết nối kênh của bạn để phần mềm đăng video thay bạn. Quyền truy cập chỉ lưu trên máy này." />
      {accounts.data && settings.data
        ? accounts.data.map((a) => <Channel key={a.platform} account={a} settings={settings.data} />)
        : <p className="text-sm text-muted">Đang tải…</p>}
    </div>
  );
}

function Channel({ account: a, settings }: { account: Account; settings: SettingsView }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [edits, setEdits] = useState<Record<string, unknown>>({});
  const fields = settings.fields.filter((f) => f.group === a.platform);
  const dirty = Object.keys(edits).length > 0;
  const hasKeys = fields.filter((f) => !f.options).every((f) => (f.type === "secret" ? f.is_set : f.value));
  const save = useMutation({
    mutationFn: () => api.saveSettings(edits),
    onSuccess: (r) => { qc.setQueryData(["settings"], r); setEdits({}); toast({ text: "Đã lưu." }); },
    onError: (e) => toast({ text: (e as Error).message, tone: "error" }),
  });
  const off = useMutation({
    mutationFn: () => api.disconnect(a.platform),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["accounts"] }); toast({ text: `Đã ngắt kết nối ${a.label}.` }); },
  });
  return (
    <Card className="space-y-4 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-xl font-black">{a.label}</h2>
          <Tag stage={a.connected ? "--s-done" : "--s-off"}>{a.connected ? `Đã kết nối: ${a.name}` : "Chưa kết nối"}</Tag>
        </div>
        {a.connected && <Button variant="danger" onClick={() => off.mutate()} disabled={off.isPending}>Ngắt kết nối</Button>}
      </div>
      <p className="text-sm text-muted">{LIMIT[a.platform]}</p>
      <details open={!a.connected} className="text-sm">
        <summary className="font-bold">Cách lấy mã kết nối</summary>
        <ol className="mt-2 list-decimal space-y-1.5 pl-5">{GUIDE[a.platform].map((g, i) => <li key={i}>{g}</li>)}</ol>
      </details>
      <div className="grid gap-4 md:grid-cols-2">
        {fields.map((f) => (
          <SettingInput key={f.key} field={f} value={f.key in edits ? edits[f.key] : f.value} edited={f.key in edits} onChange={(v) => setEdits((e) => ({ ...e, [f.key]: v }))} />
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant={dirty ? "primary" : "secondary"} icon="save" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>Lưu</Button>
        {a.platform !== "facebook" &&
          (hasKeys && !dirty ? (
            <a href={`${API_URL}/api/oauth/${a.platform}/start`} className={btnCls(a.connected ? "secondary" : "primary")}>{a.connected ? "Kết nối lại" : `Kết nối ${a.label}`}</a>
          ) : (
            <span className="text-sm text-muted">Nhập đủ mã và Lưu để hiện nút Kết nối.</span>
          ))}
      </div>
      {a.platform === "facebook" && <FacebookForm ready={hasKeys && !dirty} />}
    </Card>
  );
}

function FacebookForm({ ready }: { ready: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [token, setToken] = useState("");
  const [pages, setPages] = useState<{ id: string; name: string }[]>([]);
  const go = useMutation({
    mutationFn: (page?: string) => api.connectFacebook(token, page),
    onSuccess: (r) => {
      setPages(r.pages ?? []);
      if (r.connected) {
        setToken("");
        toast({ text: `Đã kết nối Page ${r.connected}.` });
        qc.invalidateQueries({ queryKey: ["accounts"] });
      }
    },
  });
  return (
    <div className="space-y-3 rounded-xl bg-sunken p-3">
      <Field label="Token từ Graph API Explorer">
        <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="EAAB…" className={inputCls} />
      </Field>
      <Button onClick={() => go.mutate(undefined)} disabled={!ready || token.length < 20 || go.isPending}>Kết nối Facebook</Button>
      {pages.length > 0 && (
        <div className="space-y-2">
          <p className="text-sm font-bold">Chọn Page để đăng:</p>
          <div className="flex flex-wrap gap-2">{pages.map((p) => <Button key={p.id} variant="secondary" onClick={() => go.mutate(p.id)}>{p.name}</Button>)}</div>
        </div>
      )}
      {go.isError && <ErrorBox msg={(go.error as Error).message} />}
    </div>
  );
}
