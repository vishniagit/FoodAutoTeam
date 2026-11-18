import { describe, expect, it } from "vitest";
import { marketplaceGroup, marketplaceProvider, marketplaceRows, regionRowsU22, warehouseRows } from "./marketplace-model";

describe("U22 marketplace stock rows", () => {
  it("keeps every metric of the former WB and Ozon tabs in one product view", () => {
    const rows = marketplaceRows({
      wb: [{ id: "a", nm_id: "1", name: "A", stock: 10, to_buyers: 2, returning: 1, sold_wb: 5, sold_own: 3, daily: "2", cover_days: "5", ship: 4, availability_label: "в норме" }],
      ozon: [{ id: "a", external_sku: "9", name: "A", available: 20, incoming: 6, daily: "4", ship: 8, clusters: [{ cluster: "Казань", deficit: true }, { cluster: "Москва", deficit: false }] }],
      ym: [{ id: "a", provider: "ym", name: "A", available: 3, daily: "1", days: null, deficit_regions: [] }],
    });
    const [wb, ozon, ym] = rows;
    expect(wb).toMatchObject({ provider: "wb", stock: 10, to_buyers: 2, returning: 1, sold_mp: 5, sold_own: 3, days: "5", ship: 4, status_label: "в норме" });
    expect(ozon).toMatchObject({ provider: "ozon", stock: 20, incoming: 6, days: 5, ship: 8, deficit: "Казань" });
    expect(ym).toMatchObject({ provider: "ym", stock: 3, days: 3 });
    expect(new Set(rows.map((r) => r.id)).size).toBe(3);
  });
  it("splits Ozon into regions and stock into storage places", () => {
    expect(regionRowsU22([{ id: "a", external_sku: "9", clusters: [{ cluster: "Казань", available: 1 }, { cluster: "Москва", available: 2 }] }])).toHaveLength(2);
    const places = warehouseRows([{ id: "a", provider: "ym", daily: "1", regions: [{ name: "FBS · 1", available: 4 }, { name: "FBY · 2", available: 1 }] }]);
    expect(places.map((r) => r.warehouse)).toEqual(["FBS · 1", "FBY · 2"]);
    expect(places[0].days).toBeNull(); // the sales pace is not split by place
  });
  it("normalises switch values from the address", () => {
    expect(marketplaceProvider("ym")).toBe("ym");
    expect(marketplaceProvider("x")).toBe("all");
    expect(marketplaceGroup("regions")).toBe("regions");
    expect(marketplaceGroup(null)).toBe("products");
  });
});
