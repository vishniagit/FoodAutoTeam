import type { components } from "../../api/schema";
import { t } from "./copy";
export type Item = components["schemas"]["NewProductItem"];
export type Detail = components["schemas"]["NewProductDetail"];
export type Row = Record<string, unknown>;
export const record = (v: unknown): Row =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Row) : {};
export const rows = (v: unknown): Row[] =>
  Array.isArray(v) ? v.map(record) : [];
export const str = (v: unknown, fallback = t.missing): string =>
  v == null || v === "" ? fallback : String(v);
export const num = (v: unknown): number => Number(v ?? 0);
export const status = (v: unknown): string =>
  t.statuses[str(v)] ?? t.stages[str(v)] ?? str(v);
export const factoryPath = (sku: string): string =>
  `/factory?sku=${encodeURIComponent(sku)}`;
export function group<T extends { key: string }>(items: Item[], stages: T[]) {
  return stages.map((s) => ({
    ...s,
    items: items.filter((i) => i.stage === s.key),
  }));
}
export const dateValue = (v: unknown): string =>
  v ? new Intl.DateTimeFormat("ru-RU").format(new Date(String(v))) : t.missing;
export function safeLink(v: unknown): string | undefined {
  try {
    const u = new URL(String(v));
    return u.protocol === "https:" && !u.username && !u.password
      ? u.href
      : undefined;
  } catch {
    return undefined;
  }
}
