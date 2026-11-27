import { expect, it } from "vitest";
import { chartSeries, number, type Day } from "./model";
it("keeps missing channel days null and preserves true zero without adding money in the browser", () => {
  const points = [
    {
      day: "2026-11-02",
      provider: "wb",
      provisional: false,
      metrics: { revenue: { value: "0", complete: true } },
    },
    {
      day: "2026-11-01",
      provider: "ozon",
      provisional: false,
      metrics: { revenue: { value: "123.45", complete: true } },
    },
  ] as Day["revenue_60d"];
  const chart = chartSeries(points, "revenue");
  expect(chart.days).toEqual(["2026-11-01", "2026-11-02"]);
  expect(chart.series[0].values).toEqual([null, 0]);
  expect(chart.series[1].values).toEqual([123.45, null]);
  expect(chart.series[2].values).toEqual([null, null]);
  expect(number(undefined)).toBeNull();
});
