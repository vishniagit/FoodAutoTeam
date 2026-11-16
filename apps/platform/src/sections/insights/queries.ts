import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { queryParams, retry, type Filters } from "./model";
export function useInsights(filters: Filters, sku?: string, enabled = true) {
  return useQuery({
    queryKey: ["platform", "insights", filters, sku ?? "all"],
    enabled,
    queryFn: () =>
      sku
        ? result(
            api.GET("/v3/insights/sku/{sku_id}", {
              params: { path: { sku_id: sku }, query: queryParams(filters) },
            }),
          )
        : result(
            api.GET("/v3/insights", {
              params: { query: queryParams(filters) },
            }),
          ),
    retry,
    retryDelay: 2000,
    staleTime: 60_000,
  });
}
