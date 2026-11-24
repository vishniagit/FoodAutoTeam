import { money } from "../../lib/format";

/** U22: plain-language anomaly rows — what happened, how unusual, what to do. Text only; row layout is shared. */
export type AnomalyItem = {
  kind: string;
  object: string;
  metric: string;
  value: string;
  expected: string;
  z?: number | null;
  day: string;
  href: string;
};

export const anomalyCopy = {
  intro:
    "Резкий скачок или падение — день, когда продажи, выручка, остаток или расход товара ушли далеко от обычного уровня. Платформа проверяет это каждый день сама.",
  methodTitle: "Как считается «обычно» и важность",
  method: [
    "Продажи и выручка: «обычно» — среднее за 28 предыдущих дней товара на площадке. Резким считается день, который отличается от среднего больше чем на 3 стандартных отклонения; от 5 — «сильное отклонение».",
    "Остаток: товар продавался, а остаток на площадке стал 0 — «обычно» здесь остаток накануне. Это всегда срочно.",
    "Расходы: месяц больше 20 000 ₽ и минимум вдвое выше среднего за 3 прошлых месяца.",
    "Товары с продажами меньше 5 шт. в день и неполные дни не проверяются, чтобы не было ложных тревог.",
  ],
  whyHint: "ИИ разбирает пять главных скачков и падений последнего дня и предлагает, что сделать",
  task: "Задача",
  urgent: "срочно",
  strong: "сильное отклонение",
  notable: "заметное отклонение",
  replenish: "Пополнить",
  openStock: "Открыть остатки SKU",
  open: "Открыть",
  expenses: "К расходам",
};

/** V25: out of stock and drops need action; growth and expense spikes stay uncoloured. */
export type AnomalyAttention = "critical" | "serious" | undefined;

const providers: Record<string, string> = { wb: "WB", ozon: "Ozon", ym: "ЯМ" };
const units = (v: string) => new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(Number(v));

export function describeAnomaly(item: AnomalyItem, canReplenish: boolean) {
  const match = /^(.*) · (wb|ozon|ym)$/.exec(item.object);
  const name = match ? match[1] : item.object,
    provider = match ? providers[match[2]] : "";
  const sku = new URL(item.href, "https://platform.invalid").searchParams.get("sku");
  const value = Number(item.value),
    expected = Number(item.expected);
  if (item.kind === "stockout" || item.metric === "stock")
    return {
      name,
      event: `Остаток ${provider} упал до 0 (накануне ${units(item.expected)} шт.)`,
      title: `Остаток ${provider} упал до 0 (накануне ${units(item.expected)} шт.): ${name}`,
      action: canReplenish ? "пополнить поставку или проверить связь карточки" : "проверить остаток и связь карточки",
      severity: anomalyCopy.urgent,
      attention: "critical" as AnomalyAttention,
      basis: "Товар продавался, а остаток на площадке закончился",
      href: `/supply?${new URLSearchParams({
        tab: canReplenish ? "replenishment" : "stock",
        ...(sku ? { selected: sku } : {}),
        ...(!canReplenish && match ? { provider: match[2] } : {}),
      })}`,
      go: canReplenish ? anomalyCopy.replenish : anomalyCopy.openStock,
    };
  if (item.metric === "expense") {
    const ratio = expected > 0 ? new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(value / expected) : null;
    return {
      name: `Расход «${name}»`,
      event: `За месяц ${money(value)} — ${ratio ? `в ${ratio} раза больше` : "больше"} обычных ${money(expected)}`,
      title: `Расход «${name}» за месяц ${money(value)} — ${ratio ? `в ${ratio} раза больше` : "больше"} обычных ${money(expected)}`,
      action: "проверить платежи и статью расхода",
      severity: expected > 0 && value / expected >= 3 ? anomalyCopy.strong : anomalyCopy.notable,
      attention: undefined as AnomalyAttention,
      basis: "Обычно — среднее за 3 прошлых месяца",
      href: item.href,
      go: anomalyCopy.expenses,
    };
  }
  const up = value > expected;
  const revenue = item.metric === "revenue";
  const amount = revenue ? money(value) : `${units(item.value)} шт.`,
    usual = revenue ? money(expected) : `${units(item.expected)} шт.`;
  const event = `${revenue ? "Выручка" : "Продажи"} ${provider} ${up ? "выросли" : "упали"} до ${amount} за день при обычных ${usual}`;
  return {
    name,
    event,
    title: `${revenue ? "Выручка" : "Продажи"} ${provider} ${up ? "выросли" : "упали"} до ${amount} за день при обычных ${usual}: ${name}`,
    action: up
      ? "проверить остаток, чтобы хватило, и закрепить причину роста"
      : "проверить цену, остаток, рекламу и карточку",
    severity: Math.abs(item.z ?? 0) >= 5 ? anomalyCopy.strong : anomalyCopy.notable,
    attention: (up ? undefined : Math.abs(item.z ?? 0) >= 5 ? "critical" : "serious") as AnomalyAttention,
    basis: "Обычно — среднее за 28 предыдущих дней",
    href: item.href,
    go: anomalyCopy.open,
  };
}
