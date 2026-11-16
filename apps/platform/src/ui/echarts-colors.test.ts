import { afterEach, expect, it, vi } from "vitest";
import { canvasColor } from "./canvas-color";
import { echartsColor, echartsColors } from "./echarts-colors";

vi.mock("./canvas-color", () => ({
  canvasColor: vi.fn((value: string) =>
    value.startsWith("oklch") ? "rgba(240, 180, 180, 1)" : value,
  ),
}));

afterEach(() => vi.mocked(canvasColor).mockClear());

it("converts OKLCH tokens so ECharts can derive hover colours", () => {
  expect(echartsColor("oklch(82.341% .07855 16.925)")).toBe("rgba(240, 180, 180, 1)");
  expect(echartsColor("#15233c")).toBe("#15233c");
  expect(echartsColor("rgba(1, 2, 3, 0.5)")).toBe("rgba(1, 2, 3, 0.5)");
});

it("walks nested options, keeps formatters and non-colour strings", () => {
  const formatter = () => "x";
  const option = {
    series: [
      {
        type: "bar",
        name: "Компания",
        data: [{ value: 1, itemStyle: { color: "oklch(70% .1 20)" } }],
        label: { formatter },
      },
    ],
    tooltip: { backgroundColor: "oklch(20% .02 260)", confine: true },
  };
  const out = echartsColors(option);
  expect(out.series[0].data[0].itemStyle.color).toBe("rgba(240, 180, 180, 1)");
  expect(out.tooltip.backgroundColor).toBe("rgba(240, 180, 180, 1)");
  expect(out.series[0].label.formatter).toBe(formatter);
  expect(out.series[0].name).toBe("Компания");
  expect(out.tooltip.confine).toBe(true);
  expect(option.series[0].data[0].itemStyle.color).toBe("oklch(70% .1 20)");
});
