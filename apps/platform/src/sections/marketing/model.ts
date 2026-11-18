import type { components } from "../../api/schema";

type S = components["schemas"];
export type Creator = S["MarketingCreatorView"];
export type Placement = S["MarketingPlacementView"];
export type MarketingLink = S["MarketingLinkView"];
export type MarketingProduct = S["MarketingSku"];
export type Expense = S["MarketingExpenseView"];
export type Provider = S["MarketingLinkInput"]["provider"];
export type Channel = S["MarketingCreatorInput"]["platform"];
export type Status = S["MarketingPlacementInput"]["status"];

const iso = (date: Date) => date.toISOString().slice(0, 10);
const monthFormat = new Intl.DateTimeFormat("ru-RU", { month: "long", year: "numeric", timeZone: "UTC" });
const moscow = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Moscow", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
});
const rubles = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 2, minimumFractionDigits: 0 });

export function money(value: number | string | null | undefined) {
  return value == null ? "—" : rubles.format(Number(value));
}
export function moscowNow() {
  return moscow.format(new Date()).slice(0, 10);
}
export function moscowInput(value: string | null) {
  return value ? moscow.format(new Date(value)).replace(" ", "T") : "";
}
export function addDays(day: string, count: number) {
  const value = new Date(day + "T00:00:00Z");
  value.setUTCDate(value.getUTCDate() + count);
  return iso(value);
}
export function weekStart(day: string) {
  const weekday = new Date(day + "T00:00:00Z").getUTCDay();
  return addDays(day, -((weekday + 6) % 7));
}
export function addMonths(day: string, count: number) {
  const value = new Date(day.slice(0, 7) + "-01T00:00:00Z");
  value.setUTCMonth(value.getUTCMonth() + count);
  return iso(value);
}
export function calendarRange(anchor: string, mode: "month" | "week") {
  const month = anchor.slice(0, 7) + "-01";
  const since = weekStart(mode === "month" ? month : anchor);
  const until = mode === "week" ? addDays(since, 6) : addDays(weekStart(addDays(addMonths(month, 1), -1)), 6);
  return { month, since, until };
}
export function calendarDays(since: string, until: string) {
  const days: string[] = [];
  for (let day = since; day <= until; day = addDays(day, 1)) days.push(day);
  return days;
}
export function monthLabel(day: string) {
  return monthFormat.format(new Date(day + "T00:00:00Z"));
}
export const options = <T extends string>(values: Record<T, string>) =>
  (Object.keys(values) as T[]).map((value) => ({ value, label: values[value] }));
export const placementHref = (id: string) => `/sales?tab=ads&marketing=placements&placement=${encodeURIComponent(id)}`;
