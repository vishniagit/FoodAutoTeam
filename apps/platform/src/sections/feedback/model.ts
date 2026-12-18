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

export function ageHours(item: Item, now: number) {
  const age = now - Date.parse(item.created_at);
  return Number.isFinite(age) && age >= 0 ? Math.floor(age / 3_600_000) : null;
}

export function feedbackCounts(rows: Item[], now: number) {
  const open = rows.filter((item) => !item.answered);
  return {
    open: open.length,
    low: open.filter((item) => item.rating === 1 || item.rating === 2).length,
    waiting: open.filter((item) => (ageHours(item, now) ?? 0) >= 24).length,
  };
}

export function productReviews(rows: Item[], item: Item) {
  // A platform article is unique only within its marketplace and account.
  const reviews = rows.filter(
    (row) =>
      row.kind === "review" &&
      (item.sku_id
        ? row.sku_id === item.sku_id
        : !!item.external_sku &&
          !!item.account_id &&
          row.account_id === item.account_id &&
          row.provider === item.provider &&
          row.external_sku === item.external_sku),
  );
  return {
    total: reviews.length,
    rated: reviews.filter((row) => row.rating != null).length,
    low: reviews.filter((row) => row.rating === 1 || row.rating === 2).length,
    open: reviews.filter((row) => !row.answered).length,
  };
}

export function sortedFeed(rows: Item[], search: string, order: string) {
  const query = search.trim().toLocaleLowerCase("ru");
  return rows
    .filter(
      (row) =>
        !query ||
        [row.name, row.text, row.external_sku, row.sku_id].some((value) =>
          value?.toLocaleLowerCase("ru").includes(query),
        ),
    )
    .sort((a, b) => {
      const time = Date.parse(a.created_at) - Date.parse(b.created_at);
      if (order === "open")
        return Number(a.answered) - Number(b.answered) || time;
      if (order === "latest") return -time;
      if (order === "lowest") return (a.rating ?? 6) - (b.rating ?? 6) || time;
      return time;
    });
}

export function ageLabel(hours: number) {
  if (hours === 0) return "<1 ч";
  if (hours < 72) return `${hours} ч`;
  return `${Math.floor(hours / 24)} дн.`;
}

export function acceptGenerated(
  old: Record<string, Reply>,
  item: Item,
  reply: Reply,
) {
  return old[item.id]?.text.trim() ? old : { ...old, [item.id]: reply };
}
