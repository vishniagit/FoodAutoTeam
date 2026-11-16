import { expect, it } from "vitest";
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
it("uses muted comparisons, coloured separated end labels and sign colours in waterfalls", async () => {
  const { chartOptions, chartColor } = await import("./chart-options");
  const { vi } = await import("vitest");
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
      endLabel: { color: string };
      labelLayout: { moveOverlap: string };
      itemStyle: { opacity: number };
    }[];
  };
  expect(options.series[0].lineStyle.type).toBe("solid");
  expect(options.series[1].lineStyle).toMatchObject({
    type: "dashed",
    opacity: 0.4,
  });
  expect(options.series[1].itemStyle.opacity).toBe(0.4);
  expect(options.series[0].endLabel.color).toBe("blue");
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
    "lime",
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
      unit: "шт.",
      series: [
        { id: "total", label: "Запас", values: labels.map((_, i) => i + 1) },
      ],
    },
    settings,
  );
  expect(chartMinHeight(data, "bar")).toBeGreaterThanOrEqual(30 * 24 + 160);
  for (const width of [390, 1440]) {
    const option = chartOptions(data, settings, width, false);
    expect(option.yAxis).toMatchObject({
      type: "category",
      axisLabel: { hideOverlap: true, interval: "auto", overflow: "truncate" },
      tooltip: { show: true },
    });
    expect(tooltipRows(data, 29).textContent).toContain(labels[29]);
    const category = option.yAxis as { tooltip: { formatter: (params: { value: string }) => HTMLElement } };
    expect(category.tooltip.formatter({ value: labels[29] }).textContent).toBe(labels[29]);
    expect(category.tooltip.formatter({ value: "<img src=x>" }).querySelector("img")).toBeNull();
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
    expect(option.grid).toMatchObject({ right: 24 });
    expect(option.xAxis).toMatchObject({
      axisLabel: { margin: 16, hideOverlap: true, interval: "auto" },
    });
    expect(option.yAxis).toMatchObject({
      axisLabel: { margin: 12, hideOverlap: true },
    });
    expect(chartMinHeight(data, "line")).toBeUndefined();
  }
});
