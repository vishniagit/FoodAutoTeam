import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import type { Filters } from "./model";
export function useOverview(filters: Filters) {
  return useQuery({
    queryKey: ["platform", "sales", "overview", filters],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/sales/overview", { params: { query: filters }, signal }),
      ),
    staleTime: 60_000,
  });
}
export function useTrends(filters: Filters) {
  return useQuery({
    queryKey: ["platform", "sales", "trends", filters],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/sales/trends", { params: { query: filters }, signal }),
      ),
    staleTime: 60_000,
  });
}
