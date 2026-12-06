import { effectiveRoles } from "../../shell/model";
import type { components } from "../../api/schema";
import { parseRussianDate, russianDate } from "../../ui/PeriodPicker";
import { t } from "./copy";
export type Table = components["schemas"]["TableOut"];
export type Detail = components["schemas"]["TableDetail"];
export type Column = components["schemas"]["ColumnOut"];
export type Row = components["schemas"]["RowOut"];
export type View = components["schemas"]["ViewOut"];
export type Filter = components["schemas"]["Filter"];
export type Sort = components["schemas"]["Sort"];
export type Run = components["schemas"]["RunOut"];
export type Edit = { row_id: string; key: string; value: unknown };
export const tableKey = ["platform", "tables"] as const;
export const tableListKey = [...tableKey, "list"] as const;
export function photoUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}
export function choices(column: Column): string[] {
  const values = column.config?.choices;
  return Array.isArray(values)
    ? values.filter((v): v is string => typeof v === "string")
    : [];
}
const aiStorage: Record<string, string> = {
  classify: "select",
  tags: "multiselect",
  extract: "json",
  summarize: "text",
  generate: "text",
  score: "number",
  match_sku: "text",
};
/** How a column stores its value; AI columns store by their kind (T21). */
export function valueType(column: Partial<Pick<Column, "type" | "config">>) {
  if (column.type !== "ai") return column.type ?? "text";
  const kind = String(column.config?.kind ?? "custom");
  return aiStorage[kind] ?? String(column.config?.result_type ?? "text");
}
export function editable(column: Column) {
  return !["formula", "lookup"].includes(column.type ?? "text");
}
export function parseCell(column: Column, raw: unknown): unknown {
  if (raw === null || raw === "") return null;
  const text = String(raw).trim();
  const type = valueType(column);
  if (type === "money") {
    const value = text.replace(/[\s\u00a0₽]/g, "").replace(",", ".");
    if (!/^-?\d+(\.\d{1,2})?$/.test(value)) throw new Error(t.invalidMoney);
    const [whole, fraction = ""] = value.replace("-", "").split(".");
    const cents =
      (BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"))) *
      (value.startsWith("-") ? -1n : 1n);
    if (
      cents > BigInt(Number.MAX_SAFE_INTEGER) ||
      cents < BigInt(Number.MIN_SAFE_INTEGER)
    )
      throw new Error(t.invalidMoney);
    return Number(cents);
  }
  if (type === "number" || type === "percent") {
    const value = text.replace(/\s/g, "").replace(",", ".");
    if (!/^-?\d+(\.\d{1,6})?$/.test(value) || !Number.isFinite(Number(value)))
      throw new Error(t.invalidNumber);
    return value;
  }
  if (type === "date") {
    const value = parseRussianDate(text) ?? parseRussianDate(russianDate(text));
    if (!value) throw new Error(t.invalidDate);
    return value;
  }
  if (type === "checkbox") {
    if (raw === true || ["true", "да", "1"].includes(text.toLowerCase()))
      return true;
    if (raw === false || ["false", "нет", "0"].includes(text.toLowerCase()))
      return false;
    throw new Error(t.invalidChoice);
  }
  if (type === "select" || type === "multiselect") {
    const values =
      type === "multiselect"
        ? Array.isArray(raw)
          ? raw.map(String)
          : text.split(",").map((v) => v.trim())
        : [text];
    if (values.some((v) => !choices(column).includes(v)))
      throw new Error(t.invalidChoice);
    return type === "multiselect" ? values : text;
  }
  if (type === "json") return typeof raw === "string" ? JSON.parse(raw) : raw;
  return raw;
}
const providerLabels: Record<string, string> = {
  wb: "Wildberries",
  ozon: "Ozon",
  ym: "Яндекс Маркет",
  own: "Свой склад",
};
const grouped = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 6 });
export function display(
  column: Partial<Pick<Column, "type" | "key" | "config">>,
  value: unknown,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const type = column.type === "ai" ? valueType(column) : column.type;
  if (type === "money")
    return `${new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value) / 100)} ₽`;
  if (type === "date") return russianDate(String(value));
  // U22: numbers with digit groups; percents with the sign; marketplace codes by name.
  if ((type === "number" || type === "percent") && (typeof value === "number" || (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value))))
    return `${grouped.format(Number(value))}${type === "percent" ? " %" : ""}`;
  if (
    typeof value === "string" &&
    (column.key === "provider" || column.key === "marketplace" || column.key === "channel") &&
    providerLabels[value]
  )
    return providerLabels[value];
  if (typeof value === "boolean") return value ? "✓" : "—";
  if (Array.isArray(value)) return value.map(String).join(", ");
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}
export function editText(column: Column, value: unknown): string {
  if (value == null) return "";
  if (column.type === "money") return String(Number(value) / 100);
  if (column.type === "date") return russianDate(String(value));
  if (Array.isArray(value)) return value.join(", ");
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}
export function blockEdits(
  columns: Column[],
  rows: Row[],
  start: readonly [number, number],
  values: readonly (readonly unknown[])[],
): Edit[] {
  const edits: Edit[] = [];
  values.forEach((line, y) =>
    line.forEach((raw, x) => {
      const column = columns[start[0] + x],
        row = rows[start[1] + y];
      if (column && row && editable(column))
        edits.push({
          row_id: row.id,
          key: column.key,
          value: parseCell(column, raw),
        });
    }),
  );
  if (edits.length > 2000) throw new Error(t.blockLimit);
  return edits;
}
export function canWrite(
  table: Table,
  user: { id: string; roles: string[]; permissions: string[] },
) {
  return (
    table.source_kind !== "system" &&
    user.permissions.includes("tables.write") &&
    (table.owner === user.id ||
      effectiveRoles(user).includes("admin") ||
      effectiveRoles(user).some((r) => table.acl?.write?.includes(r)))
  );
}
export function canDelete(
  table: Table,
  user: { id: string; roles: string[]; effective_roles?: string[]; permissions: string[] },
) {
  const roles = effectiveRoles(user);
  return (
    table.source_kind !== "system" &&
    user.permissions.includes("tables.write") &&
    (table.owner === user.id || roles.includes("admin")) &&
    (table.binding?.target !== "product_costs" ||
      (user.permissions.includes("finance.write") &&
        roles.some((role) => ["finance", "head", "admin"].includes(role))))
  );
}
