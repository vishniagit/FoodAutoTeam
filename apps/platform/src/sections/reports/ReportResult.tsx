import { TableRows } from "../../ui/TableRows";
import { AttentionFilter, AttentionTable, hasAttention, useAttentionFilter } from "../../explain/AttentionFilter";
import { attentionTitle } from "../../ui/Attention";
import { ExplainValue } from "../../explain/ExplainValue";
import { useExplain } from "../../explain/context";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Fragment, Suspense, useState, type ReactNode } from "react";
import { tableGroupId } from "../../ui/table-settings";
import { Kpi, EmptyState, Skeleton, Badge, Button } from "../../ui/primitives";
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
import { u } from "./ui-copy";
import { recommendedChartView } from "../../ui/chart-layout";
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
  previewRows,
  emptyAction,
}: {
  data: Result;
  catalog: Catalog;
  kind: string;
  chartId?: string;
  reportQuery?: import("./model").Query;
  initialSettings?: import("../../ui/chart-model").ChartSettings;
  previewRows?: number;
  emptyAction?: ReactNode;
}) {
  const tableBase =
    chartId.split(".").length >= 3
      ? chartId.slice(0, chartId.lastIndexOf("."))
      : chartId;
  const explain = useExplain();
  const request = (metric: string, row?: Result["rows"][number]): ExplainRequest | undefined => {
    if (!reportQuery) return undefined;
    return {
      source: "report", metric, period: fixedPeriod(data.period), compare: reportQuery.compare ?? null,
      filters: { report_source: data.source, filters: reportQuery.filters, selection: row?.dimensions, date_column: reportQuery.date_column,
        known: row ? !row.metrics[metric]?.complete && row.metrics[metric]?.known_value != null
          : !data.totals.metrics[metric]?.complete && data.totals.metrics[metric]?.known_value != null },
    };
  };
  const [metric, setMetric] = useState("");
  const [drill, setDrill] = useState<
    import("../../ui/chart-point").ChartPoint | null
  >(null);
  const metrics = Object.keys(data.totals.metrics),
    dims = Object.keys(data.rows[0]?.dimensions ?? {}),
    key = metrics.includes(metric) ? metric : metrics[0];
  const meta = catalog.metrics.find((m) => m.key === key),
    chart = chartData(data, key),
    incomplete = Object.values(data.totals.metrics).some((m) => !m.complete),
    compared = !!data.previous_period && !previewRows;
  const aggregation = meta?.formula.startsWith("SUM(")
    ? ("sum" as const)
    : ("none" as const);
  const name = (key: string) => key === "drr" ? r.drr :
    catalog.metrics.find((m) => m.key === key)?.name ??
    catalog.dimensions.find((m) => m.key === key)?.name ??
    key;
  if (!data.rows.length)
    return (
      <EmptyState
        title={r.empty}
        reason={data.notes.join(" · ") || r.reason}
        action={emptyAction}
      />
    );
  const displayKind =
    kind === "auto"
      ? recommendedChartView({
          labels: chart.labels,
          dates: chart.dates,
          series: chart.series ?? [
            { id: "total", label: name(key), values: chart.values },
          ],
          unit: meta?.unit ?? "",
          aggregation,
        })
      : kind;
  const graph = ["line", "bar", "waterfall", "percent"].includes(displayKind);
  const lineAllowed = !!dims.find(
    (k) =>
      ["day", "week", "month"].includes(k) ||
      catalog.dimensions.find((d) => d.key === k)?.name.includes("Дата"),
  );
  const visibleRows = drill
    ? data.rows.filter(
        (row) =>
          (!drill.provider || row.dimensions.provider === drill.provider) &&
          (drill.pointId === "total" ||
            drill.pointId === JSON.stringify(row.dimensions) ||
            Object.values(row.dimensions).includes(drill.pointId)),
      )
    : data.rows;
  const time = dims.find((dimension) => ["day", "week", "month"].includes(dimension));
  const byPoint = new Map(data.rows.map((row) => [
    chart.series && time ? `${row.dimensions[time]}:${row.dimensions.provider}` : JSON.stringify(row.dimensions),
    row,
  ]));
  const waterfallLabels = data.rows.map(
    (row) =>
      Object.entries(row.dimensions)
        .map(([key, value]) => label(key, value, data.sku_names))
        .join(" · ") || r.total,
  );
  const waterfallAllowed =
    dims.length === 1 &&
    !lineAllowed &&
    meta?.formula.startsWith("SUM(") &&
    meta.unit !== "%" &&
    !data.truncated &&
    data.rows.every((row) => numeric(row.metrics[key]) !== null) &&
    numeric(data.totals.metrics[key]) !== null;
  return (
    <ScreenLayout
      page="reports:result"
      className="stack r3-report-result"
      data-testid="report-result"
    >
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
        <ScreenBlock id="summary" title={layoutCopy.summary}>
          <div className="kpi-row">
          {metrics.map((key) => (
            <Kpi
              key={key}
              label={name(key)}
              explain={request(key)}
              attention={data.totals.metrics[key].attention ? {
                level: data.totals.metrics[key].attention.level, label: data.totals.metrics[key].attention.text,
                title: attentionTitle(data.totals.metrics[key].attention),
              } : undefined}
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
        </ScreenBlock>
      )}
      {graph && (
        <>
          {kind === "line" && !lineAllowed ? (
            <p>{r.lineHint}</p>
          ) : kind === "waterfall" && !waterfallAllowed ? (
            <p>{r.waterfallHint}</p>
          ) : (
            <Suspense fallback={<Skeleton rows={5} />}>
              <ScreenBlock
                id={`chart-${String(kind).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
                key={kind}
                title={layoutCopy.chart}
              >
                <Chart
                key={kind}
                snapshot
                id={chartId}
                grain={
                  dims.includes("month")
                    ? "month"
                    : dims.includes("week")
                      ? "week"
                      : "day"
                }
                reportQuery={reportQuery}
                initialSettings={
                  initialSettings
                    ? {
                        ...initialSettings,
                        view: displayKind as import("../../ui/chart-model").ChartSettings["view"],
                      }
                    : undefined
                }
                metricId={key}
                pointAttention={(point) => {
                  const row = kind === "waterfall" && point.pointId === "total" ? data.totals :
                    byPoint.get(chart.series && time ? `${point.pointId}:${point.provider}` : point.pointId ?? "");
                  return row?.metrics[key]?.attention;
                }}
                metricOptions={metrics.map((id) => ({ id, label: name(id) }))}
                onMetricChange={setMetric}
                reportContext
                period={[data.period.since, data.period.until]}
                previousPeriod={
                  data.previous_period
                    ? [data.previous_period.since, data.previous_period.until]
                    : undefined
                }
                comparison={reportQuery?.compare ?? "none"}
                pointIds={
                  kind === "waterfall"
                    ? [
                        ...data.rows.map((row) =>
                          JSON.stringify(row.dimensions),
                        ),
                        "total",
                      ]
                    : chart.pointIds
                }
                onPointClick={(point) => {
                  const row = data.rows.find((r) => JSON.stringify(r.dimensions) === point.pointId ||
                    (r.dimensions.provider === point.provider && Object.values(r.dimensions).includes(point.pointId)));
                  const payload = request(key, row);
                  if (explain && payload && (row || point.pointId === "total")) explain(payload);
                  else setDrill(point);
                }}
                dates={kind === "waterfall" ? undefined : chart.dates}
                previousValues={chart.previousValues}
                partial={data.truncated || incomplete}
                basis={data.notes.join(" · ") || r.total}
                label={name(key)}
                type={
                  kind === "auto"
                    ? "auto"
                    : (kind as "line" | "bar" | "waterfall")
                }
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
                        ...data.rows.map((row) => numeric(row.metrics[key])),
                        numeric(data.totals.metrics[key]),
                      ]
                    : chart.values
                }
                series={
                  kind === "waterfall"
                    ? undefined
                    : chart.series?.map((s) => ({
                        ...s,
                        values: s.values,
                        previousValues: s.previousValues,
                      }))
                }
                categoryIds={
                  kind === "waterfall" ? undefined : chart.categoryIds
                }
                unit={meta?.unit ?? ""}
                aggregation={aggregation}
                valueLabels="maximum"
              />
              </ScreenBlock>
            </Suspense>
          )}
        </>
      )}
      {drill && (
        <div className="row">
          <Badge>{drill.label}</Badge>
          <Button onClick={() => setDrill(null)}>{r.allRows}</Button>
        </div>
      )}
      {(kind === "pivot" || displayKind === "table") && (
        <ScreenBlock id="registry" title={r.tableData}>
          {kind === "pivot" && dims.length >= 2 ? (
        <Pivot
          tableId={`${tableBase}.pivot`}
          data={
            previewRows
              ? { ...data, rows: data.rows.slice(0, previewRows) }
              : data
          }
          catalog={catalog}
          request={request}
        />
      ) : (
        (displayKind === "table" || kind === "pivot") && (
          <AttentionTable rows={visibleRows} marked={(row) => hasAttention(row.metrics)}>{(filtered) => (
          <Data
            tableId={`${tableBase}.table`}
            columnIds={[
              ...dims,
              ...metrics.flatMap((key) => [
                key,
                ...(compared
                  ? [
                      `${key}__previous`,
                      `${key}__delta`,
                      `${key}__delta_percent`,
                    ]
                  : []),
              ]),
              ...(!previewRows ? ["actions"] : []),
            ]}
            caption={r.tableData}
            headings={[
              ...dims.map(name),
              ...metrics.flatMap((key) => [
                `${name(key)} · ${catalog.metrics.find((m) => m.key === key)?.unit ?? ""}`,
                ...(compared
                  ? [
                      `${name(key)} · ${r.previous}`,
                      `${name(key)} · ${r.delta}`,
                      `${name(key)} · ${r.deltaPercent}`,
                    ]
                  : []),
              ]),
              ...(!previewRows ? [p24.actions] : []),
            ]}
          >
            {filtered
              .slice(0, previewRows ?? filtered.length)
              .map((row, i) =>
                previewRows ? (
                  <tr key={i}>
                    {dims.map((key) => (
                      <th scope="row" key={key}>
                        {label(key, row.dimensions[key], data.sku_names)}
                      </th>
                    ))}
                    {metrics.map((key) =>
                      metricCells({
                        cellKey: key,
                        request: request(key, row),
                        current: row.metrics[key],
                        previous: row.previous?.[key],
                        delta: row.delta?.[key],
                        deltaPercent: row.delta_percent?.[key],
                        unit: catalog.metrics.find((m) => m.key === key)
                              ?.unit,
                            compared: compared,
                      }),
                    )}
                  </tr>
                ) : (
                  <ContextTableRow
                    key={i}
                    label={
                      dims
                        .map((key) => label(key, row.dimensions[key], data.sku_names))
                        .join(" · ") || String(i + 1)
                    }
                    actions={objectActions({
                      href: location.pathname + location.search,
                      code: JSON.stringify(row.dimensions),
                    })}
                  >
                    {dims.map((key) => (
                      <th scope="row" key={key}>
                        {label(key, row.dimensions[key], data.sku_names)}
                      </th>
                    ))}
                    {metrics.map((key) =>
                      metricCells({
                        cellKey: key,
                        request: request(key, row),
                        current: row.metrics[key],
                        previous: row.previous?.[key],
                        delta: row.delta?.[key],
                        deltaPercent: row.delta_percent?.[key],
                        unit: catalog.metrics.find((m) => m.key === key)
                              ?.unit,
                            compared: compared,
                      }),
                    )}
                  </ContextTableRow>
                ),
              )}
            <tr>
              {dims.length > 0 && (
                <th scope="row" colSpan={dims.length}>
                  {r.total}
                </th>
              )}
              {metrics.map((key) =>
                metricCells({
                  cellKey: key,
                  request: request(key),
                  current: data.totals.metrics[key],
                  previous: data.totals.previous?.[key],
                  delta: data.totals.delta?.[key],
                  deltaPercent: data.totals.delta_percent?.[key],
                  unit: catalog.metrics.find((m) => m.key === key)?.unit,
                  compared: compared,
                }),
              )}
            </tr>
          </Data>
          )}</AttentionTable>
        )
      )}
        </ScreenBlock>
      )}
      {previewRows &&
        ["table", "pivot"].includes(kind) &&
        (data.row_count > previewRows || data.previous_period) && (
          <p className="small muted">{u.previewRows}</p>
        )}
    </ScreenLayout>
  );
}
function metricCells({
  cellKey,
  request,
  current,
  previous,
  delta,
  compared,
  deltaPercent,
  unit = "",
}: {
  cellKey?: string;
  request?: ExplainRequest;
  deltaPercent?: string | null;
  unit?: string;
  current?: Metric;
  previous?: Metric;
  delta?: string | null;
  compared: boolean;
}) {
  return (
    <Fragment key={cellKey}>
      <td className="numeric">
        <ExplainValue request={current ? request : undefined} attention={current?.attention}>
          <Value metric={current} unit={unit} />
        </ExplainValue>
      </td>
      {compared && (
        <>
          <td className="numeric">
            <Value metric={previous} unit={unit} />
          </td>
          <td className="numeric">
            {number(delta)} {delta == null ? "" : unit}
          </td>
          <td className="numeric">
            {number(deltaPercent)} {deltaPercent == null ? "" : "%"}
          </td>
        </>
      )}
    </Fragment>
  );
}
function Pivot({
  data,
  catalog,
  tableId,
  request,
}: {
  request: (metric: string, row?: Result["rows"][number]) => ExplainRequest | undefined;
  data: Result;
  catalog: Catalog;
  tableId: string;
}) {
  const dims = Object.keys(data.rows[0].dimensions),
    first = dims[0],
    rest = dims.slice(1),
    metrics = Object.keys(data.totals.metrics);
  const key = (row: Result["rows"][number]) =>
    rest.map((k) => label(k, row.dimensions[k])).join(" · ");
  const columnLabels = new Map(
    data.rows.map((row) => [
      key(row),
      rest.map((k) => label(k, row.dimensions[k], data.sku_names)).join(" · "),
    ]),
  );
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
  const compared = !!data.previous_period;
  const filtered = useAttentionFilter(groups, (group) =>
    data.rows.some((row) => label(first, row.dimensions[first]) === group && hasAttention(row.metrics)) ||
    !!data.marginals?.rows?.some((row) => label(first, row.dimensions[first]) === group && hasAttention(row.metrics)));
  const headings = (prefix: string) =>
    metrics.flatMap((m) => {
      const meta = catalog.metrics.find((v) => v.key === m);
      return [
        `${prefix} · ${meta?.name ?? m} · ${meta?.unit ?? ""}`,
        ...(compared ? [r.previous, r.delta, r.deltaPercent] : []),
      ];
    });
  const values = (row?: Result["rows"][number]) =>
    metrics.map((m) =>
      metricCells({
        cellKey: m,
        request: request(m, row),
        current: row?.metrics[m],
        previous: row?.previous?.[m],
        delta: row?.delta?.[m],
        deltaPercent: row?.delta_percent?.[m],
        unit: catalog.metrics.find((v) => v.key === m)?.unit,
        compared: compared,
      }),
    );
  return (
    <>
    <AttentionFilter {...filtered.controls} />
    <TableRows
      tableId={tableId}
      wide
      columnIds={[
        first,
        ...[
          ...columns.map((prefix) => `group:${tableGroupId(prefix)}`),
          "total",
        ].flatMap((prefix) =>
          metrics.flatMap((m) => [
            `${prefix}:${m}`,
            ...(compared
              ? [
                  `${prefix}:${m}:previous`,
                  `${prefix}:${m}:delta`,
                  `${prefix}:${m}:delta_percent`,
                ]
              : []),
          ]),
        ),
      ]}
      caption={r.pivot}
      headings={[
        catalog.dimensions.find((d) => d.key === first)?.name ?? first,
        ...columns.flatMap((column) => headings(columnLabels.get(column) ?? column)),
        ...headings(r.total),
      ]}
    >
      {filtered.rows.map((group) => (
        <tr key={group}>
          <th scope="row">
            {first === "sku" || first === "sku_id" ? label(first, group, data.sku_names) : group}
          </th>
          {columns.flatMap((col) => values(cells.get(`${group}\u0000${col}`)))}
          {values(
            data.marginals?.rows?.find(
              (row) => label(first, row.dimensions[first]) === group,
            ),
          )}
        </tr>
      ))}
      <tr>
        <th scope="row">{r.total}</th>
        {columns.flatMap((col) =>
          values(data.marginals?.columns?.find((row) => key(row) === col)),
        )}
        {values(data.totals)}
      </tr>
    </TableRows>
    </>
  );
}
