import { expect, it, vi } from "vitest";
import { defaults, prepareChart } from "./chart-model";
import { chartMinHeight, chartOptions, tooltipRows } from "./chart-options";
it("keeps all series and exact units in a tooltip and treats imported labels as text", () => {
  const data = prepareChart(
    {
      labels: ["<img src=x onerror=alert(1)>"],
      unit: "тыс. ₽",
      series: [
        { id: "wb", label: "<script>bad</script>", values: [1.23456] },
        { id: "ozon", label: "Ozon", values: [null] },
      ],
    },
    defaults,
  );
  const tooltip = tooltipRows(data, 0);
  expect(tooltip.querySelector("script, img")).toBeNull();
  expect(tooltip.textContent).toContain("1 234,56");
  expect(tooltip.textContent).toContain("Нет данных");
  expect(tooltip.textContent).toContain("■ Ozon");
});
it("can hide value labels on compact charts while keeping the values in tooltips", ({ onTestFinished }) => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  onTestFinished(() => { vi.unstubAllGlobals(); });
  const settings = { ...defaults, view: "bar" as const };
  const data = prepareChart({ labels: ["26.11"], unit: "₽", series: [
    { id: "wb", label: "WB", values: [184_020] },
  ] }, settings);
  const labels = (width: number) => {
    const options = chartOptions(
      data, settings, width, false, undefined, { hideCompactValueLabels: true },
    ) as { series: { label: { show: boolean } }[] };
    return options.series[0].label.show;
  };
  expect(labels(390)).toBe(false);
  expect(labels(800)).toBe(true);
  expect(tooltipRows(data, 0).textContent).toContain("184 020");
});
it("uses one muted comparison, a single legend, and sign colours in waterfalls", async () => {
  const { chartOptions, chartColor } = await import("./chart-options");
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  const style = document.documentElement.style;
  for (const [k, v] of Object.entries({
    "--mp-wb": "purple",
    "--mp-ozon": "blue",
    "--accent": "green",
    "--danger": "red",
    "--success": "lime",
  }))
    style.setProperty(k, v);
  const source = {
    labels: ["2026-10-01", "2026-10-02", "2026-10-03"],
    unit: "₽",
    series: [
      {
        id: "ozon",
        label: "Ozon",
        values: [1, 2, 3],
        previousValues: [4, 5, 6],
      },
      { id: "wb", label: "WB", values: [3, 2, 1] },
    ],
  };
  const options = chartOptions(
    prepareChart(source, { ...defaults, compare: "previous" }),
    defaults,
    1000,
    false,
  ) as {
    series: {
      lineStyle: { type: string; opacity: number };
      endLabel: undefined;
      labelLayout: { moveOverlap: string };
      itemStyle: { opacity: number };
    }[];
  };
  expect(options.series[0].lineStyle.type).toBe("solid");
  expect(options.series).toHaveLength(2); // total and previous total
  expect(options.series[1].lineStyle).toMatchObject({
    type: "dashed",
    opacity: 0.4,
  });
  expect(options.series[1].itemStyle.opacity).toBe(0.4);
  const stacked = chartOptions(
    prepareChart(source, {
      ...defaults,
      view: "stacked",
      compare: "previous",
      compare_by: "series",
    }),
    { ...defaults, view: "stacked" },
    1000,
    false,
  ) as { series: { id: string; stack?: string }[] };
  // The previous period is never stacked on top of the current period.
  expect(
    stacked.series
      .filter((s) => s.id.endsWith(":previous"))
      .map((s) => s.stack),
  ).toEqual([undefined, undefined]);
  expect(stacked.series.find((s) => s.id === "ozon")?.stack).toBe("stack");
  expect(options.series.every((s) => !s.endLabel)).toBe(true);
  expect(options.series[0].labelLayout.moveOverlap).toBe("shiftY");
  expect(chartColor("total", getComputedStyle(document.documentElement))).toBe(
    "green",
  );
  const waterfall = prepareChart(
    {
      labels: ["Выручка", "Расход", "Итог"],
      unit: "₽",
      series: [{ id: "total", label: "P&L", values: [100, -30, 70] }],
    },
    { ...defaults, view: "waterfall" },
    true,
  );
  const option = chartOptions(
    waterfall,
    { ...defaults, view: "waterfall" },
    1000,
    false,
  ) as { series: { data: { itemStyle: { color: string } }[] }[] };
  expect(option.series[1].data.map((v) => v.itemStyle.color)).toEqual([
    "green",
    "red",
    "green",
  ]);
});

