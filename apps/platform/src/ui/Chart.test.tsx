import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import Chart from "./Chart";
import { defaults, type ChartSettings } from "./chart-model";
const handlers = vi.hoisted(() => new Map<string, (event: unknown) => void>());
vi.mock("echarts/core", () => ({
  use: vi.fn(),
  registerPreprocessor: vi.fn(),
  init: () => ({
    setOption: vi.fn(),
    getWidth: () => 1000,
    resize: vi.fn(),
    dispose: vi.fn(),
    dispatchAction: vi.fn(),
    on: (name: string, fn: (event: unknown) => void) => handlers.set(name, fn),
  }),
}));
vi.mock("./use-chart-settings", () => ({
  useChartSettings: (_id: string, settings: ChartSettings) => ({
    settings,
    update: vi.fn(),
    reset: vi.fn(),
    canReport: false,
    status: "idle",
  }),
}));
vi.stubGlobal("matchMedia", () => ({
  matches: false,
  addEventListener() {},
  removeEventListener() {},
}));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    disconnect() {}
  },
);
afterEach(() => {
  cleanup();
  handlers.clear();
});
const values = [1, 2];
const labels = ["01.10.2026", "02.10.2026"];
it("uses ECharts series clicks and the latest callback without resetting the plot", () => {
  const first = vi.fn(),
    next = vi.fn();
  const props = { label: "Продажи", values, labels };
  const view = render(<Chart {...props} onPointClick={first} />);
  const click = handlers.get("click")!;
  click({ componentType: "series", seriesIndex: 0, dataIndex: 1 });
  expect(first).toHaveBeenCalledWith(
    expect.objectContaining({ period: ["2026-10-02", "2026-10-02"] }),
  );
  view.rerender(<Chart {...props} onPointClick={next} />);
  expect(handlers.get("click")).toBe(click);
  click({ componentType: "series", seriesIndex: 0, dataIndex: 0 });
  expect(next).toHaveBeenCalledOnce();
});
it("opens keyboard and table selections, and ignores the invisible waterfall series", () => {
  const open = vi.fn();
  const view = render(
    <Chart
      label="Продажи"
      values={values}
      labels={labels}
      onPointClick={open}
    />,
  );
  fireEvent.keyDown(screen.getByRole("img"), { key: "ArrowRight" });
  fireEvent.keyDown(screen.getByRole("img"), { key: "Enter" });
  expect(open).toHaveBeenLastCalledWith(
    expect.objectContaining({ period: ["2026-10-02", "2026-10-02"] }),
  );
  view.rerender(
    <Chart
      label="Продажи"
      values={values}
      labels={labels}
      initialSettings={{ ...defaults, view: "table" }}
      onPointClick={open}
    />,
  );
  fireEvent.click(
    screen.getByRole("button", { name: /Открыть детали: 01.10.2026/ }),
  );
  expect(open).toHaveBeenLastCalledWith(
    expect.objectContaining({ period: ["2026-10-01", "2026-10-01"] }),
  );
  view.rerender(
    <Chart
      label="P&L"
      type="waterfall"
      values={values}
      labels={["Выручка", "Результат"]}
      onPointClick={open}
    />,
  );
  open.mockClear();
  handlers.get("click")!({
    componentType: "series",
    seriesIndex: 0,
    dataIndex: 0,
  });
  expect(open).not.toHaveBeenCalled();
  handlers.get("click")!({
    componentType: "series",
    seriesIndex: 1,
    dataIndex: 0,
  });
  expect(open).toHaveBeenCalledOnce();
});
