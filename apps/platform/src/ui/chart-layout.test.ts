import { expect, it } from "vitest";
import {
  defaultChartGrain,
  legendMode,
  recommendedChartView,
  responsiveChartHeight,
  waterfallLayout,
} from "./chart-layout";
import { defaults, prepareChart, type ChartDataset } from "./chart-model";

it("sizes mobile, half-width and full-width containers independently of viewport", () => {
  expect(responsiveChartHeight(332)).toBeGreaterThanOrEqual(220);
  expect(responsiveChartHeight(518)).toBeGreaterThanOrEqual(260);
  expect(responsiveChartHeight(1102)).toBeGreaterThanOrEqual(320);
  expect(responsiveChartHeight(1582)).toBeGreaterThanOrEqual(360);
  expect(responsiveChartHeight(0)).toBe(220);
});
it("positions signed waterfall steps, a negative total, and gaps without inventing levels", () => {
  expect(waterfallLayout([100, -30, 5, 75])).toEqual({
    offsets: [0, 70, 70, 0],
    levels: [100, 70, 75, 75],
  });
  expect(waterfallLayout([10, -20, -10])).toEqual({
    offsets: [0, -10, -10],
    levels: [10, -10, -10],
  });
  expect(waterfallLayout([10, null, 2, null])).toEqual({
    offsets: [0, null, null, null],
    levels: [10, null, null, null],
  });
});
it("omits single-series and waterfall legends and moves many series into settings", () => {
  expect(legendMode(1)).toBe("none");
  for (const n of [2, 3, 4]) expect(legendMode(n)).toBe("inline");
  expect(legendMode(5)).toBe("menu");
  expect(legendMode(3, true)).toBe("none");
});
const daily: ChartDataset = {
  labels: Array.from({ length: 60 }, (_, i) =>
    new Date(Date.UTC(2026, 8, 15 + i)).toISOString().slice(0, 10),
  ),
  unit: "₽",
  series: [{ id: "total", label: "Выручка", values: Array(60).fill(10) }],
};
it("defaults long daily periods to weeks, conserving sums and partial boundary weeks", () => {
  expect(defaultChartGrain(daily)).toBe("week");
  const data = prepareChart(daily, {
    ...defaults,
    grain: defaultChartGrain(daily),
  });
  expect(data.total).toBe(600);
  expect(data.series[0].values.length).toBeLessThan(10);
  expect(data.coverage[0]).toEqual({ days: 6, expected: 7 });
  expect(defaultChartGrain({ ...daily, aggregation: "none" })).toBe("day");
  expect(defaultChartGrain({ ...daily, grain: "month" })).toBe("month");
});
it("chooses time, categories, shares and large tables without guessing metric semantics", () => {
  expect(recommendedChartView(daily)).toBe("line");
  const categories = {
    ...daily,
    labels: ["A", "B"],
    series: [{ id: "total", label: "Доля", values: [40, 60] }],
  };
  expect(recommendedChartView(categories)).toBe("bar");
  expect(recommendedChartView({ ...categories, unit: "%" })).toBe("percent");
  expect(
    recommendedChartView({ ...categories, unit: "%", aggregation: "none" }),
  ).toBe("bar");
  expect(
    recommendedChartView({
      ...categories,
      labels: Array(13).fill("Категория"),
    }),
  ).toBe("table");
});
