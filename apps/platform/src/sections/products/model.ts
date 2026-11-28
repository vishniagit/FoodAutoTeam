import type { components } from "../../api/schema";
import { ms1 } from "../../i18n/ms1";
import { p } from "./copy";
export type Product = components["schemas"]["ProductItem"];
export type Measure = components["schemas"]["Measure"];
export type ProductPrefs = components["schemas"]["ProductPrefs"];
export type View = components["schemas"]["RegistryView"];
export type Filters = Required<components["schemas"]["ProductFilters"]>;
export const defaultFilters: Filters = {
  q: "",
  provider: "all",
  status: "active",
  category: "",
  tag: "",
  abc: "",
  stock_level: "all",
  has_cost: null,
  attention: false,
  lost_filter: "all",
  sort: "revenue",
  direction: "desc",
};
export const columnNames = {
  revenue: p.revenue,
  change: p.change,
  trend: p.trend,
  channels: p.channels,
  stock: p.stock,
  lost_revenue: ms1.lost,
  status: p.status,
};
export type Column = keyof typeof columnNames;
export const defaultView: View = {
  name: p.all,
  filters: defaultFilters,
  columns: Object.keys(columnNames) as Column[],
};
export const registryPrefs = (
  value?: ProductPrefs,
): Required<ProductPrefs> => ({
  layout: value?.layout ?? "table",
  current: value?.current ?? defaultView,
  views: value?.views ?? [],
});
export function filtersFor(view: View, finance: boolean): Filters {
  const filters = { ...defaultFilters, ...view.filters };
  if (finance) return filters;
  const allowedSort = filters.sort === "stock" || filters.sort === "lost_revenue";
  return {
    ...filters,
    has_cost: null,
    abc: "",
    lost_filter: filters.lost_filter === "attention" ? "all" : filters.lost_filter,
    sort: allowedSort ? filters.sort : "name",
    direction: allowedSort ? filters.direction : "asc",
  };
}
export const number = (value: Measure | undefined): number | null =>
  value?.value == null ? null : Number(value.value);
export const providerName = (value: string) =>
  p.providers[value as keyof typeof p.providers] ?? value;
export const productRef = (product: Pick<Product, "id" | "name" | "code">) => ({
  kind: "product" as const,
  id: product.id,
  title: product.name,
  subtitle: product.code,
});
export function toggleSelection(ids: string[], id: string, checked: boolean) {
  return checked
    ? [...new Set([...ids, id])]
    : ids.filter((item) => item !== id);
}
export function saveView(views: View[], value: View): View[] {
  return [...views.filter((v) => v.name !== value.name), value].slice(-20);
}
