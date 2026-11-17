import type { ReactNode } from "react";
export const layoutCopy = {
  summary: "Показатели",
  chart: "График",
  registry: "Реестр",
  signals: "Сигналы",
  content: "Данные раздела",
  details: "Подробности",
  forecast: "Прогноз запаса",
} as const;
export function blockTitle(value: ReactNode, fallback: string) {
  return typeof value === "string" ? value : fallback;
}
