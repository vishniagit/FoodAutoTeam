import { describe, expect, it } from "vitest";
import {
  availableViews,
  chartShares,
  csv,
  defaults,
  exportRows,
  isoDate,
  marker,
  prepareChart,
  stableChartId,
  type ChartDataset,
} from "./chart-model";
const data: ChartDataset = {
  labels: ["01.10.2026", "02.10.2026", "03.10.2026", "04.10.2026"],
  unit: "тыс. ₽",
  series: [
    { id: "wb", label: "WB", values: [1.12345, null, 3, 4] },
    { id: "ozon", label: "Ozon", values: [2, 2, 2, 2] },
  ],
};
describe("chart data contract", () => {
  it("preserves gaps and real zeroes, scales exports to rubles, and rejects fake totals", () => {
    const result = prepareChart(data, defaults);
    expect(result.total).toBeNull();
    expect(result.incomplete).toBe(true);
    expect(exportRows(result)[0]).toEqual(["2026-10-01", 1123.45, 2000]);
    expect(exportRows(result)[1][1]).toBeNull();
    expect(csv(result)).toContain('"Нет данных"');
    expect(
      prepareChart(
        { ...data, series: [{ id: "wb", label: "WB", values: [0, 0, 0, 0] }] },
        defaults,
      ).total,
    ).toBe(0);
  });
  it("inserts a missing calendar day without inventing zero or connecting a gap", () => {
    const result = prepareChart(
      {
        labels: ["01.10.2026", "03.10.2026"],
        unit: "₽",
        series: [{ id: "wb", label: "WB", values: [10, 30] }],
      },
      defaults,
    );
    expect(result.series[0].values).toEqual([10, null, 30]);
    expect(result.labels).toEqual(["01.10.2026", "02.10.2026", "03.10.2026"]);
    expect(result.total).toBeNull();
  });
  it("keeps missing daily facts missing when grouping a week", () => {
    const result = prepareChart(data, { ...defaults, grain: "week" });
    expect(result.series[0].values).toEqual([null]);
    expect(result.series[1].values).toEqual([8]);
  });
  it("compares an equal preceding window and does not divide by zero", () => {
    const source = {
      ...data,
      series: [{ id: "wb", label: "WB", values: [0, 2, 3, 4] }],
    };
    const result = prepareChart(source, {
      ...defaults,
      period: "2026-10-03:2026-10-04",
      mode: "change",
    });
    expect(result.series[0].values).toEqual([null, 100]);
    expect(result.unit).toBe("%");
  });
  it("aligns supplied previous facts, preserves hidden series and normalizes shares", () => {
    const result = prepareChart(
      {
        ...data,
        series: data.series.map((s) => ({
          ...s,
          previousValues: [1, 1, 1, 1],
        })),
      },
      { ...defaults, compare: "previous", hidden: ["ozon"] },
    );
    expect(result.series.map((s) => s.id)).toEqual(["wb", "wb:previous"]);
    const shares = prepareChart(data, { ...defaults, view: "percent" });
    expect(shares.series[0].values[1]).toBeNull();
    expect(shares.series[1].values[1]).toBeNull();
    expect(shares.series[0].values[2]).toBe(60);
  });
  it("folds the tail into Other without turning an unknown fact into zero", () => {
    const source = {
      labels: ["A", "B", "C", "D"],
      unit: "шт.",
      series: [{ id: "total", label: "Количество", values: [10, 8, null, 2] }],
    };
    const result = prepareChart(source, {
      ...defaults,
      breakdown: "top",
      top: 2,
    });
    expect(result.labels).toEqual(["A", "B", "Прочее"]);
    expect(result.series[0].values).toEqual([10, 8, null]);
  });
  it("never sums funnel stages, ratios or waterfall totals twice", () => {
    const funnel = prepareChart(
      {
        labels: ["Показ", "Заказ"],
        unit: "шт.",
        aggregation: "none",
        series: [{ id: "ozon", label: "Ozon", values: [100, 10] }],
      },
      { ...defaults, view: "bar" },
    );
    expect(funnel.total).toBeNull();
    expect(funnel.series[0].values).toEqual([100, 10]);
    const waterfall = prepareChart(
      {
        labels: ["Выручка", "Расход", "Итог"],
        unit: "₽",
        series: [{ id: "total", label: "P&L", values: [100, -30, 70] }],
      },
      { ...defaults, view: "waterfall" },
      true,
    );
    expect(waterfall.total).toBe(70);
  });
  it("keeps a per-unit waterfall in rubles when requested", () => {
    const source = {
      labels: ["Цена", "Товар", "Прибыль"],
      unit: "₽",
      series: [{ id: "total", label: "Структура цены", values: [700.01, -220.5, 479.51] }],
    };
    const settings = { ...defaults, view: "waterfall" as const };
    const result = prepareChart({ ...source, waterfallUnit: "source" }, settings, true);
    expect(result.unit).toBe("₽");
    expect(result.series[0].values).toEqual([700.01, -220.5, 479.51]);
    expect(result.total).toBe(479.51);
    expect(prepareChart(source, settings, true).unit).toBe("млн ₽");
  });
  it("uses the active period and enabled marketplaces for legend shares", () => {
    const source = {
      labels: ["01.10.2026", "02.10.2026"],
      unit: "₽",
      series: [
        { id: "wb", label: "WB", values: [10, 30] },
        { id: "ozon", label: "Ozon", values: [30, 10] },
      ],
    };
    expect(
      chartShares(source, { ...defaults, period: "2026-10-02:2026-10-02" }),
    ).toEqual({ wb: 75, ozon: 25 });
    expect(chartShares(source, { ...defaults, hidden: ["ozon"] })).toEqual({
      wb: 100,
    });
    expect(chartShares({ ...source, partial: true }, defaults)).toEqual({});
    expect(
      chartShares(
        {
          labels: ["A", "B", "C"],
          categoryIds: ["wb", "wb", "ozon"],
          series: [{ id: "total", label: "Остатки", values: [10, 20, 70] }],
          unit: "шт.",
        },
        defaults,
      ),
    ).toEqual({ wb: 30, ozon: 70 });
  });
  it("offers only meaningful forms and preserves marketplace identity", () => {
    expect(availableViews(data)).toContain("area");
    expect(
      availableViews({
        ...data,
        labels: ["A"],
        series: [{ id: "wb", label: "WB", values: [-1] }],
      }),
    ).toEqual(["bar", "table"]);
    expect([marker("wb"), marker("ozon"), marker("ym")]).toEqual([
      "●",
      "■",
      "▲",
    ]);
    expect(stableChartId("/sales", "Выручка")).not.toBe(
      stableChartId("/home", "Выручка"),
    );
  });
  it("handles empty data, real Russian dates, unsafe CSV labels and out-of-range slices", () => {
    expect(
      prepareChart({ labels: [], series: [], unit: "₽" }, defaults).total,
    ).toBeNull();
    expect(isoDate("30.02.2026")).toBeNull();
    expect(isoDate("15.11.2026")).toBe("2026-11-15");
    expect(
      prepareChart(data, { ...defaults, period: "2026-09-01:2026-10-04" })
        .outside,
    ).toBe(true);
    expect(
      csv(
        prepareChart(
          {
            labels: ["=HYPERLINK(1)"],
            series: [{ id: "total", label: "T", values: [1] }],
            unit: "",
          },
          defaults,
        ),
      ),
    ).toContain("'=HYPERLINK");
  });
});
it("marks clipped weeks and keeps the true period including the first bucket", () => {
  const source: ChartDataset = {
    labels: ["2026-09-28", "2026-10-05"],
    period: ["2026-10-01", "2026-10-11"],
    grain: "week",
    unit: "₽",
    series: [{ id: "total", label: "Выручка", values: [40, 70] }],
  };
  const data = prepareChart(source, { ...defaults, grain: "week" });
  expect(data.range).toEqual(["2026-10-01", "2026-10-11"]);
  expect(data.series[0].values).toEqual([40, 70]);
  expect(data.coverage).toEqual([{ days: 4, expected: 7 }, null]);
  expect(data.outside).toBe(false);
  expect(
    availableViews({ ...source, labels: ["2026-10-01", "2026-10-02"] }),
  ).toContain("line");
});
it("sorts short category charts and keeps a known subtotal when coverage is partial", () => {
  const result = prepareChart(
    {
      labels: ["Б", "А"],
      ranked: true,
      unit: "₽",
      partial: true,
      series: [{ id: "total", label: "Выручка", values: [10, 20] }],
    },
    defaults,
  );
  expect(result.labels).toEqual(["А", "Б"]);
  expect(result.total).toBeNull();
  expect(result.knownTotal).toBe(30);
});

