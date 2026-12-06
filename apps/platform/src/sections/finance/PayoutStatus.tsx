import { DrillLink } from "../../experience/Navigation";
import { date } from "../../lib/format";
import { DataWarning } from "../../ui/DataWarning";
import { f } from "./copy";
import { text, type Data } from "./model";
import { Value } from "./shared";
import { bank } from "../../i18n/bank";

export const payoutCopy = {
  waitingTotal: "Ждём от площадок",
  expectedOn: "Ожидаемая дата",
  unreconciled: "Не сверено",
  bankMissing: "Банковская выписка ещё не загружена",
  bankImpact: "Ожидаемые выплаты пока не подтверждены банковскими операциями из выписки.",
  bankAction: "Добавить счёт и загрузить выписку в «Импорте и источниках»",
  forecast: "Ожидается от площадок",
  forecastBasis: "По графику выплат, не подтверждено банком.",
  noAccount: "Счёт не задан",
  forecastNet: "Общий итог движений по прогнозу",
};

export function payoutTotals(rows: Data[]) {
  const waiting = rows.filter((row) => row.state === "waiting");
  const unreconciled = rows.filter((row) => row.state === "unreconciled");
  const sum = (items: Data[]) => items.reduce((total, row) =>
    total + Math.round(Number(row.open_amount ?? 0) * 100), 0) / 100;
  return {
    waiting,
    waitingAmount: sum(waiting),
    unreconciled,
    unreconciledAmount: sum(unreconciled),
    earliestUnreconciled: unreconciled.map((row) => text(row.expected_on, "")).sort()[0],
  };
}

export function PayoutBankWarning({ missing }: { missing: boolean }) {
  return missing && (
    <DataWarning title={payoutCopy.bankMissing} impact={payoutCopy.bankImpact}
      action={<DrillLink href={bank.href} title={payoutCopy.bankAction} />} />
  );
}

export function Unreconciled({ rows }: { rows: Data[] }) {
  const { unreconciled, unreconciledAmount, earliestUnreconciled } = payoutTotals(rows);
  const form = new Intl.PluralRules("ru-RU").select(unreconciled.length);
  const noun = form === "one" ? "выплата" : form === "few" ? "выплаты" : "выплат";
  return unreconciled.length > 0 && (
    <p>{payoutCopy.unreconciled}: {unreconciled.length} {noun} на <Value value={unreconciledAmount} />
      {earliestUnreconciled && ` с ${date(earliestUnreconciled)}`}
    </p>
  );
}

export function PayoutReceived({ row }: { row: Data }) {
  return <Value value={row.difference == null ? null : row.received} reason={text(row.reason, f.payoutMissing)} />;
}
