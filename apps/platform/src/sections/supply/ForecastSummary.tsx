import { ExplainValue } from "../../explain/ExplainValue";
import { attentionOf } from "../../explain/model";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Card } from "../../ui/primitives";
import { a7 } from "../insights/analyses-copy";
import { amount } from "../insights/model";
export function ForecastSummary({
  period,
  provider,
}: {
  period: string;
  provider: "all" | "wb" | "ozon" | "ym";
}) {
  const query = useQuery({
    queryKey: ["platform", "supply", "forecast", period, provider],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/forecast", {
          params: { query: { period, provider } },
          signal,
        }),
      ),
  });
  return (
    <Card title={a7.forecast}>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data && (
        <>
          {query.data.revenue !== null && (
            <p>
              {a7.forecast}: <ExplainValue request={query.data.period ? {
                source: "supply", metric: "revenue", period: query.data.period, filters: { view: "forecast", provider },
              } : undefined}>{amount(query.data.revenue, "₽")}</ExplainValue>
            </p>
          )}
          <p>
            {a7.ending(query.data.ending_days ?? 14)}: <ExplainValue request={query.data.period ? {
              source: "supply", metric: "ending", period: query.data.period, filters: { view: "forecast", provider },
            } : undefined} attention={attentionOf(query.data.attention)}>{query.data.ending ?? a7.unavailable}</ExplainValue>
          </p>
          {query.data.revenue !== null && (
            <p className="muted" title={a7.formula}>
              {query.data.formula}
            </p>
          )}
          <p className="muted">{query.data.reason}</p>
        </>
      )}
    </Card>
  );
}
