import { lazy, Suspense, useState } from "react";
import { Card, Skeleton } from "./primitives";
import { charts as t } from "../i18n/charts";
import { defaults, type ChartDataset, type ChartSettings } from "./chart-model";
import type { components } from "../api/schema";
const Chart = lazy(() => import("./Chart"));
export function readChartTransfer(owner: string) {
  const token = new URLSearchParams(window.location.search).get("chart");
  if (!token || !/^[a-f0-9-]{36}$/.test(token)) return null;
  try {
    const text = sessionStorage.getItem("slimteam.chart-transfer." + token);
    if (!text || text.length > 2_000_000) return null;
    const value = JSON.parse(text) as {
      label: string;
      data: ChartDataset;
      settings: ChartSettings;
      basis: string;
      at: number;
      source?: string;
      owner?: string;
      query?: components["schemas"]["Query"];
    };
    if (
      value.owner !== owner ||
      !value.data ||
      typeof value.label !== "string" ||
      typeof value.basis !== "string" ||
      Date.now() - value.at > 3_600_000 ||
      !Number.isFinite(value.at)
    )
      return null;
    if (
      !Array.isArray(value.data.labels) ||
      !value.data.labels.every((v) => typeof v === "string") ||
      !Array.isArray(value.data.series) ||
      !value.data.series.every(
        (s) =>
          typeof s.id === "string" &&
          typeof s.label === "string" &&
          Array.isArray(s.values) &&
          s.values.every(
            (v) => v === null || (typeof v === "number" && Number.isFinite(v)),
          ),
      )
    )
      return null;
    if (
      !value.settings ||
      ![
        "line",
        "area",
        "bar",
        "stacked",
        "percent",
        "waterfall",
        "table",
      ].includes(value.settings.view) ||
      !Array.isArray(value.settings.hidden)
    )
      return null;
    return value;
  } catch {
    return null;
  }
}
export default function ChartTransfer({ owner }: { owner: string }) {
  const [value] = useState(() => readChartTransfer(owner));
  if (!value) return null;
  return (
    <Card title={t.snapshot}>
      <p className="small muted">{t.snapshotHint}</p>
      <Suspense fallback={<Skeleton rows={5} />}>
        <Chart
          id="report-transfer"
          label={value.label}
          values={value.data.series[0]?.values ?? []}
          series={value.data.series}
          labels={value.data.labels}
          dates={value.data.dates}
          unit={value.data.unit}
          grain={value.data.grain}
          categoryIds={value.data.categoryIds}
          basis={value.basis}
          reason={value.data.reason}
          partial={value.data.partial}
          aggregation={value.data.aggregation}
          initialSettings={{ ...defaults, ...value.settings }}
          type={value.settings.view === "waterfall" ? "waterfall" : "line"}
          snapshot
        />
      </Suspense>
    </Card>
  );
}
