import { DataWarning } from "../../ui/DataWarning";
import { date } from "../../lib/format";
import { providerName } from "./model";

export const provisionalLabel = "Последние дни ещё загружаются";

export function ProvisionalDays({ points }: {
  points: readonly { day: string; provider: string; provisional?: boolean }[];
}) {
  const bounds = new Map<string, [string, string]>();
  for (const { day, provider, provisional } of points) {
    if (!provisional) continue;
    const [first, last] = bounds.get(provider) ?? [day, day];
    bounds.set(provider, [day < first ? day : first, day > last ? day : last]);
  }
  if (!bounds.size) return null;
  return <DataWarning title={provisionalLabel} impact={<>{Array.from(bounds, ([provider, [first, last]]) =>
    `${provider === "all" ? "по площадкам" : providerName(provider)} · ${date(first)}${first === last ? "" : ` – ${date(last)}`}`,
  ).join(", ")}. Значения за эти дни могут измениться.</>}
    action={<>Проверьте итог после загрузки. <a href="/settings?tab=integrations">Статус загрузки</a></>} />;
}
