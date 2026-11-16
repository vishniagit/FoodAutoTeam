import { unitSync as t } from "./unit-sync-copy";

export function unitSyncTime(value: unknown) {
  if (
    typeof value !== "string" ||
    !value ||
    !Number.isFinite(Date.parse(value))
  )
    return null;
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Europe/Moscow",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function UnitSyncTime({ value }: { value: unknown }) {
  const formatted = unitSyncTime(value);
  return formatted ? (
    <time dateTime={String(value)} title={t.moscowTime}>
      {formatted}
    </time>
  ) : (
    <span title={t.nothing}>—</span>
  );
}
