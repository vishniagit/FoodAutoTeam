import type { components } from "../../api/schema";
import { pp3 as t } from "../../i18n/pp3";
import { formatMoney } from "../../lib/format";

type Schema = components["schemas"];
export type Selection = Schema["SelectionSummary"];
export type SelectionComparison = Schema["SelectionComparison"];
export type Preview = Schema["SelectionPreview"];
export type SelectionInput = Schema["SelectionInput"];
export type Sample = Schema["SampleView"];
export type SampleCommand = Schema["SampleCommand"];
export type OrderSeed = Schema["SelectionOrder"];

const scoreFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
export const sampleHref = (id: string) => `/new-products?tab=samples&researchSample=${encodeURIComponent(id)}`;
export const selectionOrderHref = (id: string) => `/supply?tab=orders&pp3Selection=${encodeURIComponent(id)}`;
export const trialOrderHref = (id: string) => `/supply?tab=orders&pp3Trial=${encodeURIComponent(id)}`;

export function selectionMetrics(data: SelectionComparison | null | undefined) {
  return {
    sample: data?.sample_status ? t.states[data.sample_status] : null,
    rating: data?.average != null ? t.rating(scoreFormat.format(data.average)) : null,
    conditions: data ? data.conditions.length ? data.conditions.join(" · ") : t.conditionsMet : null,
  };
}

export function previewFacts(preview: Preview) {
  return {
    estimate: preview.estimate_confirmed == null ? t.noEstimate
      : `${preview.estimate_confirmed ? t.confirmed : t.unconfirmed} · №${preview.estimate_version}`,
    versions: [
      [t.idea, preview.idea_version], [t.candidate, preview.candidate_version],
      [t.offer, preview.offer_version], [t.rfq, preview.rfq_version], [t.sku, preview.sku_version],
      [t.binding, preview.binding_version], [t.contract, preview.contract_version],
    ].flatMap(([label, version]) => version == null ? [] : [`${label} №${version}`]),
    order: preview.order ? formatMoney(Number(preview.order.unit_cost)) : null,
  };
}
