import { date } from "../../lib/format";
const relative = new Intl.RelativeTimeFormat("ru", { numeric: "auto" });
export function projectAge(value: string, now = Date.now()): string {
  const elapsed = Math.max(0, now - new Date(value).getTime());
  if (!Number.isFinite(elapsed)) return date(value);
  if (elapsed < 60_000) return relative.format(0, "minute");
  if (elapsed < 3_600_000)
    return relative.format(-Math.floor(elapsed / 60_000), "minute");
  if (elapsed < 86_400_000)
    return relative.format(-Math.floor(elapsed / 3_600_000), "hour");
  if (elapsed < 604_800_000)
    return relative.format(-Math.floor(elapsed / 86_400_000), "day");
  return date(value);
}