it("keeps current completeness when only the previous series is incomplete", () => {
  const result = prepareChart(
    {
      labels: ["2026-10-01"],
      unit: "₽",
      series: [{ id: "wb", label: "WB", values: [10], previousValues: [null] }],
    },
    { ...defaults, compare: "previous" },
  );
  expect(result.total).toBe(10);
  expect(result.incomplete).toBe(false);
  expect(result.missingPrevious).toBe(true);
});
it("compares like with like: total with total, or each marketplace with its own past", () => {
  const source = {
    labels: ["2026-10-01", "2026-10-02"],
    unit: "₽",
    series: [
      { id: "wb", label: "WB", values: [10, 20], previousValues: [5, 10] },
      {
        id: "ozon",
        label: "Ozon",
        values: [30, 40],
        previousValues: [15, null],
      },
    ],
  };
  expect(prepareChart(source, defaults).series.map((s) => s.id)).toEqual([
    "wb",
    "ozon",
  ]);
  // Default: the current total against the previous total, not marketplaces
  // against a summed past.
  const compared = prepareChart(source, { ...defaults, compare: "previous" });
  expect(compared.series.map((s) => s.id)).toEqual(["total", "total:previous"]);
  expect(compared.series[0].values).toEqual([40, 60]);
  expect(compared.series[1].values).toEqual([20, null]);
  expect(compared.total).toBe(100);
  const bySeries = prepareChart(source, {
    ...defaults,
    compare: "previous",
    compare_by: "series",
  });
  expect(bySeries.series.map((s) => s.id)).toEqual([
    "wb",
    "ozon",
    "wb:previous",
    "ozon:previous",
  ]);
  expect(bySeries.series[2].values).toEqual([5, 10]);
  expect(bySeries.series[3].values).toEqual([15, null]);
  expect(bySeries.total).toBe(100);
  // Switched off by the section-level "off" value: nothing extra is drawn.
  expect(
    prepareChart(source, { ...defaults, compare: "off" }).series.map(
      (s) => s.id,
    ),
  ).toEqual(["wb", "ozon"]);
});
it("preserves all categories when an automatic large-category fallback is a table", () => {
  const source = {
    labels: Array.from({ length: 20 }, (_, i) => `Категория ${i}`),
    unit: "₽",
    series: [{ id: "total", label: "Выручка", values: Array(20).fill(10) }],
  };
  const table = prepareChart(source, { ...defaults, view: "table" });
  expect(table.labels).toHaveLength(20);
  expect(table.total).toBe(200);
  const bars = prepareChart(source, { ...defaults, view: "bar" });
  expect(bars.labels).toHaveLength(6);
  expect(bars.labels.at(-1)).toBe("Прочее");
  expect(bars.total).toBe(200);
});
it("takes the latest observed snapshot per week regardless of source order, without filling empty weeks", () => {
  const source = {
    labels: ["2026-10-18", "2026-10-06", "2026-10-05"],
    period: ["2026-10-05", "2026-10-25"] as [string, string],
    unit: "шт.",
    aggregation: "last" as const,
    series: [{ id: "total", label: "Остаток", values: [120, 110, 100] }],
  };
  expect(
    prepareChart(source, { ...defaults, grain: "week" }).series[0].values,
  ).toEqual([110, 120, null]);
  const unknown = {
    ...source,
    series: [{ ...source.series[0], values: [120, null, 100] }],
  };
  expect(
    prepareChart(unknown, { ...defaults, grain: "week" }).series[0].values,
  ).toEqual([null, 120, null]);
  expect(prepareChart(source, defaults).series[0].values.slice(0, 3)).toEqual([
    100,
    110,
    null,
  ]);
});
