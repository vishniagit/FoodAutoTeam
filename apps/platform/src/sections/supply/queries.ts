import { api } from "../../api/client";
import { result } from "../../shell/model";
import { record } from "../../ui/Operations";
import type { Tab } from "./model";
export const supplyKey = ["platform", "supply"] as const;
export async function load(
  tab: Tab,
  provider: "all" | "wb" | "ozon" | "ym",
  days: number,
  signal: AbortSignal,
  period = "30d",
  threshold = 90,
) {
  const path = {
    replenishment: "/v3/supply/replenishment",
    stock: "/v3/supply/stock",
    warehouse: "/v3/supply/warehouse",
    fulfillment: "/v3/supply/warehouse",
    wb: "/v3/supply/wb",
    stuck: "/v3/supply/stuck",
    turnover: "/v3/supply/turnover",
    regions: "/v3/supply/ozon-regions",
    orders: "/v3/supply/orders",
    suppliers: "/v3/supply/suppliers",
    lots: "/v3/supply/lots",
  } as const;
  if (tab === "suppliers")
    return {
      data: {
        items: (await result(api.GET(path.suppliers, { signal }))).items,
      },
      reason: null,
    };
  const data = await result(
    api.GET(path[tab], { params: { query: { provider, days, period, threshold } }, signal }),
  );
  return { data: record(data.data), reason: data.reason };
}
