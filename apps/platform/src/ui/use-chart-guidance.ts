import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { getMe, result, sessionKey } from "../shell/model";
import type { components } from "../api/schema";
export type Guidance = components["schemas"]["ChartGuidance"];
export function useChartGuidance(
  period?: [string, string],
  metric: "revenue" | "before_tax" = "revenue",
  provider: "all" | "wb" | "ozon" | "ym" = "all",
) {
  const { data: me } = useQuery({
    queryKey: sessionKey,
    queryFn: getMe,
    staleTime: 60_000,
  });
  return useQuery({
    queryKey: [
      "chart-guidance",
      me?.tenant_id,
      me?.id,
      period,
      metric,
      provider,
    ],
    queryFn: () =>
      result(
        api.POST("/v3/reports/chart-guidance", {
          body: {
            period: { since: period![0], until: period![1] },
            metric,
            provider,
          },
        }),
      ),
    enabled:
      !!period &&
      !!me?.permissions.includes("finance.read") &&
      !!me?.permissions.includes("reports.read"),
    staleTime: 60_000,
  });
}
