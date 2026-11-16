import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ReportResult from "./ReportResult";
import type { Catalog, Result } from "./model";
const chart = vi.hoisted(() => vi.fn());
vi.mock("../../ui/Chart", () => ({
  default: (props: unknown) => {
    chart(props);
    return <div data-testid="chart" />;
  },
}));
afterEach(() => {
  cleanup();
  chart.mockClear();
});
const cell = (value: string) => ({
  value,
  known_value: value,
  complete: true,
  reason: null,
});
const row = (
  month: string,
  provider: string,
  value: string,
  previous = "50",
) => ({
  dimensions: { month, provider },
  metrics: { revenue: cell(value) },
  previous: { revenue: cell(previous) },
  delta: { revenue: String(Number(value) - Number(previous)) },
  delta_percent: { revenue: "100.00" },
});
const data: Result = {
  source: "system",
  period: { since: "2026-09-01", until: "2026-10-31" },
  previous_period: { since: "2026-07-01", until: "2026-08-31" },
  rows: [row("2026-09-01", "wb", "100"), row("2026-10-01", "wb", "200")],
  totals: {
    dimensions: {},
    metrics: { revenue: cell("300") },
    previous: { revenue: cell("150") },
    delta: { revenue: "150" },
    delta_percent: { revenue: "100.00" },
  },
  notes: [],
  row_count: 2,
  truncated: false,
  marginals: {
    rows: [
      {
        ...row("2026-09-01", "wb", "100"),
        dimensions: { month: "2026-09-01" },
      },
      {
        ...row("2026-10-01", "wb", "200"),
        dimensions: { month: "2026-10-01" },
      },
    ],
    columns: [
      {
        ...row("2026-09-01", "wb", "300", "150"),
        dimensions: { provider: "wb" },
      },
    ],
  },
};
const catalog: Catalog = {
  source: "system",
  metrics: [
    {
      key: "revenue",
      name: "Выручка",
      unit: "₽",
      formula: "SUM(revenue)",
      description: "Продажи",
      higher_is_better: true,
      source: "system",
    },
  ],
  dimensions: [
    { key: "month", name: "Месяц", available: true, description: "" },
    { key: "provider", name: "Площадка", available: true, description: "" },
  ],
};
it("sends rubles and the real calendar period into report charts", async () => {
  render(
    <ReportResult
      data={data}
      catalog={catalog}
      kind="bar"
      reportQuery={{
        source: "system",
        limit: 1000,
        metrics: ["revenue"],
        period: data.period,
        compare: "previous_period",
      }}
    />,
  );
  await waitFor(() => expect(chart).toHaveBeenCalled());
  expect(chart.mock.calls.at(-1)?.[0]).toMatchObject({
    unit: "₽",
    period: ["2026-09-01", "2026-10-31"],
    comparison: "previous_period",
    reportContext: true,
    series: [{ values: [100, 200] }],
  });
});
it("shows pivot row and column totals with units and percentage changes", () => {
  render(<ReportResult data={data} catalog={catalog} kind="pivot" />);
  expect(screen.getByRole("table", { name: "Сводная" })).toBeTruthy();
  expect(screen.getAllByText(/300/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/100 %/).length).toBeGreaterThan(0);
  expect(
    screen.getByRole("columnheader", { name: /Итого · Выручка · ₽/ }),
  ).toBeTruthy();
});
it("refuses a cumulative waterfall for a temporal multidimensional result", () => {
  render(<ReportResult data={data} catalog={catalog} kind="waterfall" />);
  expect(screen.getByText(/одна разбивка без даты/)).toBeTruthy();
  expect(chart).not.toHaveBeenCalled();
});
it("limits dashboard tables and leaves full comparison in the report", () => {
  render(
    <ReportResult data={data} catalog={catalog} kind="table" previewRows={1} />,
  );
  expect(screen.getAllByRole("row")).toHaveLength(3); // Header, first row, server total.
  expect(
    screen.queryByRole("columnheader", { name: /Предыдущий период/ }),
  ).toBeNull();
  expect(screen.getByText(/Все строки и сравнение/)).toBeTruthy();
});
it("renders a KPI widget without a second table", () => {
  render(
    <ReportResult data={data} catalog={catalog} kind="kpi" previewRows={5} />,
  );
  expect(screen.queryByRole("table")).toBeNull();
});
