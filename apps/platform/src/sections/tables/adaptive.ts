import type { components } from "../../api/schema";
import { display, type Column, type Row, type View } from "./model";
export type Layout = components["schemas"]["ViewLayout"];
export type Summary = components["schemas"]["TableSummary"];
export type Draft = Omit<View, "id" | "version">;
export const defaultLayout: Required<Layout> = {
  column_order: [],
  wrap_columns: [],
  row_density: "shell",
  freeze_columns: 1,
  summary: "none",
  zoom: 100,
  width_mode: "manual",
  narrow_kind: "cards",
  collapsed_groups: [],
  photo_column: null,
};
export function layoutOf(layout?: Layout): Required<Layout> {
  return { ...defaultLayout, ...layout };
}
export function viewDraft(view: View | undefined, name: string): Draft {
  return {
    name: view?.name ?? name,
    kind: view?.kind ?? "grid",
    filters: view?.filters ?? [],
    sorts: view?.sorts ?? [],
    group_by: view?.group_by ?? null,
    hidden_columns: view?.hidden_columns ?? [],
    column_widths: view?.column_widths ?? {},
    layout: layoutOf(view?.layout),
  };
}
export function orderedColumns(columns: Column[], order: string[] = []) {
  const positions = new Map(order.map((key, index) => [key, index]));
  return [...columns].sort(
    (a, b) =>
      (positions.get(a.key) ?? order.length + a.position!) -
      (positions.get(b.key) ?? order.length + b.position!),
  );
}
export function minWidth(column: Column): number {
  switch (column.type) {
    case "checkbox":
      return 64;
    case "number":
    case "percent":
      return 100;
    case "money":
    case "date":
      return 132;
    case "select":
      return 128;
    default:
      return 160;
  }
}
/** Water filling preserves type minima; when they cannot fit Glide scrolls internally. */
export function fitWidths(
  columns: Column[],
  available: number,
): Record<string, number> {
  const widths = columns.map(minWidth);
  let spare = Math.max(
    0,
    Math.floor(available) - widths.reduce((a, b) => a + b, 0),
  );
  let active = columns.map((_, index) => index);
  while (spare > 0 && active.length) {
    const share = Math.max(1, Math.floor(spare / active.length));
    for (const index of active) {
      const add = Math.min(share, 2000 - widths[index], spare);
      widths[index] += add;
      spare -= add;
    }
    active = active.filter((index) => widths[index] < 2000);
  }
  return Object.fromEntries(
    columns.map((column, index) => [column.key, widths[index]]),
  );
}
export function contentWidth(
  column: Column,
  rows: Row[],
  measure: (value: string) => number,
): number {
  return Math.min(
    600,
    Math.max(
      minWidth(column),
      Math.ceil(
        Math.max(
          measure(column.title),
          ...rows
            .slice(0, 200)
            .map((row) =>
              Math.max(
                ...display(column, row.cells[column.key])
                  .split("\n")
                  .map(measure),
              ),
            ),
        ) + 36,
      ),
    ),
  );
}
export function rowHeight(
  density: Layout["row_density"],
  shell: string,
  zoom = 100,
): number {
  const base =
    density === "compact"
      ? 32
      : density === "high"
        ? 72
        : density === "normal"
          ? 44
          : shell === "compact"
            ? 32
            : shell === "spacious"
              ? 56
              : 40;
  return Math.round((base * zoom) / 100);
}
/**
 * U22: the grid's own height. Header plus rows, at least about 8 rows' worth (or the
 * whole content when it is shorter), at most the available viewport height; beyond that
 * the grid scrolls inside. Never depends on the leftover space of the page layout.
 */
export function gridHeight({
  rows,
  rowHeight,
  headerHeight,
  available,
  minRows = 8,
  chrome = 18,
}: {
  rows: number;
  rowHeight: number;
  headerHeight: number;
  available: number;
  minRows?: number;
  chrome?: number;
}): number {
  const count = Math.max(1, rows);
  const content = headerHeight + count * rowHeight + chrome;
  const floor = headerHeight + Math.min(count, minRows) * rowHeight + chrome;
  const cap = Math.max(floor, Number.isFinite(available) ? available : 0);
  return Math.round(Math.min(content, cap));
}
/** Height left for the grid in the window: never less than 320 px, even if the page measured 0. */
export function availableGridHeight(viewport: number, top = 160): number {
  return Math.max(320, Math.round((viewport || 0) - top));
}
export function groupKey(value: unknown): string {
  if (value == null) return "null";
  if (Array.isArray(value)) return `[${value.map(groupKey).join(",")}]`;
  if (typeof value === "object")
    return `{${Object.entries(value)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => `${JSON.stringify(k)}:${groupKey(v)}`)
      .join(",")}}`;
  return JSON.stringify(value);
}
export type GridEntry =
  { row: Row } | { group: components["schemas"]["GroupSummary"] };
export function gridEntries(
  rows: Row[],
  group: string,
  summary?: Summary,
  collapsed: string[] = [],
): GridEntry[] {
  if (!group || !summary) return rows.map((row) => ({ row }));
  const grouped = new Map<string, Row[]>();
  for (const row of rows) {
    const key = groupKey(row.cells[group]);
    const values = grouped.get(key) ?? [];
    values.push(row);
    grouped.set(key, values);
  }
  const hidden = new Set(collapsed);
  return (summary.groups ?? []).flatMap((g): GridEntry[] => [
    { group: g },
    ...(hidden.has(g.key)
      ? []
      : (grouped.get(g.key) ?? []).map((row) => ({ row }))),
  ]);
}
export function preset(
  name: "compact" | "full" | "print",
  columns: Column[],
  previous: Layout,
): Partial<Draft> {
  const order = orderedColumns(columns, previous.column_order);
  return {
    hidden_columns: name === "compact" ? order.slice(6).map((c) => c.key) : [],
    layout: {
      ...layoutOf(previous),
      row_density:
        name === "compact" ? "compact" : name === "print" ? "high" : "shell",
      wrap_columns: name === "print" ? columns.map((c) => c.key) : [],
      width_mode: "fit",
      zoom: name === "print" ? 80 : 100,
      summary: name === "print" ? "sum" : previous.summary,
      freeze_columns: name === "print" ? 0 : 1,
    },
  };
}
