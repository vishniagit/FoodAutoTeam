import { p27 } from "../../i18n/p27";

export async function copyPrivateText(value: string): Promise<string> {
  try {
    await navigator.clipboard.writeText(value);
    return p27.copied;
  } catch {
    return p27.copyFailed;
  }
}

export function freshnessLabel(value: {
  status?: unknown;
  age_seconds?: unknown;
}) {
  if (value.status === "current") return p27.fresh;
  if (value.status !== "warning" && value.status !== "overdue")
    return undefined;
  const seconds = typeof value.age_seconds === "number" ? value.age_seconds : 0;
  const unit = seconds >= 86_400 ? "day" : seconds >= 3_600 ? "hour" : "minute";
  const divisor = unit === "day" ? 86_400 : unit === "hour" ? 3_600 : 60;
  const duration = new Intl.NumberFormat("ru-RU", {
    style: "unit",
    unit,
    unitDisplay: "long",
  });
  return p27.stale(duration.format(Math.floor(seconds / divisor)));
}
