import { useMemo } from "react";
import Chart from "../../ui/Chart";
import { EmptyState } from "../../ui/primitives";
import { charts as c } from "../../i18n/charts";
import { finite } from "../../ui/chart-model";
import { display, type Column, type Row } from "./model";
export default function TableChart({
  id,
  name,
  columns,
  rows,
  partial,
}: {
  id: string;
  name: string;
  columns: Column[];
  rows: Row[];
  partial: boolean;
}) {
  const metrics = useMemo(() => {
    const label =
      columns.find((c) => c.type === "date") ??
      columns.find((c) =>
        ["date", "text", "select"].includes(c.type ?? "text"),
      ) ??
      columns[0];
    return columns
      .filter((c) =>
        ["number", "money", "percent", "formula"].includes(c.type ?? ""),
      )
      .map((column) => ({
        id: column.key,
        label: column.title,
        data: {
          labels: rows.map((row, i) =>
            label ? display(label, row.cells[label.key]) : String(i + 1),
          ),
          series: [
            {
              id: "total",
              label: column.title,
              values: rows.map((row) => {
                const v = row.cells[column.key];
                return v === null ||
                  v === undefined ||
                  (typeof v === "string" && !v.trim())
                  ? null
                  : finite(
                      (typeof v === "number" ? v : Number(v)) /
                        (column.type === "money" ? 100 : 1),
                    );
              }),
            },
          ],
          unit:
            column.type === "money"
              ? "₽"
              : column.type === "percent"
                ? "%"
                : "",
          aggregation:
            column.type === "percent" || column.type === "formula"
              ? ("none" as const)
              : ("sum" as const),
          partial,
          reason: partial ? c.loadedRows : undefined,
        },
      }));
  }, [columns, rows, partial]);
  if (!metrics.length) return <EmptyState reason={c.tableMetric} />;
  return (
    <Chart
      id={`table.${id}`}
      label={name}
      type="auto"
      values={metrics[0].data.series[0].values}
      metrics={metrics}
      basis={c.loadedRows}
      reportSource={`ai_table:${id}`}
    />
  );
}
