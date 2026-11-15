import type { ChartPoint } from "../ui/chart-point";

/** Resolve chart selection to the same scoped destinations as the drill links. */
export function chartDestination(
  target: "/sales" | "/products",
  point: ChartPoint,
  period: [string, string],
  provider = "all",
) {
  const params = new URLSearchParams({
    period: (point.period ?? period).join(":"),
    provider: point.provider ?? provider,
  });
  if (point.breakdown === "categories" && point.pointId)
    params.set("category", point.pointId);
  if (point.breakdown === "products" && point.pointId) {
    params.set("tab", "sales");
    return `/products/${encodeURIComponent(point.pointId)}?${params}`;
  }
  return `${target}?${params}`;
}
