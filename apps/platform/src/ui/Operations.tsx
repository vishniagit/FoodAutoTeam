import { AnimatedNumber } from "./AnimatedNumber";
import type { ReactNode } from "react";
import { ApiError } from "../shell/model";
import { p12 as t } from "../i18n/p12";
import { date, money } from "../lib/format";
import { Badge, Button, EmptyState, Skeleton } from "./primitives";
export type Row = Record<string, unknown>;
export const record = (v: unknown): Row =>
  v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Row) : {};
export const rows = (v: unknown): Row[] =>
  Array.isArray(v) ? v.map(record) : [];
export const text = (v: unknown, fallback: string = t.unknown): string =>
  typeof v === "string" || typeof v === "number" ? String(v) : fallback;
export function numeric(v: unknown): number | null {
  if (
    (typeof v !== "number" && typeof v !== "string") ||
    (typeof v === "string" && !v.trim())
  )
    return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
export function failure(error: unknown) {
  return error instanceof ApiError
    ? error.status === 403
      ? t.denied
      : error.status === 409
        ? t.conflict
        : error.status === 422 || error.status === 400
          ? t.invalid
          : t.failed
    : t.offline;
}
export function Failure({ error }: { error: unknown }) {
  return error ? <p role="alert">{failure(error)}</p> : null;
}
export function State({
  query,
}: {
  query: { isPending: boolean; error: unknown; refetch: () => unknown };
}) {
  return query.isPending ? (
    <Skeleton rows={5} />
  ) : query.error ? (
    <EmptyState
      title={t.failed}
      reason={failure(query.error)}
      action={<Button onClick={() => void query.refetch()}>{t.refresh}</Button>}
    />
  ) : null;
}
export function Missing({ reason }: { reason?: unknown }) {
  const hint = `${t.missing}: ${text(reason, t.missingReason)}`;
  return (
    <span className="muted" title={hint} aria-label={hint}>
      {t.unknown}
    </span>
  );
}
export function Value({
  value,
  currency = false,
  reason,
}: {
  value: unknown;
  currency?: boolean;
  reason?: unknown;
}) {
  const n = numeric(value);
  return n === null ? (
    <Missing reason={reason} />
  ) : (
    <span className="money">
      <AnimatedNumber scope="kpi" value={n} format={v => currency ? money(v) : new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2}).format(v)}/>
    </span>
  );
}
export function DateValue({
  value,
  time = false,
}: {
  value: unknown;
  time?: boolean;
}) {
  const v = text(value, "");
  return v && Number.isFinite(Date.parse(v)) ? (
    <time
      dateTime={v}
      title={new Date(v).toLocaleString("ru-RU", { timeZone: "UTC" })}
    >
      {time
        ? new Date(v).toLocaleString("ru-RU", {
            timeZone: "UTC",
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
          })
        : date(v)}
    </time>
  ) : (
    <Missing />
  );
}
export function Status({ value }: { value: unknown }) {
  const key = text(value, "");
  return (
    <Badge
      tone={
        ["ok", "done", "succeeded", "active"].includes(key)
          ? "success"
          : ["error", "failed", "expired", "out", "deficit"].includes(key)
            ? "danger"
            : ["stale", "ship"].includes(key)
              ? "serious"
              : "neutral"
      }
    >
      {(t.states[key as keyof typeof t.states] ?? key) || t.unknown}
    </Badge>
  );
}
export function Table({
  label,
  headings,
  children,
}: {
  label: string;
  headings: string[];
  children: ReactNode;
}) {
  return (
    <div className="table-scroll p12-table" tabIndex={0} aria-label={label}>
      <table>
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {headings.map((h, i) => (
              <th key={i} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
