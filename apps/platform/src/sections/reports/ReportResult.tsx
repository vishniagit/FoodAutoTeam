import { lazy, Suspense, useState } from "react";
import { Card, Kpi, EmptyState, Skeleton, Badge } from "../../ui/primitives";
import { Data } from "../tables/shared";
import {
  chartData,
  label,
  number,
  numeric,
  type Result,
  type Catalog,
  type Metric,
} from "./model";
import { r } from "./copy";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { objectActions } from "../../ui/ContextMenu";
import { p24 } from "../../i18n/p24";
const Chart = lazy(() => import("../../ui/Chart"));
export function Value({
  metric,
  unit = "",
}: {
  metric?: Metric;
  unit?: string;
}) {
  if (!metric || !metric.complete || metric.value == null)
    return (
      <span className="muted" title={metric?.reason ?? r.empty}>
        —
        {metric?.known_value != null && (
          <small>
            {" "}
            · {r.partial}: {number(metric.known_value)} {unit}
          </small>
        )}
      </span>
    );
  return (
    <span className="numeric">
      {number(metric.value)} {unit}
    </span>
  );
}
export default function ReportResult({
  data,
  catalog,
  kind,
  chartId = "report.preview",
  reportQuery,
  initialSettings,
}: {
  data: Result;
  catalog: Catalog;
  kind: string;
  chartId?: string;
  reportQuery?: import("./model").Query;
  initialSettings?: import("../../ui/chart-model").ChartSettings;
}) {
  const [metric, setMetric] = useState("");
  const metrics = Object.keys(data.totals.metrics),
    dims = Object.keys(data.rows[0]?.dimensions ?? {}),
    key = metrics.includes(metric) ? metric : metrics[0];
  const meta = catalog.metrics.find((m) => m.key === key),
    chart = chartData(data, key),
    incomplete = Object.values(data.totals.metrics).some((m) => !m.complete),
    compared = !!data.previous_period;
  const name = (key: string) =>
    catalog.metrics.find((m) => m.key === key)?.name ??
    catalog.dimensions.find((m) => m.key === key)?.name ??
    key;
  if (!data.rows.length)
    return (
      <EmptyState title={r.empty} reason={data.notes.join(" · ") || r.reason} />
    );
  const graph = ["line", "bar", "waterfall"].includes(kind);
  const lineAllowed = !!dims.find(
    (k) =>
      ["day", "week", "month"].includes(k) ||
      catalog.dimensions.find((d) => d.key === k)?.name.includes("Дата"),
  );
  const scale = meta?.unit === "₽" ? 1000 : 1;
  const scaled = (value: number | null) =>
    value === null ? null : value / scale;
  const waterfallLabels = data.rows.map(
    (row) =>
      Object.entries(row.dimensions)
        .map(([key, value]) => label(key, value))
        .join(" · ") || r.total,
  );
  const waterfallAllowed =
    meta?.formula.startsWith("SUM(") &&
    meta.unit !== "%" &&
    !data.truncated &&
    data.rows.every((row) => numeric(row.metrics[key]) !== null) &&
    numeric(data.totals.metrics[key]) !== null;
  return (
    <div className="stack" data-testid="report-result">
      {incomplete && <Badge tone="warning">{r.incomplete}</Badge>}
      {data.truncated && <p className="small muted">{r.truncated}</p>}
      {data.notes
        .filter((note) => !note.startsWith(r.financialNote))
        .map((note) => (
          <p className="small muted" key={note}>
            {note}
          </p>
        ))}
      {kind === "kpi" && (
        <div className="kpi-row">
          {metrics.map((key) => (
            <Kpi
              key={key}
              label={name(key)}
              value={
                <Value
                  metric={data.totals.metrics[key]}
                  unit={catalog.metrics.find((m) => m.key === key)?.unit}
                />
              }
              hint={data.totals.metrics[key].reason ?? r.total}
            />
          ))}
        </div>
      )}
      {graph && (
        <>
          {kind === "line" && !lineAllowed ? (
            <p>{r.lineHint}</p>
          ) : kind === "waterfall" && !waterfallAllowed ? (
            <p>{r.waterfallHint}</p>
          ) : (
            <Suspense fallback={<Skeleton rows={5} />}>
              <Chart
                id={chartId}
                grain={dims.includes("month") ? "month" : dims.includes("week") ? "week" : "day"}
                reportQuery={reportQuery}
                initialSettings={initialSettings}
                metricId={key}
                metricOptions={metrics.map((id) => ({ id, label: name(id) }))}
                onMetricChange={setMetric}
                previousValues={chart.previousValues?.map(scaled)}
                partial={data.truncated || incomplete}
                basis={data.notes.join(" · ") || r.total}
                label={name(key)}
                type={kind as "line" | "bar" | "waterfall"}
                labels={
                  kind === "waterfall"
                    ? [...waterfallLabels, r.total]
                    : chart.labels
                }
                axisLabels={
                  kind === "waterfall"
                    ? [...waterfallLabels, r.total]
                    : chart.labels
                }
                values={
                  kind === "waterfall"
                    ? [
                        ...data.rows.map((row) =>
                          scaled(numeric(row.metrics[key])),
                        ),
                        scaled(numeric(data.totals.metrics[key])),
                      ]
                    : chart.values.map(scaled)
                }
                series={
                  kind === "waterfall"
                    ? undefined
                    : chart.series?.map((s) => ({
                        ...s,
                        values: s.values.map(scaled),
                        previousValues: s.previousValues?.map(scaled),
                      }))
                }
                categoryIds={
                  kind === "waterfall" ? undefined : chart.categoryIds
                }
                unit={scale === 1000 ? r.thousand : (meta?.unit ?? "")}
                valueLabels="maximum"
              />
            </Suspense>
          )}
        </>
      )}
      {kind === "pivot" && dims.length >= 2 ? (
        <Pivot data={data} catalog={catalog} />
      ) : (
        <Data
          caption={r.tableData}
          headings={[
            ...dims.map(name),
            ...metrics.flatMap((key) => [
              `${name(key)} · ${catalog.metrics.find((m) => m.key === key)?.unit ?? ""}`,
              ...(compared
                ? [`${name(key)} · ${r.previous}`, `${name(key)} · ${r.delta}`]
                : []),
            ]),
            p24.actions,
          ]}
        >
          {data.rows.map((row, i) => (
            <ContextTableRow
              key={i}
              label={
                dims
                  .map((key) => label(key, row.dimensions[key]))
                  .join(" · ") || String(i + 1)
              }
              actions={objectActions({
                href: location.pathname + location.search,
                code: JSON.stringify(row.dimensions),
              })}
            >
              {dims.map((key) => (
                <th scope="row" key={key}>
                  {label(key, row.dimensions[key])}
                </th>
              ))}
              {metrics.map((key) => (
                <MetricCells
                  key={key}
                  current={row.metrics[key]}
                  previous={row.previous?.[key]}
                  delta={row.delta?.[key]}
                  compared={compared}
                />
              ))}
            </ContextTableRow>
          ))}
          <tr>
            {dims.length > 0 && (
              <th scope="row" colSpan={dims.length}>
                {r.total}
              </th>
            )}
            {metrics.map((key) => (
              <MetricCells
                key={key}
                current={data.totals.metrics[key]}
                previous={data.totals.previous?.[key]}
                delta={data.totals.delta?.[key]}
                compared={compared}
              />
            ))}
          </tr>
        </Data>
      )}
      {kind === "pivot" && dims.length >= 2 && compared && (
        <Card title={r.previous}>
          {metrics.map((key) => (
            <p key={key}>
              {name(key)}: <Value metric={data.totals.previous?.[key]} /> ·{" "}
              {r.delta}: {number(data.totals.delta?.[key])}
            </p>
          ))}
        </Card>
      )}
    </div>
  );
}
function MetricCells({
  current,
  previous,
  delta,
  compared,
}: {
  current: Metric;
  previous?: Metric;
  delta?: string | null;
  compared: boolean;
}) {
  return (
    <>
      <td>
        <Value metric={current} />
      </td>
      {compared && (
        <>
          <td>
            <Value metric={previous} />
          </td>
          <td>{number(delta)}</td>
        </>
      )}
    </>
  );
}
function Pivot({ data, catalog }: { data: Result; catalog: Catalog }) {
  const dims = Object.keys(data.rows[0].dimensions),
    first = dims[0],
    rest = dims.slice(1),
    metrics = Object.keys(data.totals.metrics);
  const key = (row: Result["rows"][number]) =>
    rest.map((k) => label(k, row.dimensions[k])).join(" · ");
  const columns = [...new Set(data.rows.map(key))],
    groups = [
      ...new Set(data.rows.map((row) => label(first, row.dimensions[first]))),
    ];
  const cells = new Map(
    data.rows.map((row) => [
      `${label(first, row.dimensions[first])}\u0000${key(row)}`,
      row,
    ]),
  );
  return (
    <Data
      caption={r.pivot}
      headings={[
        catalog.dimensions.find((d) => d.key === first)?.name ?? first,
        ...columns.flatMap((col) =>
          metrics.map(
            (m) =>
              `${col} · ${catalog.metrics.find((v) => v.key === m)?.name ?? m}`,
          ),
        ),
      ]}
    >
      {groups.map((group) => (
        <tr key={group}>
          <th scope="row">{group}</th>
          {columns.flatMap((col) =>
            metrics.map((m) => (
              <td key={`${col}:${m}`}>
                <Value metric={cells.get(`${group}\u0000${col}`)?.metrics[m]} />
              </td>
            )),
          )}
        </tr>
      ))}
      <tr>
        <th scope="row">{r.total}</th>
        <td colSpan={columns.length * metrics.length}>
          {metrics.map((m) => (
            <span key={m}>
              {catalog.metrics.find((v) => v.key === m)?.name}:{" "}
              <Value metric={data.totals.metrics[m]} />{" "}
            </span>
          ))}
        </td>
      </tr>
    </Data>
  );
}
