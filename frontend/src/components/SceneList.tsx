"use client";

import { useState } from "react";
import { closestCenter, DndContext, KeyboardSensor, MouseSensor, TouchSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { MOODS, type Scene } from "@/lib/api";
import { Button, inputCls } from "./ui";
import Icon from "./Icon";
import Mascot from "./Mascot";
import { viAccessibility } from "@/lib/dnd";

const MOOD_LABEL: Record<string, string> = {
  happy: "Vui", relaxed: "Thư giãn", shocked: "Sốc", bored: "Chán", worried: "Lo lắng", wired: "Phê cà phê", proud: "Tự hào", shrug: "Bó tay",
  angry: "Tức giận", sad: "Buồn", cry: "Khóc", love: "Yêu", evil: "Gian xảo", laugh: "Cười lớn",
};
/** The parts of the stage directions worth changing by hand. */
const STAGING: { key: "location" | "light" | "camera"; label: string; options: Record<string, string> }[] = [
  {
    key: "location", label: "Bối cảnh",
    options: {
      office: "Văn phòng", street: "Đường phố", rooftop: "Sân thượng", bedroom: "Phòng ngủ", living_room: "Phòng khách", restaurant: "Quán ăn",
      classroom: "Lớp học", hospital: "Bệnh viện", palace: "Cung điện", stage: "Sân khấu", forest: "Rừng", cyber: "Thế giới số", shop: "Cửa hàng", void: "Nền trừu tượng",
    },
  },
  {
    key: "light", label: "Ánh sáng",
    options: { day: "Ban ngày", sunset: "Hoàng hôn", night: "Đêm", danger: "Đỏ nguy hiểm", cold: "Xanh lạnh", dream: "Mơ màng", neon: "Neon", dark: "Tối" },
  },
  {
    key: "camera", label: "Máy quay",
    options: {
      push_in: "Tiến lại gần", pull_out: "Lùi ra xa", pan_left: "Lia trái", pan_right: "Lia phải", tilt_up: "Ngước lên",
      crash_zoom: "Zoom giật", dutch: "Nghiêng máy", handheld: "Cầm tay rung", static: "Đứng yên",
    },
  },
];
const MIN = 3;
const MAX = 200;

/** Scene cards: drag the handle (or focus it, press Space, then the arrow keys) to change the order. */
export default function SceneList({ scenes, onChange, readOnly }: { scenes: Scene[]; onChange: (s: Scene[]) => void; readOnly: boolean }) {
  // Stable ids per card, kept beside the data so a card keeps its identity while it moves.
  const [ids, setIds] = useState(() => scenes.map((_, i) => i + 1));
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 4 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 8 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const commit = (nextIds: number[], next: Scene[]) => {
    setIds(nextIds);
    onChange(next.map((s, i) => ({ ...s, n: i + 1 })));
  };
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const a = ids.indexOf(active.id as number);
    const b = ids.indexOf(over.id as number);
    commit(arrayMove(ids, a, b), arrayMove(scenes, a, b));
  };
  return (
    <div className="space-y-3">
      <DndContext id="scenes" accessibility={viAccessibility} sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={ids} strategy={verticalListSortingStrategy}>
          <ol className="space-y-3">
            {scenes.map((s, i) => (
              <SceneCard
                key={ids[i]}
                id={ids[i]}
                index={i}
                scene={s}
                readOnly={readOnly}
                onPatch={(p) => onChange(scenes.map((x, k) => (k === i ? { ...x, ...p } : x)))}
                onRemove={scenes.length > MIN ? () => commit(ids.filter((_, k) => k !== i), scenes.filter((_, k) => k !== i)) : undefined}
              />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
      {!readOnly && scenes.length < MAX && (
        <Button
          variant="secondary"
          icon="plus"
          className="w-full"
          onClick={() =>
            commit(
              [...ids, Math.max(0, ...ids) + 1],
              [...scenes, { n: 0, narration: "", visual_prompt: "round orange cartoon mascot, simple background", visual_kind: "image", on_screen_text: "", mood: "happy" }],
            )
          }
        >
          Thêm cảnh
        </Button>
      )}
    </div>
  );
}

/** The scene's feeling is also what its first actor plays. */
function withMood(s: Scene, mood: string): Partial<Scene> {
  if (!s.stage?.actors.length) return { mood };
  const [first, ...rest] = s.stage.actors;
  return { mood, stage: { ...s.stage, actors: [{ ...first, mood }, ...rest] } };
}

function SceneCard({ id, index, scene: s, readOnly, onPatch, onRemove }: {
  id: number; index: number; scene: Scene; readOnly: boolean; onPatch: (p: Partial<Scene>) => void; onRemove?: () => void;
}) {
  const { setNodeRef, setActivatorNodeRef, attributes, listeners, transform, transition, isDragging } = useSortable({ id, disabled: readOnly });
  return (
    <li
      ref={setNodeRef}
      data-scene={index + 1}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      className={`flex gap-3 rounded-xl bg-sunken p-3 ${isDragging ? "relative z-10 shadow-2xl ring-3 ring-accent-strong" : ""}`}
    >
      <div className="flex w-14 shrink-0 flex-col items-center gap-1">
        {!readOnly && (
          <button
            type="button"
            ref={setActivatorNodeRef}
            {...attributes}
            {...listeners}
            aria-label={`Kéo để đổi thứ tự cảnh ${index + 1}`}
            className="cursor-grab touch-none rounded-lg p-1.5 text-muted hover:bg-surface hover:text-ink active:cursor-grabbing"
          >
            <Icon name="grip" size={20} />
          </button>
        )}
        <Mascot mood={s.mood} size={52} />
        <span className="text-xs font-bold tabular-nums">Cảnh {index + 1}</span>
      </div>
      <fieldset disabled={readOnly} className="grid min-w-0 flex-1 gap-2 md:grid-cols-[1fr_190px]">
        <textarea aria-label={`Lời đọc cảnh ${index + 1}`} value={s.narration} rows={3} placeholder="Lời đọc của cảnh…" onChange={(e) => onPatch({ narration: e.target.value })} className={inputCls} />
        <div className="space-y-2">
          <input aria-label={`Chữ trên màn hình cảnh ${index + 1}`} value={s.on_screen_text ?? ""} placeholder="Chữ trên màn hình…" onChange={(e) => onPatch({ on_screen_text: e.target.value })} className={`${inputCls} font-bold`} />
          <select aria-label={`Cảm xúc cảnh ${index + 1}`} value={s.mood} onChange={(e) => onPatch(withMood(s, e.target.value))} className={inputCls}>
            {MOODS.map((m) => (
              <option key={m} value={m}>{MOOD_LABEL[m]}</option>
            ))}
          </select>
        </div>
        {s.stage && (
          <div className="grid gap-2 sm:grid-cols-3 md:col-span-2">
            {STAGING.map(({ key, label, options }) => (
              <label key={key} className="text-[13px] text-muted">
                {label}
                <select value={s.stage?.[key]} onChange={(e) => s.stage && onPatch({ stage: { ...s.stage, [key]: e.target.value } })} className={`${inputCls} mt-1`}>
                  {Object.entries(options).map(([v, name]) => (
                    <option key={v} value={v}>{name}</option>
                  ))}
                </select>
              </label>
            ))}
          </div>
        )}
        <details className="text-[13px] text-muted md:col-span-2">
          <summary>Mô tả hình cho AI vẽ (tiếng Anh)</summary>
          <input aria-label={`Mô tả hình cảnh ${index + 1}`} value={s.visual_prompt} onChange={(e) => onPatch({ visual_prompt: e.target.value })} className={`${inputCls} mt-1.5`} />
        </details>
      </fieldset>
      {!readOnly && onRemove && (
        <button type="button" onClick={onRemove} aria-label={`Xóa cảnh ${index + 1}`} className="self-start rounded-lg p-1.5 text-muted hover:bg-surface hover:text-ink">
          <Icon name="trash" size={17} />
        </button>
      )}
    </li>
  );
}
