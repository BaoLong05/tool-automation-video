"use client";

import { COLORS, useTheme, type Mode } from "@/lib/theme";
import Icon, { type IconName } from "./Icon";
import Mascot from "./Mascot";

const MODES: { id: Mode; label: string; icon: IconName }[] = [
  { id: "light", label: "Sáng", icon: "sun" },
  { id: "dark", label: "Tối", icon: "moon" },
  { id: "system", label: "Theo máy", icon: "monitor" },
];

export default function ThemePicker() {
  const { mode, color, setMode, setColor } = useTheme();
  return (
    <div className="space-y-2">
      <div role="radiogroup" aria-label="Chế độ sáng tối" className="grid grid-cols-3 rounded-xl bg-sunken p-1">
        {MODES.map((m) => (
          <button
            key={m.id}
            role="radio"
            aria-checked={mode === m.id}
            aria-label={m.label}
            title={m.label}
            onClick={() => setMode(m.id)}
            className={`flex justify-center rounded-lg py-1.5 ${mode === m.id ? "bg-surface text-ink" : "text-muted hover:text-ink"}`}
          >
            <Icon name={m.icon} size={17} />
          </button>
        ))}
      </div>
      <div role="radiogroup" aria-label="Bộ màu" className="grid grid-cols-6 gap-0.5">
        {COLORS.map((c) => (
          <button
            key={c.id}
            role="radio"
            aria-checked={color === c.id}
            aria-label={c.label}
            title={c.label}
            onClick={() => setColor(c.id)}
            className={`flex justify-center rounded-lg px-0.5 py-1.5 ${color === c.id ? "bg-sunken ring-2 ring-accent-strong" : "hover:bg-sunken"}`}
          >
            <Mascot size={26} color={c.hex} mood={color === c.id ? "proud" : "happy"} />
          </button>
        ))}
      </div>
    </div>
  );
}
