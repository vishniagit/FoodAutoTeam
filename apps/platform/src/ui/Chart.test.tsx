import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import Chart from "./Chart";
import { defaults, type ChartSettings } from "./chart-model";
const update = vi.hoisted(() => vi.fn());
const handlers = vi.hoisted(() => new Map<string, (event: unknown) => void>());
vi.mock("echarts/core", () => ({
  use: vi.fn(),
  registerPreprocessor: vi.fn(),
  init: () => ({
    getDom: () => document.createElement("div"),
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
    update,
    reset: vi.fn(),
    canReport: true,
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
  update.mockClear();
});
const values = [1, 2];
const labels = ["01.10.2026", "02.10.2026"];
it("opens the last observed point when a marker precedes a trailing gap", () => {
  const open = vi.fn();
  render(
    <Chart
      label="Выручка"
      values={[1, null]}
      labels={labels}
      onPointClick={open}
    />,
  );
  handlers.get("click")!({
    componentType: "markPoint",
    seriesIndex: 0,
    dataIndex: 0,
  });
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({ period: ["2026-10-01", "2026-10-01"] }),
  );
});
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
  click({ componentType: "markPoint", seriesIndex: 0, dataIndex: 0 });
  expect(next).toHaveBeenLastCalledWith(
    expect.objectContaining({ period: ["2026-10-02", "2026-10-02"] }),
  );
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

it("uses an icon view group, one action menu and resets percent when leaving it", () => {
  render(
    <Chart
      label="Выручка"
      values={[1, 2, 3]}
      labels={[...labels, "03.10.2026"]}
      series={[
        { id: "wb", label: "WB", values: [1, 2, 3] },
        { id: "ozon", label: "Ozon", values: [2, 3, 4] },
      ]}
      initialSettings={{ ...defaults, view: "percent", mode: "share" }}
    />,
  );
  expect(screen.getByRole("group", { name: "Вид графика" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Столбцы" }));
  expect(update).toHaveBeenLastCalledWith({ view: "bar", mode: "absolute" });
  expect(screen.getAllByLabelText("Действия с графиком")).toHaveLength(1);
});
it("hides a builder transfer inside report charts and shows a known partial subtotal", () => {
  render(<Chart label="Выручка" values={[10, 20]} partial reportContext />);
  expect(screen.queryByText("Открыть в конструкторе отчётов")).toBeNull();
  expect(screen.getByText("Известная часть")).toBeTruthy();
  expect(screen.getByText(/30/)).toBeTruthy();
});
it("uses the selected period for a categorical report title", () => {
  render(
    <Chart
      label="Категории"
      values={[10, 20]}
      labels={["Еда", "Напитки"]}
      period={["2026-09-01", "2026-10-31"]}
    />,
  );
  expect(screen.getByRole("heading", { level: 2 }).textContent).toContain(
    "01.09.2026 — 31.10.2026",
  );
});
it("hides redundant legends, puts two to four series above the plot, and moves larger legends into settings", () => {
  const props = { label: "Выручка", values, labels };
  const view = render(<Chart {...props} />);
  expect(view.container.querySelector(".chart-legend")).toBeNull();
  expect(
    view.container
      .querySelector(".chart-readout")
      ?.classList.contains("sr-only"),
  ).toBe(true);
  const series = Array.from({ length: 5 }, (_, i) => ({
    id: String(i),
    label: `Серия ${i}`,
    values,
  }));
  for (const count of [2, 3, 4]) {
    view.rerender(<Chart {...props} series={series.slice(0, count)} />);
    const legend = view.container.querySelector(".chart-legend")!;
    expect(legend.querySelectorAll("button")).toHaveLength(count);
    expect(
      legend.compareDocumentPosition(view.container.querySelector(".chart")!) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  }
  view.rerender(<Chart {...props} series={series} />);
  expect(view.container.querySelector(".chart-legend")).toBeNull();
  expect(screen.getByRole("button", { name: "Серии · 5" })).toBeTruthy();
});
