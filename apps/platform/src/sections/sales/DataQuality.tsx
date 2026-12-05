import { useSourceHealth } from "../../explain/SourceFreshness";
import { explainCopy } from "../../explain/copy";
import { date } from "../../lib/format";
import { DataWarning } from "../../ui/DataWarning";
import { DateValue } from "../../ui/Operations";
import { sales as t } from "./copy";
import { providerName } from "./model";

const integrations = "/settings?tab=integrations";

export function SalesFreshness({ prices, sales, provider }: { prices?: boolean; sales?: boolean; provider?: string }) {
  const health = useSourceHealth(Boolean(prices || sales));
  const warnings = health.data?.stale_sources?.filter(entry =>
    ((prices && entry.source === "prices") || (sales && entry.source === "sales")) &&
    (!entry.provider || !provider || provider === "all" || entry.provider === provider),
  ) ?? [];
  return warnings.map(({ source, provider, reason, last_success_at }, index) => (
    <DataWarning key={`${source}-${provider}-${index}`}
      title={`${t.stale}${reason === "failed" ? ` · ${t.syncFailed}` : ""}`}
      impact={<>{explainCopy.sources[source]}{provider && ` · ${providerName(provider)}`}. {last_success_at
        ? <>{t.lastSync} <DateValue value={last_success_at} time zone="Europe/Moscow" />.</>
        : `${t.noSuccessfulSync}.`} {source === "prices" ? t.stalePriceImpact : t.staleSalesImpact}</>}
      action={<a href={integrations}>{t.checkSync}</a>}
    />
  ));
}

export function missingDates(labels: readonly string[], series: readonly { values: readonly (number | null)[] }[]) {
  return series.length ? labels.filter((_, index) => series.some(line => line.values[index] == null)) : [];
}

export function SalesGaps({ days, details }: { days?: string[]; details?: string }) {
  if (!days?.length && !details) return null;
  const shown = days?.slice(0, 7).map(date).join(", ");
  return <DataWarning
    title={t.incomplete}
    impact={<>{shown && <>{t.missingDates(shown, (days?.length ?? 0) - 7)} </>}{details} {t.incompleteImpact}</>}
    action={<>{t.incompleteAction} <a href={integrations}>{t.checkSync}</a></>}
  />;
}
