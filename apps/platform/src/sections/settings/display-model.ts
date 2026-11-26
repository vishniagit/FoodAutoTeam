import { createContext, useContext } from "react";
import type { components } from "../../api/schema";
import { money, moneyWithoutKopecks } from "../../lib/format";

type Settings = Record<string, string>;
const DisplayContext = createContext<Settings>({});
export const DisplayProvider = DisplayContext.Provider;
export const displayKey = ["platform", "display-settings"] as const;

export function displayFilters(settings: Settings, now = new Date()): Partial<components["schemas"]["SalesPrefs"]> {
  const periods: Record<string, string> = { "7 дней": "7d", "14 дней": "14d", "28 дней": "28d", "30 дней": "30d", "Месяц": new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow", year: "numeric", month: "2-digit" }).format(now) };
  const providers = { "Все площадки": "all", WB: "wb", Ozon: "ozon", "Яндекс Маркет": "ym" } as const;
  const comparisons = { "Прошлый период": "previous_period", "Год назад": "previous_year", "Выключено": "none" } as const;
  const period = periods[settings["display.period"]];
  const provider = providers[settings["display.provider"] as keyof typeof providers];
  const compare = comparisons[settings["display.compare"] as keyof typeof comparisons];
  return { ...(period ? { period } : {}), ...(provider ? { provider } : {}), ...(compare ? { compare } : {}) };
}

export function useDisplaySettings() {
  return useContext(DisplayContext);
}

export function useMoneyFormat() {
  const settings = useDisplaySettings();
  return settings["display.money"] === "До рубля" ? moneyWithoutKopecks : money;
}

