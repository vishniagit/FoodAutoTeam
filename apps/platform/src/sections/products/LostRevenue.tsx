import type { components } from "../../api/schema";
import { ExplainValue } from "../../explain/ExplainValue";
import { type ExplainRequest } from "../../explain/model";
import { ms1 } from "../../i18n/ms1";
import { money } from "../../lib/format";

type Loss = components["schemas"]["LostRevenue"];
type Period = ExplainRequest["period"];
const units = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function lossRequest(period: Period | null | undefined, filters: ExplainRequest["filters"] = {}): ExplainRequest | undefined {
  if (period) return { source: "lost_revenue", metric: "amount", period, filters };
}

export function lossHint(value: Loss, finance: boolean) {
  return (finance ? value.amount.reason : value.units.reason) ||
    (value.excluded_offers ? ms1.excluded(value.excluded_offers) : undefined);
}

export function LossValue({ value, finance, request, marked = true }: {
  value?: Loss | null;
  finance: boolean;
  request?: ExplainRequest;
  marked?: boolean;
}) {
  if (!value) return <span className="muted">{ms1.noData}</span>;
  const amount = finance ? value.amount.value : value.units.value;
  const label = finance ? ms1.lost : ms1.lostUnits;
  const text = amount != null
    ? finance ? money(Number(amount)) : units.format(Number(amount))
    : (finance ? value.amount.reason : value.units.reason)?.startsWith(ms1.little)
      ? ms1.little : ms1.noData;
  return (
    <ExplainValue request={finance && amount != null ? request : undefined} label={label}
      attention={marked ? value.attention : undefined}>
      <span className={amount == null ? "muted" : "numeric"} title={lossHint(value, finance)}>{text}</span>
    </ExplainValue>
  );
}
