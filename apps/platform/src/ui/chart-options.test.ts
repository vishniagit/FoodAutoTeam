import { expect, it } from "vitest";
import { defaults, prepareChart } from "./chart-model";
import { tooltipRows } from "./chart-options";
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
