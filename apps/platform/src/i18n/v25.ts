/** V25: «Мой день» wording — profit period, «needs action» marks, sync problems. */
const months = [
  "январь", "февраль", "март", "апрель", "май", "июнь",
  "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
];

/** «2026-10» → «октябрь» (the year only when it is not the current one). */
export function monthName(month: string, today = new Date()) {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) return month;
  const name = months[Number(match[2]) - 1] ?? month;
  return Number(match[1]) === today.getFullYear() ? name : `${name} ${match[1]}`;
}

export const v25 = {
  /** Under the value: the month it is for (the other tiles are 30 days). */
  profitPeriod: (month: string) => `за ${monthName(month)}`,
  /** One short line under the tile; the full reason is in its tooltip and on the P&L page. */
  profitPreliminary: (reason: string | null | undefined) =>
    reason && /не завершён|ещё идёт/i.test(reason)
      ? "Предварительно: месяц ещё идёт"
      : "Предварительно: месяц не закрыт",
  profitReason: (reason: string | null | undefined) =>
    reason || "Месяц не закрыт: суммы могут измениться",
  profitFinal: (month: string) => `Месяц ${monthName(month)} закрыт`,
  profitWhy:
    "P&L считается по календарным месяцам, а не за 30 дней: расходы компании, налоги и закрытие месяца бывают только помесячно. Поэтому здесь последний месяц, а соседние плитки — за 30 дней.",
  loss: "Убыток",
  overdue: "Просрочены",
  outOfStock: "Срочно",
  drop: "Падение",
  urgent: "срочно",
  syncFailed: (what: string[]) => `ошибка загрузки ${what.join(", ")}`,
  syncStale: "больше суток без обновления",
  syncMissing: "нет успешной загрузки",
};
