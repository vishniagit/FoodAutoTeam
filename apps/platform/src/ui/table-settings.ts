import type { components } from "../api/schema";
export type TableSettings = Required<components["schemas"]["TablePreferences"]>;
export type TableColumn = { id: string; label: string; required?: boolean };
export const tableDefaults = (): TableSettings => ({
  visible: {},
  order: [],
  widths: {},
  pinned: { first: true, actions: true },
  density: null,
  wrap: 1,
});
export const clampWidth = (value: number) =>
  Math.min(1200, Math.max(48, Math.round(value)));

/** Bounded, stable presentation key; matches platform_table_workbooks.group_id. */
export function tableGroupId(value: string) {
  let hash = 0xcbf29ce484222325n;
  for (const char of value)
    hash =
      ((hash ^ BigInt(char.codePointAt(0)!)) * 0x100000001b3n) &
      0xffffffffffffffffn;
  return hash.toString(16).padStart(16, "0");
}
export function resolveTableSettings(
  columns: TableColumn[],
  stored?: TableSettings,
  defaultVisible?: string[],
) {
  const ids = columns.map((c) => c.id);
  const defaults = tableDefaults();
  // A saved boolean map distinguishes a newly added column from an intentionally hidden one.
  const visible = Object.fromEntries(
    columns.map((c) => [
      c.id,
      c.required ||
        (stored
          ? stored.visible?.[c.id] !== false
          : !defaultVisible || defaultVisible.includes(c.id)),
    ]),
  );
  const order = [
    ...new Set([
      ...(stored?.order ?? []).filter((id) => ids.includes(id)),
      ...ids,
    ]),
  ];
  if (!Object.values(visible).some(Boolean) && ids.length)
    visible[ids[0]] = true;
  return {
    ...defaults,
    ...stored,
    visible,
    order,
    pinned: { ...defaults.pinned, ...stored?.pinned },
    widths: Object.fromEntries(
      Object.entries(stored?.widths ?? {})
        .filter(([id, width]) => ids.includes(id) && Number.isFinite(width))
        .map(([id, width]) => [id, clampWidth(width)]),
    ),
  };
}
export function moveColumn(order: string[], id: string, delta: number) {
  const index = order.indexOf(id),
    target = Math.min(order.length - 1, Math.max(0, index + delta));
  const next = [...order];
  if (index < 0) return next;
  next.splice(index, 1);
  next.splice(target, 0, id);
  return next;
}
export function tableCsv(headers: string[], rows: unknown[][]) {
  const escape = (value: unknown) =>
    `"${String(value ?? "")
      .replace(/^[=+@-]/, "'$&")
      .replaceAll('"', '""')}"`;
  return (
    "\uFEFF" +
    [headers, ...rows].map((row) => row.map(escape).join(";")).join("\r\n")
  );
}
