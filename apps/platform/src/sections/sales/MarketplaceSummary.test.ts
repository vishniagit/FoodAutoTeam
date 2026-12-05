import { describe, expect, it } from "vitest";
import {
  change,
  pointChange,
  dailyValues,
  days,
  rankProducts,
  returnRate,
  rubles,
} from "./MarketplaceSummary";

const row = (key: string, name: string, net: string, sold: number, back: number, product_id: string | null) => ({
  key, name, article: "", product_id, sales_quantity: sold, returns_quantity: back,
  sales_amount: net, returns_amount: "0", net_amount: net, returns_share: null,
});
const source = (provider: string, rows: ReturnType<typeof row>[]) => ({
  provider, complete: true, rows, daily: [], totals: null, notes: "",
});

describe("H18 marketplace summary", () => {
  it("lists every day of the period and fills days without sales", () => {
    expect(days("2026-10-30", "2026-11-02")).toEqual([
      "2026-10-30", "2026-10-31", "2026-11-01", "2026-11-02",
    ]);
    const daily = [{ day: "2026-10-31", sales_quantity: 2, returns_quantity: 0, sales_amount: "10", returns_amount: "0", net_amount: "10" }];
    const range = days("2026-10-30", "2026-10-31");
    expect(dailyValues(range, daily, true, (d) => d.sales_quantity)).toEqual([0, 2]);
    expect(dailyValues(range, daily, false, (d) => d.sales_quantity)).toEqual([null, 2]);
  });
  it("merges a product across marketplaces and keeps unlinked rows apart", () => {
    const ranked = rankProducts(
      [
        source("wb", [row("1", "Зефир", "100", 3, 1, "s1"), row("2", "Без связи", "5", 1, 0, null)]),
        source("ozon", [row("9", "Зефир — Ozon", "50", 2, 0, "s1")]),
      ],
      "all",
    );
    expect(ranked.find((r) => r.productId === "s1")).toMatchObject({ net: 150, sold: 5, returned: 1, providers: ["wb", "ozon"] });
    expect(ranked).toHaveLength(2);
    expect(rankProducts([source("wb", [row("1", "Зефир", "100", 3, 1, "s1")])], "ozon")).toEqual([]);
  });
  it("computes rates and changes without inventing a baseline", () => {
    expect(returnRate({ sold: 40, returned: 2, sales: 0, net: 0 })).toBe(5);
    expect(returnRate({ sold: 0, returned: 2, sales: 0, net: 0 })).toBeNull();
    expect(change(110, 100)).toBeCloseTo(10);
    expect(change(110, 0)).toBeNull();
    expect(change(110, undefined)).toBeNull();
    expect(rubles(-1234)).toMatch(/^−1\s234 ₽$/);
  });
});

it("reports a difference in percentage points when the earlier share is zero", () => {
  expect(pointChange(0.7, 0)).toBe("+0,7 п.п.");
  expect(pointChange(1, 1.7)).toBe("−0,7 п.п.");
});
