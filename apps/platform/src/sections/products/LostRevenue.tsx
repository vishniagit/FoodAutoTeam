import type { components } from "../../api/schema";
import { ExplainValue } from "../../explain/ExplainValue";
import { type ExplainRequest } from "../../explain/model";
import { ms1 } from "../../i18n/ms1";
import { FieldHelp } from "../../help/FieldHelp";
import { money } from "../../lib/format";

type Loss = components["schemas"]["LostRevenue"];
type Period = ExplainRequest["period"];
const units = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function lossRequest(period: Period | null | undefined, filters: ExplainRequest["filters"] = {}): ExplainRequest | undefined {
  if (period) return { source: "lost_revenue", metric: "amount", period, filters };
}

export function lossHint(value: Loss, finance: boolean) {
  return (finance ? value.amount.reason : value.units.reason) ||
    (value.excluded_offers ? `${ms1.missing}: карточек площадок ${value.excluded_offers}.` : undefined);
}

export function LossValue({ value, finance, request, marked = true, zeroHint, label = finance ? ms1.lost : ms1.lostUnits }: {
  value?: Loss | null;
  finance: boolean;
  request?: ExplainRequest;
  marked?: boolean;
  zeroHint?: string;
  label?: string;
}) {
  if (!value) return <span className="muted">{ms1.noData}</span>;
  const amount = finance ? value.amount.value : value.units.value;
  const reason = finance ? value.amount.reason : value.units.reason;
  const text = amount != null
    ? finance ? money(Number(amount)) : units.format(Number(amount))
    : (finance ? value.amount.reason : value.units.reason)?.startsWith(ms1.little)
      ? ms1.little : ms1.noData;
  if (amount == null && reason) return <FieldHelp title={label} text={reason} inline={ms1.missing} />;
  if (amount != null && Number(amount) === 0 && (zeroHint || value.excluded_offers)) return (
    <FieldHelp title={label} text={[lossHint(value, finance), zeroHint].filter(Boolean).join(" ")}
      inline={value.excluded_offers ? ms1.missing : text} />
  );
  return (
    <ExplainValue request={finance && amount != null ? request : undefined} label={label}
      attention={marked ? value.attention : undefined}>
      <span className={amount == null ? "muted" : "numeric"} title={lossHint(value, finance)}>{text}</span>
    </ExplainValue>
  );
}
