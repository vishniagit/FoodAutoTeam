import { effectiveRoles } from "../../shell/model";
import type { components } from "../../api/schema";
import { russianDate } from "../../ui/PeriodPicker";
import { r } from "./copy";
import { rulePeriod } from "./period-model";
export type Query = components["schemas"]["Query"];
export type Result = components["schemas"]["QueryResult"];
export type Catalog = components["schemas"]["Catalog"];
export type Document =
  components["schemas"]["apps__api__report_schemas__Document"];
export type Metric = components["schemas"]["MetricValue"];
export type Widget = components["schemas"]["Widget"];
export type Kind = components["schemas"]["ReportCreate"]["kind"];
export const reportKey = ["platform", "reports"] as const;
export function lastFullMonth(now = new Date()): Query["period"] {
  const month = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(now);
  const year = Number(month.find((p) => p.type === "year")!.value),
    index = Number(month.find((p) => p.type === "month")!.value) - 1;
  return {
    since: new Date(Date.UTC(year, index - 1, 1)).toISOString().slice(0, 10),
    until: new Date(Date.UTC(year, index, 0)).toISOString().slice(0, 10),
  };
}
export const defaultQuery: Query = {
  source: "system",
  metrics: ["revenue"],
  dimensions: ["month", "provider"],
  period: rulePeriod("last_30_days"),
  compare: null,
  limit: 1000,
  filters: {},
};
export function period(value: string, now = new Date()): Query["period"] {
  if (value.includes(":")) {
    const [since, until] = value.split(":");
    return { since, until };
  }
  if (/^\d+d$/.test(value)) {
    const until = new Date(now);
    until.setUTCDate(until.getUTCDate() - 1);
    const since = new Date(until);
    since.setUTCDate(since.getUTCDate() - Number(value.slice(0, -1)) + 1);
    return {
      since: since.toISOString().slice(0, 10),
      until: until.toISOString().slice(0, 10),
    };
  }
  const [year, month] = value.split("-").map(Number);
  return {
    since: `${value}-01`,
    until: new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10),
  };
}
export function numeric(value?: Metric): number | null {
  if (!value?.complete || value.value == null || value.value.trim() === "")
    return null;
  const n = Number(value.value);
  return Number.isFinite(n) ? n : null;
}
export function number(value?: string | null) {
  return value == null || !Number.isFinite(Number(value))
    ? "—"
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
        Number(value),
      );
}
export function label(key: string, value: unknown, skuNames?: Record<string, string>) {
  if (value == null) return "—";
  const text = String(value);
  if (key === "sku" || key === "sku_id") return skuNames?.[text] ?? text;
  if (key === "provider")
    return r.providers[text as keyof typeof r.providers] ?? text;
  if (key === "month" && /^\d{4}-\d{2}/.test(text))
    return `${text.slice(5, 7)}.${text.slice(0, 4)}`;
  if (["day", "week"].includes(key)) return russianDate(text) || text;
  return text;
}
export function chartData(data: Pick<Result, "rows" | "sku_names">, key: string) {
  const time = ["day", "week", "month"].find((key) =>
    data.rows.some((row) => key in row.dimensions),
  );
  const providers = ["wb", "ozon", "ym"].filter((p) =>
    data.rows.some((row) => row.dimensions.provider === p),
  );
  const keys = Object.keys(data.rows[0]?.dimensions ?? {});
  const hasPrevious = data.rows.some((row) => !!row.previous);
  const previousCells = new Map(
    data.rows.map((row) => [
      `${row.dimensions[time!]}:${row.dimensions.provider}`,
      numeric((row as Result["rows"][number]).previous?.[key]),
    ]),
  );
  // Series by marketplace are safe only when no further dimension would collapse rows.
  if (time && providers.length && keys.length === 2) {
    const times = [
      ...new Set(data.rows.map((row) => String(row.dimensions[time]))),
    ].sort();
    const cells = new Map(
      data.rows.map((row) => [
        `${row.dimensions[time]}:${row.dimensions.provider}`,
        numeric(row.metrics[key]),
      ]),
    );
    return {
      labels: times.map((v) => label(time, v)),
      dates: times,
      pointIds: times,
      values: times.map(() => null as number | null),
      series: providers.map((id) => ({
        id,
        label: r.providers[id as keyof typeof r.providers],
        values: times.map((day) => cells.get(`${day}:${id}`) ?? null),
        ...(hasPrevious
          ? {
              previousValues: times.map(
                (day) => previousCells.get(`${day}:${id}`) ?? null,
              ),
            }
          : {}),
      })),
    };
  }
  return {
    labels: data.rows.map(
      (row) =>
        Object.entries(row.dimensions)
          .map(([key, value]) => label(key, value, data.sku_names))
          .join(" · ") || r.total,
    ),
    pointIds: data.rows.map((row) => JSON.stringify(row.dimensions)),
    values: data.rows.map((row) => numeric(row.metrics[key])),
    previousValues: data.rows.map((row) =>
      numeric((row as Result["rows"][number]).previous?.[key]),
    ),
    categoryIds:
      keys.length === 1 && keys[0] === "provider"
        ? data.rows.map((row) => String(row.dimensions.provider))
        : undefined,
  };
}
export function moveWidget(widget: Widget, x: number, y: number): Widget {
  return {
    ...widget,
    x: Math.max(0, Math.min(12 - (widget.width ?? 6), Math.round(x))),
    y: Math.max(0, Math.min(1000, Math.round(y))),
  };
}
export function canEdit(
  doc: Document,
  me: { id: string; roles: string[]; permissions: string[] },
) {
  return (
    me.permissions.includes("reports.write") &&
    (doc.owner === me.id ||
      effectiveRoles(me).includes("admin") ||
      effectiveRoles(me).some((role) => doc.acl.write?.includes(role)))
  );
}
