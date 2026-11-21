import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { exactAmount } from "../finance/model";
import { calculations as t } from "./calculation-copy";

export type CalcView = components["schemas"]["CalcSettingsView"];
export type CalcParameter = components["schemas"]["CalcParameter"];
export type CalcValue = CalcParameter["value"];

export const calcKey = ["platform", "calculation-settings"] as const;
export function useCalculationSettings(enabled = true) {
  return useQuery({
    queryKey: calcKey,
    queryFn: ({ signal }) => result(api.GET("/v3/settings/calculations", { signal })),
    enabled,
  });
}

export function calculationValues(view?: CalcView) {
  return Object.fromEntries(view?.sections.flatMap(section => section.parameters.map(p => [p.key, p.value])) ?? []) as Record<string, CalcValue>;
}

export function inputValue(value: CalcValue) {
  return value == null ? "" : String(value).replace(".", ",");
}

const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
export function formatValue(parameter: CalcParameter, value: CalcValue) {
  if (value == null) return t.unset;
  if (typeof value === "boolean") return value ? t.yes : t.no;
  if (parameter.kind === "enum") return value;
  return number.format(Number(value)) + (parameter.unit ? `\u00a0${parameter.unit}` : "");
}

export function parseValue(parameter: CalcParameter, raw: string): CalcValue | undefined {
  if (parameter.kind === "bool") return raw === "true";
  if (parameter.kind === "enum") return parameter.options.includes(raw) ? raw : undefined;
  if (!raw.trim() && parameter.default === null) return null;
  const exact = exactAmount(raw);
  if (exact === null) return undefined;
  const value = Number(exact);
  const hundredths = Math.round(value * 100);
  if (value < Number(parameter.minimum) || value > Number(parameter.maximum) ||
      hundredths % Math.round(Number(parameter.step) * 100)) return undefined;
  return parameter.kind === "days" || parameter.kind === "int" ? value : String(value);
}

export function matchesCalculation(parameter: CalcParameter, search: string) {
  return parameter.label.toLocaleLowerCase("ru-RU").includes(search.trim().toLocaleLowerCase("ru-RU"));
}
