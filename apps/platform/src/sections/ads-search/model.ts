import { formatPct, money } from "../../lib/format";

const numeric = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
type Metric = string | number | null | undefined;
export const showNumber = (value: Metric) => value == null ? "—" : numeric.format(Number(value));
export const showMoney = (value: Metric) => value == null ? "—" : money(Number(value));
export const showPercent = (value: Metric) => value == null ? "—" : formatPct(Number(value));

export function adChange(current: Metric, previous: Metric) {
  if (current == null || previous == null || Number(previous) === 0) return null;
  return (Number(current) - Number(previous)) * 100 / Math.abs(Number(previous));
}

export function minusTerms(value: string) {
  return [...new Set(value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))];
}

export function mergedMinus(before: string[], added: string[], removed: string[] = []) {
  return Array.from(new Set([...before.filter(term => !removed.includes(term)), ...added])).sort();
}

export function minusChanges(before: string[], after: string[]) {
  const previous = new Set(before);
  const current = new Set(after);
  return {
    added: after.filter(term => !previous.has(term)),
    removed: before.filter(term => !current.has(term)),
  };
}
