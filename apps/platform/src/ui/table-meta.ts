import type { ColumnDef, RowData } from "@tanstack/react-table";

declare module "@tanstack/react-table" {
  // The flag also covers computed columns whose ids are dates or metric keys.
  interface ColumnMeta<TData extends RowData, TValue> {
    numeric?: boolean;
    label?: string;
    actions?: boolean;
    rowType?: TData;
    valueType?: TValue;
  }
}
const numericIds = new Set([
  "amount",
  "previous",
  "deviation",
  "change",
  "price",
  "cost",
  "stock",
  "quality",
  "revenue",
  "units",
  "margin",
  "value",
  "open_tasks",
  "overdue",
]);
export function isNumericColumn<T>(
  column: ColumnDef<T, unknown>,
  id: string,
  value?: unknown,
) {
  return (
    column.meta?.numeric ?? (numericIds.has(id) || typeof value === "number")
  );
}
