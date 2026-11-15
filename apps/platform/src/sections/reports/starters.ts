import { period, type Query } from "./model";
export const starterReports = [
  {
    id: "products",
    label: "Продажи по товарам",
    metric: "units",
    dimension: "sku",
  },
  { id: "daily", label: "Продажи по дням", metric: "units", dimension: "day" },
  {
    id: "orders",
    label: "Заказы по площадкам",
    metric: "orders",
    dimension: "provider",
  },
  {
    id: "returns",
    label: "Возвраты по площадкам",
    metric: "returns",
    dimension: "provider",
  },
] as const;
export function starterQuery(id: string | null): Query | null {
  const starter = starterReports.find((item) => item.id === id);
  return starter
    ? {
        source: "system",
        metrics: [starter.metric],
        dimensions: [starter.dimension],
        period: period("30d"),
        compare: null,
        limit: 1000,
        filters: {},
      }
    : null;
}
