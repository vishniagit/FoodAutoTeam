import { useMoneyFormat } from "../settings/display-model";
import { AnimatedNumber } from "../../ui/AnimatedNumber";
import { Info } from "lucide-react";
import { toast } from "sonner";
import { formatPct } from "../../lib/format";
import { sales as t } from "./copy";
import { numeric, type Measure } from "./model";
const nf = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
export function Missing({
  reason = t.missingReason,
}: {
  reason?: string | null;
}) {
  const label = reason || t.missingReason;
  return (
    <button
      type="button"
      className="p5-missing muted"
      title={label}
      aria-label={label}
      onClick={() => toast.info(label)}
    >
      {t.missing}
      <Info size={12} />
    </button>
  );
}
export function Value({
  value,
  currency = false,
  percent = false,
  interactive = true,
}: {
  value?: Measure | null;
  currency?: boolean;
  percent?: boolean;
  interactive?: boolean;
}) {
  const money = useMoneyFormat();
  const n = numeric(value);
  return n === null ? (
    interactive ? <Missing reason={value?.reason} /> : <span className="muted" title={value?.reason ?? t.missingReason}>{t.missing}</span>
  ) : (
    <AnimatedNumber scope="kpi" value={n} format={v => currency ? money(v) : percent ? formatPct(v) : nf.format(v).replace(/-/g, "−")}/>
  );
}
