import { money as formatMoney } from "../../lib/format";
export function numericValue(value: unknown): number | null {
  if (
    !["number", "string"].includes(typeof value) ||
    (typeof value === "string" && value.trim() === "")
  )
    return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}
export const money = (value: unknown) => formatMoney(numericValue(value));
export const number = (value: unknown) => {
  const number = numericValue(value);
  return number === null
    ? "—"
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
        number,
      );
};
