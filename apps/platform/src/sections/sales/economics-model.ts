import type { components } from "../../api/schema";
import { date, money } from "../../lib/format";

export const ratesCopy = {
  tab: "Ставки экономики",
  productTitle: "Ставки для расчёта маржи",
  product: "Товар",
  provider: "Площадка",
  rates: "Ставки и себестоимость",
  source: "Источник ставок",
  commission: "Комиссия",
  logistics: "Логистика / ед.",
  ads: "Реклама",
  storage: "Хранение / ед.",
  cost: "Себестоимость / ед.",
  noData: "Нет данных",
  noRows: "По выбранным фильтрам нет товаров.",
  missing: "Только «нет данных»",
  search: "Поиск по SKU или названию",
  select: "Выбрать",
  freeze: "Зафиксировать как политику",
  freezeSelected: "Зафиксировать выбранные",
  freezeConfirm: "Зафиксировать",
  freezeDescription: (count: number) => `Выбрано ставок: ${count}. Они будут действовать как политика с сегодняшней даты.`,
  frozen: "Ставки зафиксированы",
  cancel: "Отмена",
  next: "Следующая страница",
  previous: "Предыдущая страница",
  maximum: "По максимальной цене акции",
  from: "с",
  until: "до",
  factPeriod: (range: string, days: string) => `Ставки рассчитаны за ${range} (${days} по фактам)`,
};

type Origin = components["schemas"]["RateOrigin"];
type Rate = components["schemas"]["ResolvedRates"];
const pct = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 4 });
const dayCount = new Intl.NumberFormat("ru-RU", { style: "unit", unit: "day", unitDisplay: "long" });

export function factPeriod([since, until]: readonly string[]) {
  if (!since || !until) return null;
  const end = date(until);
  const start = since.slice(0, 4) === until.slice(0, 4) ? date(since).slice(0, 5) : date(since);
  return ratesCopy.factPeriod(`${start}–${end}`, dayCount.format((Date.parse(until) - Date.parse(since)) / 86_400_000 + 1));
}

export function rateSource(source?: Origin | null) {
  if (!source) return ratesCopy.noData;
  const since = source.since ? date(source.since) : "";
  const until = source.until ? date(source.until) : "";
  const label = source.kind === "sku" && since && until
    ? source.label.replace(/ \d{2}\.\d{2}–\d{2}\.\d{2}$/, "")
    : source.label;
  if (since && until) return `${label} · ${since}–${until}`;
  if (since) return `${label} · ${ratesCopy.from} ${since}`;
  if (until) return `${label} · ${ratesCopy.until} ${until}`;
  return label;
}

export function rateRows(row: Rate) {
  return [
    { label: ratesCopy.commission, field: row.fees_pct, percent: true },
    { label: ratesCopy.logistics, field: row.logistics_per_unit },
    { label: ratesCopy.ads, field: row.ad_pct, percent: true },
    { label: ratesCopy.storage, field: row.storage_per_unit },
    { label: ratesCopy.cost, field: row.cost },
  ].map(({ label, field, percent }) => ({
    label,
    value: field ? (percent ? `${pct.format(Number(field.value))}\u00a0%` : money(Number(field.value))) : ratesCopy.noData,
    source: field?.source,
  }));
}

export function freezeRequest(rows: Rate[]) {
  return rows.flatMap(({ sku_id, provider, freeze_token }) => freeze_token ? [{ sku_id, provider, freeze_token }] : []);
}
