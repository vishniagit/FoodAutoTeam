import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import TableChart from "./TableChart";
import type { Column } from "./model";
import { charts } from "../../i18n/charts";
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
it("keeps P19 metric gaps, labels and partial-page notice in the adaptive viewport", () => {
  const columns = [
    { id: "label", key: "label", title: "Товар", type: "text" },
    { id: "n", key: "n", title: "Штуки", type: "number" },
  ] as Column[];
  render(
    <TableChart
      id="t"
      name="Продажи"
      columns={columns}
      rows={[
        {
          id: "a",
          position: 0,
          cells: { label: "Товар А", n: "0" },
          version: 1,
        },
        {
          id: "b",
          position: 1,
          cells: { label: "Товар Б", n: null },
          version: 1,
        },
      ]}
      partial
    />,
  );
  const props = chart.mock.calls[0][0];
  expect(props.reportSource).toBe("ai_table:t");
  expect(props.metrics[0].data).toMatchObject({
    labels: ["Товар А", "Товар Б"],
    series: [{ values: [0, null] }],
    partial: true,
    reason: charts.loadedRows,
  });
});
it("explains why a table with no numeric columns has no chart", () => {
  render(
    <TableChart id="t" name="Таблица" columns={[]} rows={[]} partial={false} />,
  );
  expect(screen.getByText(charts.tableMetric)).toBeTruthy();
  expect(chart).not.toHaveBeenCalled();
});
