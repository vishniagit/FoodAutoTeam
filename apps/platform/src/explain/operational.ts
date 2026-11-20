import type { ExplainRequest, Period } from "./model";

const moscowDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" });

export function snapshotPeriod(): Period {
  const day = moscowDay.format(new Date());
  return { since: day, until: day };
}

export function countRequest(
  source: ExplainRequest["source"],
  filters: ExplainRequest["filters"] = {},
  period = snapshotPeriod(),
): ExplainRequest {
  return { source, metric: "count", period, filters };
}
