import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { components } from "../api/schema";
import { result } from "../shell/model";
import { AttentionMark } from "../ui/Attention";
import { explainCopy as t } from "./copy";

type Source = components["schemas"]["StaleSource"]["source"];
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function useSourceHealth(enabled = true) {
  return useQuery({
    queryKey: ["platform", "health"],
    queryFn: () => result(api.GET("/v3/health")),
    enabled,
    staleTime: 60_000,
    refetchInterval: 60_000,
  });
}

export function SourceFreshness({ kinds, providers }: { kinds: readonly Source[]; providers?: string[] }) {
  const health = useSourceHealth(kinds.length > 0);
  const warnings = health.data?.stale_sources?.filter((entry) =>
    kinds.includes(entry.source) && (!entry.provider || !providers?.length || providers.includes(entry.provider)),
  );
  if (!warnings?.length) return null;
  return (
    <div className="explain-freshness" role="status">
      <AttentionMark level="critical">{t.stale}</AttentionMark>
      <ul className="explain-list">
        {warnings.map(({ source, provider, reason, age_days, limit_days }, index) => (
          <li key={`${source}-${provider}-${index}`}>
            {provider ? `${t.providers[provider]} · ` : ""}{t.sources[source]} · {
              reason === "failed" ? t.syncFailed
                : t.age(decimal.format(Number(age_days)), decimal.format(Number(limit_days)))
            }
          </li>
        ))}
      </ul>
    </div>
  );
}
