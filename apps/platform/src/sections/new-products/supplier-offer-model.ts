import type { components } from "../../api/schema";
import { pp2 as t } from "../../i18n/pp2";
import { date, formatMoney, formatPct } from "../../lib/format";
import { withoutLabel } from "./supplier-research-model";

type Schemas = components["schemas"];
export type Target = Schemas["SupplierQuoteTarget"];
export type Rfq = Schemas["SupplierRFQView"];
export type RfqList = Schemas["SupplierRFQList"];
export type Offer = Schemas["SupplierOfferView"];
export type Tier = Schemas["Tier-Output"];
export type QuoteTerms = Schemas["QuoteTerms-Output"];
export type QuoteInput = Schemas["QuoteTerms-Input"];
export type QuoteField = keyof typeof t.fields;
export type TierField = keyof typeof t.tiers;
export type Basis = NonNullable<QuoteTerms["basis"]>[string];
export type FinanceInput = Schemas["FinanceInputs-Input"];
export type Comparison = Schemas["SupplierQuoteComparison"];
export type Candidate = Schemas["ComparableCandidate"];
export type EventInput = Schemas["SupplierRFQEventInput"];
export type Letter = Schemas["LetterDraft"];

export const root = "/v3/supplier-research";
export const queryKey = (briefId: string) => ["supplier-offers", briefId] as const;
export const quoteTypes = { "application/pdf": [".pdf"], "text/plain": [".txt"] };

export function formText(form: FormData, key: string) {
  return String(form.get(key) ?? "").trim();
}

export function optionalText(form: FormData, key: string) {
  return formText(form, key) || null;
}

export function formInteger(form: FormData, key: string) {
  return optionalText(form, key) === null ? null : Number(formText(form, key));
}

export function formDecimal(form: FormData, key: string) {
  return optionalText(form, key)?.replace(",", ".") ?? null;
}

export function today() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date());
}

export function localTimestamp() {
  const current = new Date();
  return new Date(current.getTime() - current.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function combineDraft(saved: QuoteTerms, proposal: QuoteTerms): QuoteTerms {
  const terms: QuoteTerms = { ...saved };
  const basis = { ...saved.basis };
  for (const key of Object.keys(t.fields) as QuoteField[]) {
    if (saved[key] == null && proposal[key] != null && proposal.basis?.[key]) {
      Object.assign(terms, { [key]: proposal[key] });
      basis[key] = proposal.basis[key];
    }
  }
  const hasTiers = Boolean(saved.tiers?.length);
  if (!hasTiers && proposal.tiers?.length) {
    terms.tiers = proposal.tiers;
    for (const [key, value] of Object.entries(proposal.basis ?? {})) {
      if (key.startsWith("tiers.")) basis[key] = value;
    }
  }
  return { ...terms, basis };
}

const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 8 });
const pct = (value: string | null | undefined) => value == null ? null : formatPct(Number(value));
const rub = (value: string | null | undefined) => value == null ? null : formatMoney(Number(value));
const points = (value: string) => `${number.format(Number(value))} п. п.`;

export function selectedPair(items: Candidate[], first: string, second: string) {
  const left = items.find((item) => item.candidate_id === first) ?? items[0];
  const alternatives = items.filter((item) => item.candidate_id !== left?.candidate_id);
  const right = alternatives.find((item) => item.candidate_id === second) ?? alternatives[0];
  return { left, right, alternatives };
}

export function criteria(item: Candidate, finance: boolean) {
  const e = item.economics;
  const columns: { key: keyof typeof t.metrics; value: string | null; note?: string | null }[] = [
    { key: "status", value: item.reason ?? t.status[item.status] },
    { key: "min", value: item.moq_units == null ? null : number.format(item.moq_units) },
    { key: "lead", value: item.lead_days == null ? null : t.days(number.format(item.lead_days)) },
    { key: "capacity", value: item.capacity_units == null ? null : t.units(number.format(item.capacity_units)) },
    { key: "validity", value: item.valid_until ? date(item.valid_until) : null },
    { key: "prepayment", value: pct(item.prepayment_pct) },
  ];
  if (item.payment_terms) columns.push({ key: "payment", value: withoutLabel(item.payment_terms, t.metrics.payment) });
  if (item.risks) columns.push({ key: "risks", value: withoutLabel(item.risks, t.metrics.risks) });
  if (finance) columns.push(
    { key: "unit", value: rub(e?.tco_unit), note: e?.reasons?.join(" ") || item.reason },
    { key: "tco", value: rub(e?.tco_batch) },
    { key: "rate", value: e?.currency === "RUB" ? "Рубли, без пересчёта" : e?.rate && e.currency && e.rate_on ? `${number.format(Number(e.rate))} ₽/${e.currency} · ${date(e.rate_on)}` : null },
    { key: "tax", value: e?.tax_version ?? null },
    { key: "ir23", value: rub(e?.ir23_unit) },
    { key: "delta", value: rub(e?.delta_unit) },
    { key: "margin", value: pct(e?.margin_pct) },
    { key: "goal", value: pct(e?.min_margin_pct), note: e?.margin_goal_reason },
    { key: "gap", value: e?.margin_gap_pp == null ? null : points(e.margin_gap_pp) },
    { key: "channels", value: e?.channel_margins?.map((entry) => {
      const name = t.channelNames[entry.label as keyof typeof t.channelNames] ?? entry.label;
      const margin = `${name} · ${pct(entry.margin_pct)}`;
      return entry.gap_pp == null ? margin : `${margin} (${points(entry.gap_pp)})`;
    }).join(" · ") || null },
  );
  return columns;
}

export const formatUnits = (amount: number) => t.units(number.format(amount));
