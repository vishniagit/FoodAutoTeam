import type { Catalog, Query, Kind } from "./model";
import { r } from "./copy";
import { periodSummary } from "./period-model";
import { u } from "./ui-copy";
export function stepSummary(
  query: Query,
  catalog: Catalog | undefined,
  kind: Kind,
): string[] {
  const names = (keys: string[], entries: { key: string; name: string }[]) =>
    keys
      .map((key) => entries.find((m) => m.key === key)?.name ?? key)
      .join(", ");
  return [
    names(query.metrics, catalog?.metrics ?? []) || u.chooseMetrics,
    [
      query.dimensions?.length
        ? `${u.by} ${names(query.dimensions, catalog?.dimensions ?? [])}`
        : u.noDimensions,
      periodSummary(query.period),
      query.compare === "previous_period"
        ? u.compared
        : query.compare === "previous_year"
          ? u.comparedYear
          : "",
    ]
      .filter(Boolean)
      .join(" · "),
    `${r.kinds[kind ?? "table"]} · ${query.limit ?? 100} ${r.estimatedRows.toLowerCase()}`,
  ];
}
export function metricGroup(key: string) {
  if (
    [
      "commission",
      "logistics",
      "storage",
      "acquiring",
      "ads",
      "other_mp_costs",
    ].includes(key)
  )
    return u.groups[2];
  if (["buyout_rate", "drr", "margin"].includes(key)) return u.groups[3];
  if (
    [
      "revenue",
      "revenue_operational",
      "returns_amount",
      "cogs",
      "profit_known",
      "average_price",
    ].includes(key)
  )
    return u.groups[1];
  return u.groups[0];
}
