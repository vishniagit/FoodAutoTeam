import type { components } from "../../api/schema";
import { p3 as t } from "../../i18n/p3";
export type Day = components["schemas"]["MyDay"];
export type Measure = components["schemas"]["Measure"];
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
