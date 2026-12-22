import type { DndContextProps } from "@dnd-kit/core";

/** Vietnamese screen-reader text for dnd-kit (its built-in text is English). */
export const viAccessibility: NonNullable<DndContextProps["accessibility"]> = {
  screenReaderInstructions: {
    draggable: "Nhấn phím cách để nhấc lên, dùng phím mũi tên để di chuyển, nhấn phím cách lần nữa để thả, Esc để hủy.",
  },
  announcements: {
    onDragStart: () => "Đã nhấc lên.",
    onDragOver: ({ over }) => (over ? "Đang ở vị trí mới." : "Ngoài vùng thả."),
    onDragEnd: ({ over }) => (over ? "Đã thả." : "Đã hủy."),
    onDragCancel: () => "Đã hủy kéo.",
  },
};
