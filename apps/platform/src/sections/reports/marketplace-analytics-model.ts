import { marketplaceAnalytics as t } from "./marketplace-analytics-copy";

export type Cell = string | number | null | undefined;
export type Row = Record<string, Cell>;
export const number = new Intl.NumberFormat("ru-RU", {
  maximumFractionDigits: 2,
});
const signed = new Intl.NumberFormat("ru-RU", {
  maximumFractionDigits: 3,
  signDisplay: "exceptZero",
});
const timestamp = new Intl.DateTimeFormat("ru-RU", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Moscow",
});

export function reportDate(raw: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(raw)
    ? raw.split("-").reverse().join(".")
    : raw;
}
export function reportTime(raw: string) {
  return timestamp.format(new Date(raw));
}
export function displayCell(
  value: Cell,
  kind: string,
  labels: Record<string, string> = {},
  key = "",
) {
  if (value == null || value === "") return t.missing.toLowerCase();
  if (typeof value !== "number") {
    if (kind === "date") return reportDate(value);
    if (key === "math_driver")
      return value
        .split(" / ")
        .map((part) => labels[part] ?? part)
        .join(" / ");
    return ["name", "nmID", "barcode", "offer_id"].includes(key)
      ? value
      : (labels[value] ?? value);
  }
  if (kind === "percent") return number.format(value * 100) + " %";
  if (kind === "percent_per_day")
    return signed.format(value) + " " + t.percentPerDay;
  return number.format(value) + (kind === "money" ? " ₽" : "");
}
export function deltaText(
  value: number,
  unit: "percent" | "points" = "percent",
) {
  return (
    (value > 0 ? "↑ " : value < 0 ? "↓ " : "→ ") +
    signed.format(unit === "percent" ? value * 100 : value) +
    " " +
    (unit === "percent" ? "%" : t.point)
  );
}
export function signedMoney(value: number) {
  return signed.format(value) + " ₽";
}
export function replenishQty(row: Row, provider: "wb" | "ozon") {
  const value =
    row[provider === "wb" ? "recommended_qty" : "final_recommended_qty"];
  return typeof value === "number" && value > 0 && Number.isInteger(value)
    ? value
    : null;
}
