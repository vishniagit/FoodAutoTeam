import type { components } from "../../api/schema";
import { date } from "../../lib/format";

type Spend = components["schemas"]["MarketingWeekSpend"];

const percent = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });

export const weekCopy = {
  period: (days: string) => `${days} · последние 7 дней с данными`,
  total: "Расход на рекламу",
  drr: "ДРР",
  drrHint: "ДРР — доля расходов на рекламу в выручке по продажам за те же 7 дней",
  drrBase: (revenue: string) => `от выручки ${revenue}`,
  noDrr: "нет данных: выручка недели меньше 1 000 ₽",
  empty:
    "За неделю нет ни размещений, ни расходов на рекламу. Добавьте размещение или привяжите оплаты из журнала расходов.",
  noPlacements: (count: number) =>
    count
      ? `Размещений за эту неделю: ${count}, ближайших на 7 дней нет.`
      : "Размещений у блогеров на этой неделе нет.",
  add: "Добавить размещение",
  attach: "Привязать расходы",
  addHref: "/sales?tab=ads&marketing=placements&placement=new",
  attachHref: "/sales?tab=ads&marketing=expenses",
};

export const weekPercent = (value: string | number) => `${percent.format(Number(value))} %`;

/** «+12,3 % к 31.10–06.11», «как неделей раньше», «неделей раньше расходов не было». */
export function weekChange(spend: Pick<Spend, "change_pct" | "previous_total" | "previous_since" | "previous_until">) {
  const before = `${date(spend.previous_since).slice(0, 5)}–${date(spend.previous_until).slice(0, 5)}`;
  if (!Number(spend.previous_total ?? 0)) return `неделей раньше (${before}) расходов не было`;
  const change = Number(spend.change_pct);
  if (spend.change_pct == null || !Number.isFinite(change)) return `к ${before}: нет данных`;
  if (change === 0) return `как за ${before}`;
  return `${change > 0 ? "↑ +" : "↓ −"}${percent.format(Math.abs(change))} % к ${before}`;
}
