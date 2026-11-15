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
