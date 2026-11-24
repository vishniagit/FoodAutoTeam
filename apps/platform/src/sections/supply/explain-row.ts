import type { ExplainRequest, Period } from "../../explain/model";
import { snapshotPeriod } from "../../explain/screen";
import { rows, type Row } from "../../ui/Operations";

export function supplyRowRequest(
  metric: string,
  row: Row,
  scope: { view: string; provider: string; days: number; threshold: number; period?: Period; asOf?: unknown },
  warehouse?: string,
  displayed?: unknown,
): ExplainRequest | undefined {
  const { view, provider, days, threshold, period, asOf } = scope;
  if (!["replenishment", "stock", "turnover"].includes(view) || typeof row.id !== "string") return;
  const snapshot = row.snapshot_on ?? (view === "replenishment" ? asOf : undefined);
  const snapshotOn = typeof snapshot === "string" ? snapshot.slice(0, 10) : undefined;
  const offers = rows(row.offers)
    .map((offer) => offer.external_sku)
    .filter((sku): sku is string => typeof sku === "string");
  return {
    source: "supply", metric, period: period ?? snapshotPeriod(snapshotOn ?? asOf),
    filters: {
      view, sku: row.id, provider, days, threshold,
      ...(typeof row.provider === "string" && { row_provider: row.provider }),
      ...(snapshotOn && { snapshot_on: snapshotOn }),
      ...(offers.length && offers.length <= 500 ? { offers: [...new Set(offers)].sort() } : {}),
      ...(warehouse && { warehouse }),
      ...(typeof displayed === "string" || typeof displayed === "number" ? { displayed: String(displayed) } : {}),
    },
  };
}