it("keeps every supply category readable and full names available in tooltips", () => {
  const labels = Array.from(
    { length: 30 },
    (_, i) => `Полное длинное название товара ${i}`,
  );
  const settings = { ...defaults, view: "bar" as const };
  const data = prepareChart(
    {
      labels,
      aggregation: "none",
      unit: "шт.",
      series: [
        { id: "total", label: "Запас", values: labels.map((_, i) => i + 1) },
      ],
    },
    settings,
  );
  expect(chartMinHeight(data, "bar")).toBeGreaterThanOrEqual(30 * 24 + 64);
  for (const width of [390, 1440]) {
    const option = chartOptions(data, settings, width, false);
    expect(option.yAxis).toMatchObject({
      type: "category",
      axisLabel: { hideOverlap: false, interval: 0, overflow: "truncate" },
      tooltip: { show: true },
    });
    expect(tooltipRows(data, 29).textContent).toContain(labels[29]);
    const category = option.yAxis as {
      tooltip: { formatter: (params: { value: string }) => HTMLElement };
    };
    expect(category.tooltip.formatter({ value: labels[29] }).textContent).toBe(
      labels[29],
    );
    expect(
      category.tooltip.formatter({ value: "<img src=x>" }).querySelector("img"),
    ).toBeNull();
  }
});

it("omits redundant single-series end labels and separates labels at the origin on mobile", () => {
  const data = prepareChart(
    {
      labels: ["15.09.2026", "16.09.2026"],
      unit: "₽",
      series: [
        {
          id: "total",
          label: "Выручка за 60 дней",
          values: [1, 2],
          previousValues: [3, 4],
        },
      ],
    },
    { ...defaults, compare: "previous" },
  );
  for (const width of [390, 1440]) {
    const option = chartOptions(data, defaults, width, false);
    expect(option.series).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: "total",
          endLabel: undefined,
          labelLayout: { hideOverlap: true, moveOverlap: "shiftY" },
        }),
      ]),
    );
    expect(option.grid).toMatchObject({ right: 16 });
    expect(option.xAxis).toMatchObject({
      axisLabel: { margin: 10, hideOverlap: true, interval: "auto" },
    });
    expect(option.yAxis).toMatchObject({
      axisLabel: { margin: 8, hideOverlap: true },
    });
    expect(chartMinHeight(data, "line", width)).toBeGreaterThanOrEqual(
      width < 480 ? 220 : 320,
    );
  }
});
it("labels every waterfall step in millions with signs and connectors while keeping exact tooltip amounts", () => {
  const settings = { ...defaults, view: "waterfall" as const };
  const data = prepareChart(
    {
      labels: [
        "Выручка",
        "Себестоимость",
        "Площадки",
        "Компания",
        "До налогов",
      ],
      unit: "₽",
      series: [
        {
          id: "total",
          label: "P&L",
          values: [9505855.01, -2788344.2, -4560318.4, -1124239.74, 1032952.67],
        },
      ],
    },
    settings,
    true,
  );
  expect(data.unit).toBe("млн ₽");
  expect(data.details[0].values[4]).toBe(1032952.67);
  expect(tooltipRows(data, 4).textContent).toContain("1 032 952,67");
  for (const width of [332, 518, 1102]) {
    const option = chartOptions(data, settings, width, false) as {
      series: {
        barCategoryGap?: string;
        markLine?: { data: unknown[] };
        label?: { formatter: (p: { dataIndex: number }) => string };
      }[];
      xAxis: { type: string };
      yAxis: { type: string };
    };
    const flow = option.series[1];
    expect(flow.barCategoryGap).toBe("35%");
    expect(flow.markLine?.data).toHaveLength(4);
    expect(
      data.labels.map((_, dataIndex) => flow.label!.formatter({ dataIndex })),
    ).toEqual(["9,51", "-2,79", "-4,56", "-1,12", "1,03"]);
    expect(width < 600 ? option.yAxis.type : option.xAxis.type).toBe(
      "category",
    );
  }
});
it("renders small compositions as a ring and preserves category identity colours", () => {
  const settings = { ...defaults, view: "percent" as const };
  const data = prepareChart(
    {
      labels: ["WB", "Ozon"],
      categoryIds: ["wb", "ozon"],
      unit: "%",
      series: [{ id: "total", label: "Доли", values: [40, 60] }],
    },
    settings,
  );
  const option = chartOptions(data, settings, 390, false);
  expect(option.xAxis).toBeUndefined();
  expect(option.yAxis).toBeUndefined();
  expect(option.series).toEqual([
    expect.objectContaining({
      type: "pie",
      radius: ["44%", "70%"],
      data: [
        expect.objectContaining({ name: "WB", value: 40 }),
        expect.objectContaining({ name: "Ozon", value: 60 }),
      ],
    }),
  ]);
});
it("retains existing P&L plans and forecasts alongside waterfall connectors in both orientations", () => {
  const settings = { ...defaults, view: "waterfall" as const };
  const data = prepareChart(
    {
      labels: ["Выручка", "Расходы", "Прибыль"],
      unit: "₽",
      series: [
        { id: "total", label: "P&L", values: [10000000, -9000000, 1000000] },
      ],
    },
    settings,
    true,
  );
  const guidance = {
    metric: "before_tax",
    annotations: [],
    plans: [
      { month: "2026-10", plan: "1200000", forecast: "1100000", reason: null },
    ],
  };
  for (const width of [332, 1102]) {
    const option = chartOptions(data, settings, width, false, guidance) as {
      series: { markLine?: { data: unknown[] } }[];
    };
    expect(option.series[1].markLine?.data).toHaveLength(4);
    expect(option.series[1].markLine?.data).toContainEqual(
      width < 600 ? { name: "План", xAxis: 1.2 } : { name: "План", yAxis: 1.2 },
    );
  }
});
it("marks the last observed line value without drawing symbols across missing trailing dates", () => {
  const data = prepareChart(
    {
      labels: ["2026-10-01", "2026-10-02", "2026-10-03"],
      unit: "₽",
      series: [{ id: "total", label: "Выручка", values: [10, 20, null] }],
    },
    defaults,
  );
  expect(chartOptions(data, defaults, 1000, false).series).toEqual([
    expect.objectContaining({
      showSymbol: false,
      markPoint: expect.objectContaining({
        data: [{ coord: ["02.10.2026", 20] }],
      }),
    }),
  ]);
});

