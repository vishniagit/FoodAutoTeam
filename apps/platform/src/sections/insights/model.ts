import type { components } from "../../api/schema";
import { ApiError } from "../../shell/model";
export type Item = components["schemas"]["InsightItem"];
export type View = components["schemas"]["Insights"];
export type Filters = {
  period: string;
  compare: "previous_period" | "previous_year";
  provider: "all" | "wb" | "ozon" | "ym";
  category: string;
};
export const defaults: Filters = {
  period: "30d",
  compare: "previous_period",
  provider: "all",
  category: "",
};
export function queryParams(filters: Filters) {
  const [since, until] = filters.period.split(":");
  return {
    ...(until ? { since, until } : { relative: filters.period }),
    compare: filters.compare,
    provider: filters.provider,
    ...(filters.category ? { category: filters.category } : {}),
  };
}
export const retry = (count: number, error: Error) =>
  error instanceof ApiError && error.status === 503 && count < 30;
export function amount(
  value: string | null | undefined,
  unit = "",
  signed = false,
) {
  if (value == null) return "—";
  return (
    new Intl.NumberFormat("ru-RU", {
      maximumFractionDigits: 2,
      signDisplay: signed ? "exceptZero" : "auto",
    }).format(Number(value)) + (unit ? ` ${unit}` : "")
  );
}
export function factorWidths(item: Item) {
  const total = item.factors.reduce(
    (sum, f) => sum + Math.abs(Number(f.value)),
    0,
  );
  return item.factors.map((f) => ({
    ...f,
    width: total ? (Math.abs(Number(f.value)) * 100) / total : 0,
  }));
}

export type TaskContext = { sku_id: string; title: string };
