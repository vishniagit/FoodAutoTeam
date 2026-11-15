import { afterEach, expect, it, vi } from "vitest";
import { downloadCSV } from "./chart-download";
import { defaults, prepareChart } from "./chart-model";
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("downloads a chart named for its metric and actual period", () => {
  vi.useFakeTimers();
  vi.stubGlobal("URL", {
    createObjectURL: () => "blob:f6b",
    revokeObjectURL: vi.fn(),
  });
  const filenames: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    filenames.push(this.download);
  });
  const data = prepareChart(
    {
      labels: ["2026-10-01", "2026-10-31"],
      period: ["2026-10-01", "2026-10-31"],
      unit: "₽",
      series: [{ id: "total", label: "Выручка", values: [1234.56, 2000] }],
    },
    defaults,
  );
  downloadCSV(data, "Выручка / октябрь");
  expect(filenames).toHaveLength(1);
  expect(filenames[0]).toContain("Выручка");
  expect(filenames[0]).toContain("2026-10-01—2026-10-31.csv");
  expect(filenames[0]).not.toMatch(/[/\\]/);
  vi.runAllTimers();
});
