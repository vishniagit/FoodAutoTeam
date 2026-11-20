import { effectiveRoles } from "../../shell/model";
import type { components } from "../../api/schema";
import { f } from "./copy";
export type PnlMonth = components["schemas"]["PnlMonth"];
export type PnlRow = components["schemas"]["PnlRow"];
export type PnlTotal = components["schemas"]["PnlTotal"];
export type Expense = components["schemas"]["Expense"];
export type Data = Record<string, unknown>;
export function record(value: unknown): Data {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Data)
    : {};
}
export function list(value: unknown): Data[] {
  return Array.isArray(value) ? value.map(record) : [];
}
export function text(value: unknown, fallback: string = f.unknown): string {
  return typeof value === "string" || typeof value === "number"
    ? String(value)
    : fallback;
}
export function number(value: unknown): number | null {
  if (
    (typeof value !== "string" && typeof value !== "number") ||
    (typeof value === "string" && value.trim() === "")
  )
    return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}
export function monthLabel(value: string) {
  const [year, month] = value.split("-");
  return month && year
    ? new Intl.DateTimeFormat("ru-RU", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      }).format(new Date(`${year}-${month}-01T00:00:00Z`))
    : f.missing;
}
export function previousMonths(month: string, count: number) {
  const [y, m] = month.split("-").map(Number);
  return Array.from({ length: count }, (_, i) => {
    const d = new Date(Date.UTC(y, m - count + i, 1));
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
  });
}
export function moscowDate(now = new Date()) {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Moscow",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}
export function lastMonth(now = new Date()) {
  const [year, month] = moscowDate(now).slice(0, 7).split("-").map(Number);
  return new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 7);
}
export function validMonths(values: string[]) {
  return (
    values.length >= 1 &&
    values.length <= 12 &&
    new Set(values).size === values.length &&
    values.every((v) => /^(20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(v))
  );
}
export function rowState(
  row: Pick<PnlRow, "complete" | "amount" | "issues" | "manual_stale">,
) {
  if (row.complete) return { label: f.confirmed, tone: "success" as const };
  if (row.amount == null) return { label: f.missing, tone: "neutral" as const };
  if (
    row.manual_stale ||
    row.issues.some((i) => /document|verification|proof/.test(i.code))
  )
    return { label: f.documents, tone: "warning" as const };
  return { label: f.preliminary, tone: "warning" as const };
}
export function totalValue(total: PnlTotal | undefined) {
  return !total || total.known_count === 0
    ? null
    : (total.amount ?? total.draft_amount);
}
export function totalHint(total: PnlTotal) {
  return `${total.complete ? f.confirmed : f.preliminary} · ${f.filled(total.known_count, total.row_codes.length)}`;
}
export function exactAmount(value: string): string | null {
  const clean = value.trim().replace(/\s/g, "").replace(",", ".");
  return /^-?\d{1,16}(\.\d{1,2})?$/.test(clean) ? clean : null;
}
export const canEditMonth = (month: PnlMonth) =>
  month.can_write && month.status === "draft";
export function canClose(
  me: { roles: string[] },
  closing: { can_close: boolean },
) {
  return effectiveRoles(me).includes("head") && closing.can_close;
}
export function errorMessage(error: unknown) {
  return error instanceof FinanceError ? error.message : f.network;
}
export class FinanceError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function response<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const result = await request;
  if (!result.response.ok || result.data === undefined) {
    const detail = record(result.error).detail;
    throw new FinanceError(
      result.response.status,
      typeof detail === "string"
        ? detail
        : result.response.status === 403
          ? f.denied
          : result.response.status === 422
            ? f.invalid
            : f.network,
    );
  }
  return result.data;
}
export function eligibleCodes(items: Data[]) {
  return [
    ...new Set(
      items
        .filter((i) => i.state === "new" || i.state === "changed")
        .map((i) => text(i.code, ""))
        .filter(Boolean),
    ),
  ];
}
