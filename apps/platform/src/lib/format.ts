import { msg } from "../i18n/ru";
const currency = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  maximumFractionDigits: 2,
});
const calendar = new Intl.DateTimeFormat("ru-RU", { timeZone: "UTC" });
const percent = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
export function money(value: number | null | undefined) {
  return value == null ? msg("net_dannyh") : currency.format(value);
}
export function date(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? msg("net_dannyh")
    : calendar.format(parsed);
}
export function delta(value: number | null) {
  return value === null
    ? msg("net_dannyh")
    : `${value > 0 ? "+" : ""}${percent.format(value)}%`;
}
export function total(values: (number | null)[]): number | null {
  return values.some((v) => v === null)
    ? null
    : values.reduce<number>((sum, v) => sum + (v ?? 0), 0);
}
