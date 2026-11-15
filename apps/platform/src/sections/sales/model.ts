import type { components } from "../../api/schema";
import type { ChartSeries } from "../../ui/Chart";
import { sales as t } from "./copy";
export type Measure = components["schemas"]["Measure"];
export type Filters = components["schemas"]["SalesPrefs"];
export type Overview = components["schemas"]["Overview"];
export type Breakdown = components["schemas"]["Breakdown"];
export const defaults: Required<Filters> = {
  period: "30d",
  provider: "all",
  compare: "previous_period",
};
export function filters(value?: Filters): Required<Filters> {
  return { ...defaults, ...value };
}
export function numeric(value?: Measure | null): number | null {
  if (!value?.complete || value.value == null || value.value.trim() === "")
    return null;
  const parsed = Number(value.value);
  return Number.isFinite(parsed) ? parsed : null;
}
export function providerName(id: string) {
  return t.providers.find((p) => p.value === id)?.label ?? id;
}
export function seriesFor(
  rows: {
    day: string;
    provider: string;
    metrics: Record<string, Measure>;
    previous_metrics?: Record<string, Measure> | null;
  }[],
  metric = "revenue",
) {
  const labels = [...new Set(rows.map((r) => r.day))].sort();
  const providers = ["wb", "ozon", "ym"].filter((p) =>
    rows.some((r) => r.provider === p),
  );
  const byKey = new Map(
    rows.map((r) => [`${r.day}:${r.provider}`, r.metrics[metric]]),
  );
  const previous = new Map(
    rows.map((r) => [`${r.day}:${r.provider}`, r.previous_metrics?.[metric]]),
  );
  return {
    labels,
    series: providers.map((id) => ({
      id,
      label: providerName(id),
      values: labels.map((day) => numeric(byKey.get(`${day}:${id}`))),
      ...(rows.some((r) => r.previous_metrics)
        ? {
            previousValues: labels.map((day) =>
              numeric(previous.get(`${day}:${id}`)),
            ),
          }
        : {}),
    })),
  };
}
export function breakdownSeries(
  rows: Breakdown[],
  dimension: string,
  metric = "revenue",
) {
  return seriesFor(
    rows.map((r) => ({
      day: r.dimensions[dimension] ?? t.noData,
      provider: r.dimensions.provider ?? "all",
      metrics: r.metrics,
      previous_metrics: r.previous_metrics,
    })),
    metric,
  );
}
export function validRange(since: string, until: string) {
  const a = Date.parse(since),
    b = Date.parse(until);
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(since) &&
    /^\d{4}-\d{2}-\d{2}$/.test(until) &&
    Number.isFinite(a) &&
    Number.isFinite(b) &&
    new Date(a).toISOString().slice(0, 10) === since &&
    new Date(b).toISOString().slice(0, 10) === until &&
    a <= b &&
    b - a <= 365 * 86400000 &&
    since >= "2000-01-01" &&
    until <= "2100-12-31"
  );
}
export function hasValues(series: ChartSeries[]) {
  return series.some((s) => s.values.some((v) => v !== null));
}
export function actionPayload(
  context: Record<string, unknown>,
  kind: "price" | "promo_join",
  price: string,
  discount: string,
  promoId: string,
  actionPrice: string,
  businessId: string,
) {
  const before = context.before as Record<string, unknown> | undefined;
  return {
    ...context,
    ...(businessId ? { business_id: businessId } : {}),
    ...(kind === "price"
      ? { price, discount: Number(discount), before }
      : { promo_id: promoId, price, action_price: actionPrice, before: {} }),
  };
}
