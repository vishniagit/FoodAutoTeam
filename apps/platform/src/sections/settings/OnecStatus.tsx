import { Badge } from "../../ui/primitives";
import { DateValue, record, text } from "../../ui/Operations";
import { p27 as t } from "../../i18n/p27";
import "./onec.css";

export function FreshnessBadge({ value, label }: { value: unknown; label?: string }) {
  const status = text(record(value).status, "no_data");
  return (
    <Badge
      tone={
        status === "current"
          ? "success"
          : status === "overdue"
            ? "serious"
            : status === "warning"
              ? "warning"
              : "neutral"
      }
    >
      {label ?? t.status[status as keyof typeof t.status] ?? t.status.no_data}
    </Badge>
  );
}
export function StockReceipt({ value }: { value: unknown }) {
  const data = record(value);
  return (
    <div className="p27-receipt">
      <span>
        {t.asOf}: <DateValue value={data.as_of} />
      </span>
      <span>
        {t.loaded}: <DateValue value={data.loaded_at} time />
      </span>
      <span>
        {t.source}:{" "}
        {t.sources[data.source as keyof typeof t.sources] ?? t.noData}
      </span>
      <FreshnessBadge value={value} />
    </div>
  );
}
