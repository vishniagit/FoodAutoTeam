import { DataWarning } from "../../ui/DataWarning";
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
        {t.loaded}: <DateValue value={data.loaded_at} time zone="Europe/Moscow" /> МСК
      </span>
      <span>
        {t.source}:{" "}
        {t.sources[data.source as keyof typeof t.sources] ?? t.noData}
      </span>
      <FreshnessBadge value={value} />
    </div>
  );
}

export function WarehouseReceipt({ value, settingsLink = false }: { value: unknown; settingsLink?: boolean }) {
  const data = record(value);
  const action = settingsLink
    ? <a href="/settings?tab=onec">{t.openSettings}</a>
    : <>{t.requestWarehouseStock} <a href="#onec-instructions">{t.instruction}</a></>;
  if (!data.loaded_at) return <DataWarning title={t.noWarehouseData} impact={t.noWarehouseImpact} action={action} />;

  const receipt = <span>
    {t.receivedStock} <DateValue value={data.loaded_at} time zone="Europe/Moscow" /> МСК.
  </span>;
  return <div className="stack">
    <div className="p27-receipt">
      {receipt}
      <span>{t.asOf}: <DateValue value={data.as_of} /></span>
      <FreshnessBadge value={value} />
    </div>
    {data.status !== "current" && <DataWarning title={t.attention} impact={t.oldWarehouseImpact} action={action} />}
  </div>;
}