it.each(["line", "bar"] as const)("outlines an attended %s point while preserving the series fill", (view) => {
  const settings = { ...defaults, view };
  const data = prepareChart({
    labels: ["2026-10-01", "2026-10-02"],
    pointIds: ["flagged", "normal"],
    unit: "₽",
    series: [{ id: "wb", label: "WB", values: [10, 20] }],
  }, settings);
  const option = chartOptions(data, settings, 1000, false, undefined, {
    pointAttention: (point) => point.pointId === "flagged"
      ? { level: "critical", rule: "sales_drop", threshold: "-40", actual: "-50", text: "Падение продаж" }
      : undefined,
  }) as { series: { showSymbol: boolean; data: { itemStyle?: { borderWidth: number; color?: string } }[] }[] };
  expect(option.series[0].showSymbol).toBe(view === "line");
  expect(option.series[0].data[0].itemStyle?.borderWidth).toBe(3);
  expect(option.series[0].data[0].itemStyle?.color).toBeUndefined();
  expect(option.series[0].data[1].itemStyle).toBeUndefined();
});

it("draws incomplete edge weeks as a dashed segment instead of a solid fall", () => {
  const settings = {
    ...defaults,
    grain: "week" as const,
    period: "loaded" as const,
  };
  const days = Array.from({ length: 26 }, (_, i) =>
    new Date(Date.UTC(2026, 9, 19 + i)).toISOString().slice(0, 10),
  );
  const data = prepareChart(
    {
      labels: days,
      unit: "₽",
      series: [{ id: "total", label: "Выручка", values: days.map(() => 10) }],
    },
    settings,
  );
  expect(data.series[0].values).toEqual([70, 70, 70, 50]);
  expect(data.coverage.at(-1)).toEqual({ days: 5, expected: 7 });
  const series = chartOptions(data, settings, 1000, false).series as {
    id: string;
    lineStyle: { type: string };
    data: { value: number | null }[];
  }[];
  const solid = series.find((s) => s.id === "total")!;
  const dashed = series.find((s) => s.id === "total:partial")!;
  expect(solid.data.map((d) => d.value)).toEqual([70, 70, 70, null]);
  expect(dashed.lineStyle.type).toBe("dashed");
  expect(dashed.data.map((d) => d.value)).toEqual([null, null, 70, 50]);
});
