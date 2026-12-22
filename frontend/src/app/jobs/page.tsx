"use client";

import { useQuery } from "@tanstack/react-query";
import { api, fmtTime, type Job } from "@/lib/api";

const STATUS: Record<Job["status"], { label: string; cls: string }> = {
  queued: { label: "Đang chờ", cls: "bg-amber-50 text-amber-700 ring-amber-200" },
  running: { label: "Đang chạy", cls: "bg-blue-50 text-blue-700 ring-blue-200" },
  done: { label: "Xong", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  failed: { label: "Lỗi", cls: "bg-red-50 text-red-700 ring-red-200" },
};

export default function JobsPage() {
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: api.jobs, refetchInterval: 3_000 });

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold">Jobs</h1>
        <p className="text-sm text-zinc-500">
          Việc chạy nền do worker xử lý. Nếu job đứng ở &quot;Đang chờ&quot;, kiểm tra worker đã được bật chưa.
        </p>
      </header>

      {jobs.isError && (
        <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
          {(jobs.error as Error).message}
        </p>
      )}

      <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-zinc-50 text-left text-xs uppercase text-zinc-500">
            <tr>
              <th className="px-4 py-2">ID</th>
              <th className="px-4 py-2">Loại</th>
              <th className="px-4 py-2">Trạng thái</th>
              <th className="px-4 py-2">Kết quả</th>
              <th className="px-4 py-2">Tạo lúc</th>
              <th className="px-4 py-2">Xong lúc</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {(jobs.data ?? []).map((j) => (
              <tr key={j.id} className="align-top">
                <td className="px-4 py-2.5 tabular-nums text-zinc-500">#{j.id}</td>
                <td className="px-4 py-2.5">
                  {j.type}
                  {j.payload?.scheduled ? <span className="ml-1 text-xs text-zinc-400">(định kỳ)</span> : null}
                </td>
                <td className="px-4 py-2.5">
                  <span className={`rounded px-1.5 py-0.5 text-xs ring-1 ${STATUS[j.status].cls}`}>
                    {STATUS[j.status].label}
                  </span>
                </td>
                <td className="px-4 py-2.5">
                  {j.result &&
                    Object.entries(j.result).map(([src, r]) => (
                      <p key={src} className={r.ok ? "text-zinc-700" : "text-red-700"}>
                        {src}: {r.ok ? `${r.count} mục` : r.error}
                      </p>
                    ))}
                  {!j.result && j.error && <p className="text-red-700">{j.error}</p>}
                </td>
                <td className="px-4 py-2.5 text-zinc-500">{fmtTime(j.created_at)}</td>
                <td className="px-4 py-2.5 text-zinc-500">{fmtTime(j.finished_at)}</td>
              </tr>
            ))}
            {jobs.data?.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-zinc-500">
                  Chưa có job nào.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
