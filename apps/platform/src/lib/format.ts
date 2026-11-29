import { msg } from "../i18n/ru";
const currency = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const wholeCurrency = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 });
const calendar = new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow" });
const percent = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const shortNumber = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const minus = (value: string) => value.replace(/-/g, "−");
function currencyValue(format: Intl.NumberFormat, value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? msg("net_dannyh") : minus(format.format(value));
}
export function money(value: number | null | undefined) {
  return currencyValue(currency, value);
}
export function moneyWithoutKopecks(value: number | null | undefined) {
  return currencyValue(wholeCurrency, value);
}
export function date(value: string | null) {
  if (!value) return msg("net_dannyh");
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? msg("net_dannyh")
    : calendar.format(parsed);
}
export function monthEnd(value: string) {
  const [year, month] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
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
export function oneDecimal(value: string | number) {
  return shortNumber.format(Number(value));
}
const NBSP = "\u00a0";
/**
 * F21 (V20 №06): server texts write numbers with plain spaces («3 438 708,12 ₽»).
 * Digit groups and the unit after a number become non-breaking, so a number is
 * never split across lines; the text still wraps around it.
 */
export function keepNumbers(text: string): string;
export function keepNumbers(text: string | null | undefined): string | null | undefined;
export function keepNumbers(text: string | null | undefined) {
  if (!text) return text;
  return text
    .replace(/(\d)[ \u202f](?=\d{3}(?!\d))/g, `$1${NBSP}`)
    .replace(
      /(\d)[ \u202f](?=(?:₽|%|‰|шт\.?|дн\.|дней|дня|день|руб\.?|тыс\.|млн|млрд|кг|г|мл|л)(?![а-яёa-z]))/gi,
      `$1${NBSP}`,
    );
}
/**
 * F21: long machine identifiers («design.packaging_codex_requested», UUIDs)
 * may wrap after «.», «_», «-», «/», «:» instead of running into the next cell.
 * Dates and numbers (no letters) and short tokens are left as they are.
 */
export function breakIdentifiers(text: string) {
  return text.replace(/[A-Za-z0-9]+(?:[._\-/:][A-Za-z0-9]+)+/g, (token) =>
    token.length < 16 || !/[a-z]/i.test(token)
      ? token
      : token.replace(/([._\-/:])/g, "$1\u200b"),
  );
}
export function total(values: (number | null)[]): number | null {
  return values.some((v) => v === null)
    ? null
    : values.reduce<number>((sum, v) => sum + (v ?? 0), 0);
}
