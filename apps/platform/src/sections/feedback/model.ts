import type { components } from "../../api/schema";
import { f } from "./copy";
export type Item = components["schemas"]["FeedbackItem"];
export type Filters = Required<components["schemas"]["FeedbackPrefs"]>;
export type Job = components["schemas"]["DraftJob"];
export type Created = components["schemas"]["Created"];
export type Template = components["schemas"]["Template"];
export type Reply = {
  text: string;
  reviewed: boolean;
  version: number;
  missing: string[];
};
export const defaults: Filters = {
  provider: "all",
  kind: "all",
  rating: "all",
  product: "",
  unanswered: false,
  deadline: "all",
  since: null,
  until: null,
};
export function queryFilters(v: Filters) {
  return {
    provider: v.provider === "all" ? undefined : v.provider,
    kind: v.kind === "all" ? undefined : v.kind,
    rating: v.rating === "all" ? undefined : Number(v.rating),
    product: v.product || undefined,
    unanswered: v.unanswered || undefined,
    overdue: v.deadline === "all" ? undefined : v.deadline === "overdue",
    since: v.since || undefined,
    until: v.until || undefined,
  };
}
export const marketName = (id: string) =>
  f.markets.find((m) => m.value === id)?.label ?? id;
export const statusName = (id: string) => f.statuses[id] ?? f.noData;
export function readyReplies(items: Item[], replies: Record<string, Reply>) {
  return (
    items.length > 0 &&
    items.every(
      (i) =>
        !i.answered &&
        replies[i.id]?.reviewed &&
        replies[i.id].version === i.version &&
        replies[i.id].text.trim().length >= 2 &&
        replies[i.id].text.trim().length <= 5000,
    )
  );
}
export function jobReply(job: Job): string | null {
  return job.status === "done" && typeof job.result?.text === "string"
    ? job.result.text
    : null;
}
export function deadlineLabel(item: Item, at = Date.now()) {
  if (!item.deadline) return f.unknown;
  const minutes = Math.ceil((Date.parse(item.deadline) - at) / 60_000);
  if (!Number.isFinite(minutes)) return f.unknown;
  return minutes <= 0
    ? f.overdue
    : `${Math.floor(minutes / 60)} ч ${minutes % 60} мин`;
}
export function ratingSeries(
  providers: components["schemas"]["FeedbackProvider"][],
) {
  const days = [
    ...new Set(providers.flatMap((p) => p.rating_trend.map((v) => v.day))),
  ].sort();
  return {
    days,
    series: providers.map((p) => ({
      id: p.provider,
      label: marketName(p.provider),
      values: days.map((d) => {
        const v = p.rating_trend.find((r) => r.day === d)?.average;
        return v == null ? null : Number(v);
      }),
    })),
  };
}
