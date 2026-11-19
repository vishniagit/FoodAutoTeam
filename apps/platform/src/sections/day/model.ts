import type { components } from "../../api/schema";
import { p3 as t } from "../../i18n/p3";
export type Day = components["schemas"]["MyDay"];
export type Measure = components["schemas"]["Measure"];
/** V25: which «Требует внимания» kinds need action now. */
export function attentionLevel(key: string): "critical" | "serious" | undefined {
  return key === "stock" ? "critical" : key === "sales" ? "serious" : undefined;
}

/** V25: a marketplace load that failed or has not succeeded for more than a day; null when fine. */
export function syncProblem(
  row: { last_success_at: string | null; failing?: string[] },
  now = Date.now(),
): string | null {
  if (row.failing?.length) return `ошибка загрузки ${row.failing.join(", ")}`;
  // Never loaded: the line already says so in words; only a load that went stale is marked.
  if (!row.last_success_at) return null;
  return now - new Date(row.last_success_at).getTime() > 36 * 3600_000 ? "больше суток без обновления" : null;
}

export const number = (value: string | null | undefined) =>
  value == null ? null : Number(value);
export function chartSeries(points: Day["revenue_60d"], metric: string) {
  const days = [...new Set(points.map((p) => p.day))].sort();
  return {
    days,
    series: (["wb", "ozon", "ym"] as const).map((provider) => ({
      id: provider,
      label: t.providersNames[provider],
      values: days.map((day) =>
        number(
          points.find((p) => p.day === day && p.provider === provider)?.metrics[
            metric
          ]?.value,
        ),
      ),
    })),
  };
}
