import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { snapshotRefresh } from "../../api/resilience";
import { result } from "../../shell/model";
import { queryParams, type Filters } from "./model";
export function useInsights(filters: Filters, sku?: string, enabled = true) {
  return useQuery({
    ...snapshotRefresh,
    queryKey: ["platform", "insights", filters, sku ?? "all"],
    enabled,
    queryFn: ({ signal }) =>
      sku
        ? result(
            api.GET("/v3/insights/sku/{sku_id}", {
              params: { path: { sku_id: sku }, query: queryParams(filters) },
              signal,
            }),
          )
        : result(
            api.GET("/v3/insights", {
              params: { query: queryParams(filters) },
              signal,
            }),
          ),
    staleTime: 60_000,
  });
}
