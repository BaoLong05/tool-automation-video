"use client";

import { createContext, useCallback, useContext, useRef, useState } from "react";
import Icon from "./Icon";

interface ToastData {
  id: number;
  text: string;
  tone: "ok" | "error";
  action?: { label: string; run: () => void };
}
type Show = (t: Omit<ToastData, "id" | "tone"> & { tone?: "ok" | "error" }) => void;
const Ctx = createContext<Show>(() => {});
export const useToast = () => useContext(Ctx);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastData[]>([]);
  const next = useRef(1);
  const close = useCallback((id: number) => setItems((l) => l.filter((t) => t.id !== id)), []);
  const show = useCallback<Show>(
    (t) => {
      const id = next.current++;
      setItems((l) => [...l.slice(-2), { tone: "ok", ...t, id }]);
      setTimeout(() => close(id), t.action || t.tone === "error" ? 9000 : 5000);
    },
    [close],
  );
  return (
    <Ctx.Provider value={show}>
      {children}
      <div aria-live="polite" className="fixed inset-x-4 bottom-4 z-50 flex flex-col items-center gap-2 sm:left-auto sm:right-6 sm:items-end">
        {items.map((t) => (
          <div
            key={t.id}
            className={`flex max-w-md items-center gap-3 rounded-xl px-4 py-3 text-sm shadow-xl ${
              t.tone === "error" ? "bg-[#a3182c] text-white" : "bg-[#2b2d42] text-white ring-1 ring-white/15"
            }`}
          >
            <span className="min-w-0 break-words">{t.text}</span>
            {t.action && (
              <button
                className="shrink-0 rounded-md bg-white/15 px-2.5 py-1 font-bold hover:bg-white/25"
                onClick={() => {
                  t.action?.run();
                  close(t.id);
                }}
              >
                {t.action.label}
              </button>
            )}
            <button aria-label="Đóng thông báo" className="shrink-0 opacity-70 hover:opacity-100" onClick={() => close(t.id)}>
              <Icon name="x" size={16} />
            </button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
