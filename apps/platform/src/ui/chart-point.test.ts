import { describe, expect, it } from "vitest";
import { defaults, prepareChart, type ChartDataset } from "./chart-model";
import { chartPoint } from "./chart-point";
import { chartDestination } from "../experience/chart-destination";
const period: [string, string] = ["2026-10-01", "2026-10-31"];
const data: ChartDataset = {
  labels: ["01.10.2026", "02.10.2026", "03.10.2026"],
  unit: "₽",
  series: [
    { id: "wb", label: "WB", values: [1, null, 3] },
    { id: "ozon", label: "Ozon", values: [4, 5, 6] },
  ],
};
describe("chart drill context", () => {
  it("keeps the visible marketplace and clipped weekly dates after hiding a series", () => {
    const prepared = prepareChart(data, {
      ...defaults,
      hidden: ["wb"],
      grain: "week",
    });
    const point = chartPoint(prepared, 0, 0)!;
    expect(point.provider).toBe("ozon");
    expect(point.period).toEqual(["2026-10-01", "2026-10-03"]);
    expect(chartDestination("/sales", point, period)).toBe(
      "/sales?period=2026-10-01%3A2026-10-03&provider=ozon",
    );
  });
  it("expands monthly source labels to the full source month", () => {
    const prepared = prepareChart(
      {
        labels: ["10.2026"],
        unit: "₽",
        series: [{ id: "wb", label: "WB", values: [100] }],
      },
      { ...defaults, grain: "month" },
    );
    expect(chartPoint(prepared, 0, 0)?.period).toEqual([
      "2026-10-01",
      "2026-10-31",
    ]);
  });
  it("rejects a gap, invisible waterfall helper and stale event indices, but accepts zero", () => {
    const prepared = prepareChart(
      { ...data, series: [{ id: "wb", label: "WB", values: [0, null, 3] }] },
      defaults,
    );
    expect(chartPoint(prepared, 0, 0)?.provider).toBe("wb");
    expect(chartPoint(prepared, 1, 0)).toBeNull();
    expect(chartPoint(prepared, 0, -1)).toBeNull();
    expect(chartPoint(prepared, 20, 0)).toBeNull();
  });
  it("retains SKU identities after ranking even when names repeat, and never opens Other as a SKU", () => {
    const prepared = prepareChart(
      {
        labels: ["Один", "Один", "Три"],
        pointIds: ["sku-a", "sku-b", "sku-c"],
        unit: "шт.",
        series: [{ id: "total", label: "Штуки", values: [2, 100, 5] }],
      },
      { ...defaults, breakdown: "products", top: 1 },
    );
    const point = { ...chartPoint(prepared, 0, 0)!, breakdown: "products" };
    expect(point.pointId).toBe("sku-b");
    expect(chartDestination("/products", point, period, "ym")).toContain(
      "/products/sku-b?",
    );
    const other = { ...chartPoint(prepared, 1, 0)!, breakdown: "products" };
    expect(other.pointId).toBeUndefined();
    expect(chartDestination("/products", other, period)).toMatch(
      /^\/products\?/,
    );
  });
  it("carries category identity and the equal previous comparison window", () => {
    const category = prepareChart(
      {
        labels: ["Название"],
        pointIds: ["Еда & чай"],
        unit: "₽",
        series: [{ id: "ym", label: "ЯМ", values: [10] }],
      },
      defaults,
    );
    const point = { ...chartPoint(category, 0, 0)!, breakdown: "categories" };
    const url = new URL(
      chartDestination("/products", point, period),
      "https://platform.invalid",
    );
    expect(url.searchParams.get("category")).toBe("Еда & чай");
    expect(url.searchParams.get("provider")).toBe("ym");
    const compared = prepareChart(
      {
        ...data,
        series: [
          {
            id: "wb",
            label: "WB",
            values: [1, 2, 3],
            previousValues: [4, 5, 6],
          },
        ],
      },
      { ...defaults, compare: "previous" },
    );
    expect(chartPoint(compared, 0, 1)?.period).toEqual([
      "2026-09-28",
      "2026-09-28",
    ]);
  });
});
it("opens the calendar comparison month rather than shifting an October point by 31 days", () => {
  const data = prepareChart(
    {
      labels: ["09.2026", "10.2026"],
      grain: "month",
      period: ["2026-09-01", "2026-10-31"],
      previousPeriod: ["2026-07-01", "2026-08-31"],
      unit: "₽",
      series: [
        { id: "wb", label: "WB", values: [10, 20], previousValues: [5, 8] },
      ],
    },
    { ...defaults, grain: "month", compare: "previous" },
  );
  expect(chartPoint(data, 0, 1)?.period).toEqual(["2026-07-01", "2026-07-31"]);
  expect(chartPoint(data, 1, 1)?.period).toEqual(["2026-08-01", "2026-08-31"]);
});
