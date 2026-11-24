import { expect, it } from "vitest";
import { supplyRowRequest } from "./explain-row";

it("uses the clicked marketplace row and retains the turnover report period", () => {
  const row = {
    id: "sku", provider: "ozon", snapshot_on: "2026-11-23",
    offers: [{ external_sku: "ozon-sku" }, { external_sku: "ozon-sku-alt" }],
  };
  const scope = { view: "stock", provider: "all", days: 28, threshold: 90 };
  expect(supplyRowRequest("stock", row, scope, "Основной", 0)).toEqual({
    source: "supply", metric: "stock",
    period: { since: "2026-11-23", until: "2026-11-23" },
    filters: {
      ...scope, sku: "sku", row_provider: "ozon", snapshot_on: "2026-11-23",
      offers: ["ozon-sku", "ozon-sku-alt"], warehouse: "Основной", displayed: "0",
    },
  });
  const period = { since: "2026-10-01", until: "2026-10-31" };
  expect(supplyRowRequest("known_value", row, { ...scope, view: "turnover", period })?.period).toEqual(period);
});
