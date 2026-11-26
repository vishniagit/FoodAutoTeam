import { describe, expect, it } from "vitest";
import {
  chartData,
  moveWidget,
  numeric,
  period,
  type Metric,
  type Result,
} from "./model";
const metric = (value: string | null, complete = true): Metric => ({
  value,
  known_value: value,
  complete,
  reason: null,
});
describe("report presentation", () => {
  it("never plots an incomplete known subtotal as an exact number", () => {
    expect(numeric(metric("100", false))).toBeNull();
    expect(numeric(metric(null, false))).toBeNull();
    expect(numeric(metric("0"))).toBe(0);
  });
  it("preserves a missing marketplace month and stable provider identity", () => {
    const data = {
      rows: [
        {
          dimensions: { month: "2026-09-01", provider: "ozon" },
          metrics: { revenue: metric("10") },
        },
        {
          dimensions: { month: "2026-10-01", provider: "wb" },
          metrics: { revenue: metric("5") },
        },
      ],
    } as Pick<Result, "rows">;
    const chart = chartData(data, "revenue");
    expect(chart.labels).toEqual(["09.2026", "10.2026"]);
    expect(chart.series).toEqual([
      { id: "wb", label: "WB", values: [null, 5] },
      { id: "ozon", label: "Ozon", values: [10, null] },
    ]);
  });
  it("does not collapse additional dimensions or sum money on the client", () => {
    const data = {
      sku_names: { one: "Название из матрицы", two: "Название из матрицы" },
      rows: [
        {
          dimensions: { month: "2026-09-01", provider: "wb", sku: "one" },
          metrics: { revenue: metric("1") },
        },
        {
          dimensions: { month: "2026-09-01", provider: "wb", sku: "two" },
          metrics: { revenue: metric("2") },
        },
      ],
    } as Pick<Result, "rows" | "sku_names">;
    const chart = chartData(data, "revenue");
    expect(chart.values).toEqual([1, 2]);
    expect(chart.series).toBeUndefined();
    expect(chart.labels).toEqual([
      "09.2026 · WB · Название из матрицы",
      "09.2026 · WB · Название из матрицы",
    ]);
    expect(new Set(chart.pointIds).size).toBe(2);
  });
  it("uses full months, explicit ranges and closed-day quick periods", () => {
    expect(period("2024-02")).toEqual({
      since: "2024-02-01",
      until: "2024-02-29",
    });
    expect(period("2026-09-01:2026-10-31")).toEqual({
      since: "2026-09-01",
      until: "2026-10-31",
    });
    expect(period("7d", new Date("2026-11-15T12:00:00Z"))).toEqual({
      since: "2026-11-08",
      until: "2026-11-14",
    });
  });
  it("keeps drag positions within the server grid", () => {
    expect(
      moveWidget({ report_id: "r", width: 6, x: 0, y: 0, height: 4 }, 100, -10),
    ).toEqual({
      report_id: "r",
      width: 6,
      height: 4,
      x: 6,
      y: 0,
    });
  });
});
it("defaults to the last full Moscow month, including a year boundary", async () => {
  const { lastFullMonth } = await import("./model");
  expect(lastFullMonth(new Date("2026-11-15T12:00:00Z"))).toEqual({
    since: "2026-10-01",
    until: "2026-10-31",
  });
  expect(lastFullMonth(new Date("2026-12-31T22:00:00Z"))).toEqual({
    since: "2026-12-01",
    until: "2026-12-31",
  });
});
