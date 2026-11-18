import type { components } from "../../api/schema";
import { ir23 } from "../../i18n/ir23";
import type { Item } from "./model";

export type MarketRun = components["schemas"]["MarketRun"];
export type MarketReport = components["schemas"]["MarketReportView"];
export type MarketQuota = components["schemas"]["MarketQuota"];
export type CostLine = components["schemas"]["MarketCostLine"];

const whole = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const precise = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const one = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });

/** «1 260 ₽» for whole prices, «119,8 ₽» for small amounts; a dash for unknown. */
export function rub(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return "—";
  const text = Math.abs(value) >= 100 ? whole.format(value) : precise.format(value);
  return `${text.replace(/-/g, "−")}\u00a0₽`;
}

export const pct = (value: number | null | undefined) =>
  value == null || !Number.isFinite(value) ? "—" : `${one.format(value).replace(/-/g, "−")}\u00a0%`;

export const count = (value: number | null | undefined) =>
  value == null || !Number.isFinite(value) ? "—" : whole.format(value);

export function decisionTone(decision: string | null | undefined) {
  return decision === "go" ? "success" : decision === "no" ? "danger" : decision === "check" ? "warning" : "neutral";
}

/** The site as written in the link (Cyrillic domains stay readable, not punycode). */
export function host(url: string | null | undefined) {
  if (!url) return "";
  const written = /^https?:\/\/([^/?#:]+)/i.exec(url)?.[1];
  return (written ?? url).replace(/^www\./i, "").toLowerCase();
}

export const isActive = (run: Pick<MarketRun, "status"> | null | undefined) =>
  !!run && (run.status === "queued" || run.status === "running");

/** Core cost kinds without an estimate: the total is then understated. */
export function missingKinds(complete: Record<string, boolean> | null | undefined) {
  if (!complete) return [];
  return ["raw", "packaging", "production", "logistics", "commission"]
    .filter((k) => complete[k] === false)
    .map((k) => ir23.costKinds[k].toLowerCase());
}

/** ₽ per unit of a line: the server computes percent lines at the price used for totals. */
export function lineAmount(report: MarketReport, index: number) {
  const line = report.economics?.lines?.[index];
  if (!line) return null;
  const computed = report.totals?.line_rub?.[index];
  return computed ?? line.amount_rub ?? null;
}

/** The inspector opens an idea by its list item; a research row only knows the idea id and title. */
export function ideaItem(id: string, title: string): Item {
  return { id, kind: "idea", title, stage: "draft", version: 1, owner: null, due_on: null, sku_id: null, updated_at: new Date(0).toISOString() };
}

export function quotaLine(quota: MarketQuota | null | undefined) {
  if (!quota) return "";
  if (quota.reason) return quota.reason;
  return ir23.left(quota.remaining, quota.daily_limit);
}
