import type { components } from "../../api/schema";
export type CalculatorInputs = components["schemas"]["CalculatorInput-Input"];
export const benchmarkKeys = ["commission", "logistics", "fulfillment"] as const;
export const percentKeys = ["discount", "commission", "buyout", "ads", "target_margin"] as const;
export const numericKeys = [
  "price", "discount", "cost", "packaging", "commission", "logistics", "storage",
  "turnover_days", "buyout", "reverse_logistics", "ads", "fulfillment", "target_margin",
] as const;
export type NumericKey = typeof numericKeys[number];

export function decimalInput(value: string | number | null, max: number) {
  const normalized = String(value ?? "").trim().replace(",", ".");
  return /^\d+(?:\.\d{1,6})?$/.test(normalized) && Number(normalized) <= max ? normalized : null;
}

export function calculatorInputs(draft: CalculatorInputs): CalculatorInputs | null {
  const inputs = { ...draft };
  for (const key of numericKeys) {
    const limit = percentKeys.some(item => item === key) ? 100 : 1_000_000_000;
    const value = decimalInput(draft[key], limit);
    if (key === "target_margin" && !String(draft[key] ?? "").trim()) inputs[key] = null;
    else if (value === null) return null;
    else inputs[key] = value;
  }
  return inputs;
}
