import type { BlockPrefs } from "../../experience/model";
import type { Widget } from "./model";
export const widgetId = (index: number) => `widget:${index}`;
const widthKind = (width: number): BlockPrefs["width"] =>
  width >= 10 ? "full" : width >= 6 ? "half" : "third";
const widths = { full: 12, large: 8, half: 6, third: 4 } as const;
export function widgetsToLayout(widgets: Widget[]): BlockPrefs[] {
  return widgets
    .map((widget, index) => ({
      id: widgetId(index),
      width: widthKind(widget.width ?? 6),
      hidden: false,
      collapsed: false,
    }))
    .sort((a, b) => {
      const left = widgets[Number(a.id.split(":")[1])],
        right = widgets[Number(b.id.split(":")[1])];
      return (left.y ?? 0) - (right.y ?? 0) || (left.x ?? 0) - (right.x ?? 0);
    });
}
export function layoutColumns(
  widgets: Widget[],
  blocks: BlockPrefs[],
): Record<string, number> {
  return Object.fromEntries(
    blocks.map((block) => {
      const original = widgets[Number(block.id.split(":")[1])]?.width ?? 6;
      return [
        block.id,
        widthKind(original) === block.width
          ? original
          : widths[block.width ?? "full"],
      ];
    }),
  );
}
/** Shelf placement matches ScreenLayout's flowing 12-column grid, without overlaps. */
export function layoutToWidgets(
  widgets: Widget[],
  blocks: BlockPrefs[],
): Widget[] {
  const columns = layoutColumns(widgets, blocks);
  let x = 0,
    y = 0,
    height = 0;
  return blocks.flatMap((block) => {
    const widget = widgets[Number(block.id.split(":")[1])];
    if (!widget) return [];
    const width = columns[block.id];
    if (x + width > 12) {
      x = 0;
      y += height;
      height = 0;
    }
    const next = { ...widget, width, x, y, height: widget.height ?? 4 };
    x += width;
    height = Math.max(height, next.height);
    return [next];
  });
}
