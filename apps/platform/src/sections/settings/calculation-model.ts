import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { exactAmount } from "../finance/model";
import { calculations as t } from "./calculation-copy";

export type CalcView = components["schemas"]["CalcSettingsView"];
export type CalcParameter = components["schemas"]["CalcParameter"];
export type CalcValue = CalcParameter["value"];
export type CalcScope = components["schemas"]["CalcDifference"]["scope"];
export type CalcDifference = components["schemas"]["CalcDifference"];

export function settingId(key: string, scope: CalcScope = "") {
  return scope ? `${scope}/${key}` : key;
}

export function batch(version: number, differences: CalcDifference[], selected?: Set<string>): components["schemas"]["CalcBatch"] {
  const changes: Record<string, CalcValue> = {};
  const scoped: components["schemas"]["CalcScopedChange"][] = [];
  for (const row of differences) {
    if (selected && !selected.has(settingId(row.key, row.scope))) continue;
    if (!row.scope) changes[row.key] = row.after;
    else scoped.push(row.reset ? { key: row.key, scope: row.scope, reset: true } :
      { key: row.key, scope: row.scope, reset: false, value: row.after });
  }
  return { version, changes, scoped };
}

export const calcKey = ["platform", "calculation-settings"] as const;
export function useCalculationSettings(enabled = true) {
  return useQuery({
    queryKey: calcKey,
    queryFn: ({ signal }) => result(api.GET("/v3/settings/calculations", { signal })),
    enabled,
  });
}

export function calculationValues(view?: CalcView, provider?: string) {
  return Object.fromEntries(view?.sections.flatMap(section => section.parameters.map(p => {
    const override = provider === "wb" || provider === "ozon" || provider === "ym" ? p.marketplaces?.[provider] : undefined;
    return [p.key, override ? override.value : p.value];
  })) ?? []) as Record<string, CalcValue>;
}

export function inputValue(value: CalcValue, kind?: CalcParameter["kind"]) {
  if (value == null) return "";
  if (kind === "json" && typeof value === "string") {
    try { return JSON.stringify(JSON.parse(value), null, 2); } catch { return value; }
  }
  return kind === "enum" ? String(value) : String(value).replace(".", ",");
}

const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
export function formatValue(parameter: CalcParameter, value: CalcValue) {
  if (value == null) return t.unset;
  if (typeof value === "boolean") return value ? t.yes : t.no;
  if (parameter.kind === "enum") return String(value);
  if (parameter.kind === "json") return t.document;
  return number.format(Number(value)) + (parameter.unit ? `\u00a0${parameter.unit}` : "");
}

export function parseValue(parameter: CalcParameter, raw: string): CalcValue | undefined {
  if (parameter.kind === "bool") return raw === "true" ? true : raw === "false" ? false : undefined;
  if (parameter.kind === "json") {
    try {
      const value: unknown = JSON.parse(raw);
      return value && typeof value === "object" && !Array.isArray(value) ? JSON.stringify(value, (_, node: unknown) => {
        if (!node || typeof node !== "object" || Array.isArray(node)) return node;
        return Object.fromEntries(Object.entries(node).sort(([left], [right]) => left < right ? -1 : left > right ? 1 : 0));
      }) : undefined;
    } catch {
      return undefined;
    }
  }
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
  const query = search.trim().toLocaleLowerCase("ru-RU");
  return [parameter.label, parameter.description, parameter.key]
    .some(text => text.toLocaleLowerCase("ru-RU").includes(query));
}
