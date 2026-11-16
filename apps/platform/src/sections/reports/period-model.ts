import type { Query } from "./model";
import { russianDate } from "../../ui/PeriodPicker";
import { u } from "./ui-copy";
export type Period = Query["period"];
export type Rule = NonNullable<Period["relative"]>;
const iso = (date: Date) => date.toISOString().slice(0, 10);
/** Same Moscow calendar rules as ReportPeriod. The server remains authoritative. */
export function resolvePeriod(value: Period, now = new Date()): Period {
  const rule = value.relative;
  if (!rule || rule === "dashboard") return value;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  const n = (type: string) => Number(parts.find((p) => p.type === type)!.value);
  const year = n("year"),
    month = n("month") - 1,
    day = n("day");
  const today = new Date(Date.UTC(year, month, day));
  let since = today,
    until = today;
  if (rule === "yesterday" || rule.startsWith("last_")) {
    until = new Date(Date.UTC(year, month, day - 1));
    since = new Date(
      Date.UTC(
        year,
        month,
        day - (rule === "yesterday" ? 1 : Number(rule.split("_")[1])),
      ),
    );
  } else if (rule === "current_month")
    since = new Date(Date.UTC(year, month, 1));
  else if (rule === "previous_month") {
    since = new Date(Date.UTC(year, month - 1, 1));
    until = new Date(Date.UTC(year, month, 0));
  } else if (rule === "current_quarter")
    since = new Date(Date.UTC(year, Math.floor(month / 3) * 3, 1));
  else if (rule === "previous_quarter") {
    since = new Date(Date.UTC(year, Math.floor(month / 3) * 3 - 3, 1));
    until = new Date(Date.UTC(year, Math.floor(month / 3) * 3, 0));
  } else if (rule === "year_to_date") since = new Date(Date.UTC(year, 0, 1));
  else if (rule === "previous_year") {
    since = new Date(Date.UTC(year - 1, 0, 1));
    until = new Date(Date.UTC(year - 1, 11, 31));
  }
  return { since: iso(since), until: iso(until), relative: rule };
}
export function rulePeriod(rule: Rule, now = new Date()): Period {
  return resolvePeriod(
    { since: iso(now), until: iso(now), relative: rule },
    now,
  );
}
export function periodSummary(value: Period | null | undefined): string {
  if (!value) return u.reportPeriods;
  return value.relative
    ? u.periods[value.relative]
    : `${russianDate(value.since)} — ${russianDate(value.until)}`;
}
export function validPeriod(value: Period | null | undefined): boolean {
  if (!value) return true;
  const days = (Date.parse(value.until) - Date.parse(value.since)) / 86400000;
  return Number.isFinite(days) && days >= 0 && days <= 732;
}
