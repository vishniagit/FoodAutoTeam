import { describe, expect, it } from "vitest";
import {
  actionPayload,
  breakdownSeries,
  filters,
  numeric,
  seriesFor,
  validRange,
} from "./model";
const measure = (value: string | null, complete = true) => ({
  value,
  complete,
});
describe("P5 live projections", () => {
  it("keeps unknown and incomplete cells unknown, including known subtotals", () => {
    expect(numeric({ ...measure(null, false), known_value: "42" })).toBeNull();
    expect(numeric(measure("0"))).toBe(0);
    for (const value of ["", "NaN", "Infinity"])
      expect(numeric(measure(value))).toBeNull();
    expect(numeric(measure("10", false))).toBeNull();
  });
  it("uses fixed marketplace order and preserves gaps instead of zero", () => {
    const data = seriesFor([
      { day: "2026-10-02", provider: "ym", metrics: { revenue: measure("2") } },
      { day: "2026-10-01", provider: "wb", metrics: { revenue: measure("3") } },
    ]);
    expect(data.labels).toEqual(["2026-10-01", "2026-10-02"]);
    expect(data.series.map((s) => s.id)).toEqual(["wb", "ym"]);
    expect(data.series[0].values).toEqual([3, null]);
    expect(data.series[1].values).toEqual([null, 2]);
  });
  it("adapts backend breakdowns without recalculating money", () => {
    expect(
      breakdownSeries(
        [
          {
            dimensions: { category: "Чай", provider: "ozon" },
            provisional: false,
            metrics: { revenue: measure("100.01") },
          },
        ],
        "category",
      ).series[0].values,
    ).toEqual([100.01]);
  });
  it("validates inclusive custom ranges, leap days and dates", () => {
    expect(validRange("2026-10-01", "2026-10-31")).toBe(true);
    expect(validRange("2024-01-01", "2024-12-31")).toBe(true);
    expect(validRange("2026-02-30", "2026-03-01")).toBe(false);
    expect(validRange("2026-11-02", "2026-11-01")).toBe(false);
    expect(validRange("2024-01-01", "2025-01-01")).toBe(false);
  });
  it("restores defaults for older prefs", () => {
    expect(filters()).toEqual({
      period: "30d",
      provider: "all",
      compare: "none",
    });
  });
  it("keeps native WB before and never invents promotion participation", () => {
    const context = {
      external_sku: "123",
      before: { price: "110", discount: 10 },
    };
    expect(
      actionPayload(context, "price", "120", "10", "", "", "").before,
    ).toEqual(context.before);
    expect(
      actionPayload(context, "promo_join", "110", "10", "50", "90", "").before,
    ).toEqual({});
    expect(actionPayload(context, "price", "120", "10", "", "", "").price).toBe(
      "120",
    );
  });
});
