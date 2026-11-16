import { msg } from "../i18n/ru";
const currency = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const calendar = new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow" });
const percent = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const minus = (value: string) => value.replace(/-/g, "−");
export function money(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? msg("net_dannyh") : minus(currency.format(value));
}
export function date(value: string | null) {
  if (!value) return msg("net_dannyh");
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? msg("net_dannyh")
    : calendar.format(parsed);
}
export function delta(value: number | null) {
  return value === null || !Number.isFinite(value)
    ? msg("net_dannyh")
    : `${value > 0 ? "+" : ""}${minus(percent.format(value))} %`;
}
export const formatMoney = money;
export function formatPct(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? msg("net_dannyh") : `${minus(percent.format(value))} %`;
}
export function total(values: (number | null)[]): number | null {
  return values.some((v) => v === null)
    ? null
    : values.reduce<number>((sum, v) => sum + (v ?? 0), 0);
}
