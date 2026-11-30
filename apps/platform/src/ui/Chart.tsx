import { BlockMenuHint } from "./BlockMenuHint";
import { BlockMenu } from "./BlockMenu";
import { use as register } from "echarts/core";
import { LineChart, BarChart, PieChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  MarkPointComponent,
} from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { LabelLayout } from "echarts/features";
import { ChartLine, ChartArea, ChartColumn, Layers, Percent, Table2 } from "lucide-react";
import { charts as t } from "../i18n/charts";
import type { components } from "../api/schema";
import { Button, EmptyState, Tooltip } from "./primitives";
import { marker, number, type ChartDataset, type ChartSettings, type ChartSeries } from "./chart-model";
import { chartMinHeight } from "./chart-options";
import { downloadPNG } from "./chart-download";
import { chartPoint, type ChartPoint } from "./chart-point";
import { p23 } from "../i18n/p23";
import "./charts.css";
import { renderChartSettings } from "./ChartSettingsSheet";
import { useChartView } from "./useChartView";
import { renderChartMenu } from "./ChartActions";

register([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  MarkPointComponent,
  PieChart,
  SVGRenderer,
  LabelLayout,
]);

export type { ChartSeries } from "./chart-model";

export type ChartProps = {
  values: (number | null)[];
  label: string;
  heading?: string;
  type?: "line" | "bar" | "waterfall" | "auto";
  period?: [string, string];
  previousPeriod?: [string, string];
  comparison?: "none" | "previous_period" | "previous_year";
  onComparisonChange?: (
    value: "none" | "previous_period" | "previous_year",
  ) => void;
  reportContext?: boolean;
  id?: string;
  previousValues?: (number | null)[];
  grain?: ChartSettings["grain"];
  metricOptions?: { id: string; label: string }[];
  metricId?: string;
  onMetricChange?: (id: string) => void;
  labels?: string[];
  dates?: string[];
  axisLabels?: string[];
  unit?: string;
  series?: ChartSeries[];
  categoryIds?: string[];
  pointIds?: string[];
  onPointClick?: (point: ChartPoint) => void;
  pointAttention?: (point: ChartPoint) => import("../explain/model").Attention | null | undefined;
  valueLabels?: "all" | "maximum";
  hideCompactValueLabels?: boolean;
  basis?: string;
  reason?: string;
  partial?: boolean;
  ranked?: boolean;
  /** H18: direct labels at the line ends, in addition to the legend. */
  endLabels?: boolean;
  guidance?: import("./use-chart-guidance").Guidance;
  annotations?: import("./use-chart-guidance").Guidance["annotations"];
  aggregation?: ChartDataset["aggregation"];
  waterfallUnit?: ChartDataset["waterfallUnit"];
  metrics?: {
    id: string;
    label: string;
    data: ChartDataset;
    breakdowns?: { id: string; label: string; data: ChartDataset }[];
  }[];
  breakdowns?: { id: string; label: string; data: ChartDataset }[];
  initialSettings?: ChartSettings;
  snapshot?: boolean;
  reportSource?: string;
  reportQuery?: components["schemas"]["Query"];
};

export default function Chart(props: ChartProps) {
  const screen = useChartView(props);
  const {
    label, chartId, preferences, settings, metric, dataset, views, view, sourceGrain,
    effective, comparable, previousName, setCompare, data, figure, plot, instance,
    activate, titleId, descriptionId, setActive, width, setOpen, error, compact,
    title, empty, selected, guidance, action, identities, readout, legendDisplay,
    viewName, legend, total,
  } = screen;
  return (
    <BlockMenu title={label} kind="chart" evidence={{ basis: props.basis, reason: props.reason, complete: data.incomplete ? false : props.partial === false ? true : undefined, period: props.period?.map(day => day.split("-").reverse().join(".")).join(" — ") }} download={!empty && view !== "table" ? () => action(() => downloadPNG(figure.current!, title, data)) : undefined}>
    <figure
      ref={figure}
      className="chart-figure chart-panel"
      data-chart-id={chartId}
      data-compact={compact || undefined}
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
    >
      <div className="chart-heading">
        <div>
          {compact ? (
            <>
              {props.heading ? <span id={titleId} className="sr-only">{title}</span>
                : <h2 id={titleId} className="sr-only">{title}</h2>}
              {!props.heading && title.length > (metric?.label ?? label).length && <p className="small muted chart-caption" aria-hidden="true">
                {title.slice((metric?.label ?? label).length).replace(/^ · /, "")}
              </p>}
            </>
          ) : (
            <BlockMenuHint title={label}><h2 id={titleId}>{title}</h2></BlockMenuHint>
          )}
          <p
            id={descriptionId}
            className={
              data.incomplete ? "small muted chart-incomplete" : "sr-only"
            }
            title={
              data.incomplete
                ? (dataset.reason ?? props.reason ?? t.incomplete)
                : undefined
            }
          >
            {data.incomplete
              ? (dataset.reason ?? props.reason ?? t.incomplete)
              : t.helpText}
          </p>
        </div>
        <div className="chart-toolbar">
          {total}
          <div className="chart-views" role="group" aria-label={t.view}>
            {views.map((v) => {
              const Icon = {
                line: ChartLine,
                area: ChartArea,
                bar: ChartColumn,
                stacked: Layers,
                percent: Percent,
                waterfall: ChartColumn,
                table: Table2,
              }[v];
              return (
                <Tooltip key={v} text={viewName(v)}>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={viewName(v)}
                    aria-pressed={view === v}
                    onClick={() =>
                      preferences.update({
                        view: v,
                        mode:
                          v === "percent"
                            ? "share"
                            : view === "percent"
                              ? "absolute"
                              : settings.mode,
                      })
                    }
                  >
                    <Icon size={16} />
                  </Button>
                </Tooltip>
              );
            })}
          </div>
          {comparable && (
            <div className="chart-compare" role="group" aria-label={t.compare}>
              <Button
                size="compact"
                variant="ghost"
                aria-pressed={effective.compare === "previous"}
                onClick={() => setCompare(effective.compare !== "previous")}
              >
                {previousName}
              </Button>
              {effective.compare === "previous" &&
                effective.mode === "absolute" &&
                dataset.series.filter((s) => !settings.hidden.includes(s.id))
                  .length > 1 &&
                (["total", "series"] as const).map((by) => (
                  <Button
                    key={by}
                    size="compact"
                    variant="ghost"
                    aria-pressed={settings.compare_by === by}
                    onClick={() => preferences.update({ compare_by: by })}
                  >
                    {t.compareBy[by]}
                  </Button>
                ))}
            </div>
          )}
          {legendDisplay === "menu" && (
            <Button variant="ghost" onClick={() => setOpen(true)}>
              {t.seriesCount} · {identities.length}
            </Button>
          )}
          {data.time &&
            dataset.aggregation !== "none" &&
            sourceGrain === "day" && (
              <div className="chart-grain" role="group" aria-label={t.grain}>
                {(["day", "week"] as const).map((grain) => (
                  <Button
                    key={grain}
                    size="compact"
                    variant="ghost"
                    aria-pressed={effective.grain === grain}
                    onClick={() => preferences.update({ grain })}
                  >
                    {t.grains[grain]}
                  </Button>
                ))}
              </div>
            )}
          {renderChartSettings(screen)}
          {renderChartMenu(screen)}
        </div>
      </div>
      {legend}
      {data.outside && <p className="chart-notice">{t.outOfRange}</p>}
      {data.missingPrevious && <p className="chart-notice">{t.noPrevious}</p>}
      {view !== "table" &&
        (empty ? (
          <EmptyState
            title={t.missing}
            reason={
              data.noSeries ? t.noSeries : (props.reason ?? t.unavailable)
            }
          />
        ) : (
          <div
            ref={plot}
            className="chart"
            style={{
              height: chartMinHeight(data, view, width),
              minHeight: chartMinHeight(data, view, width),
            }}
            role="img"
            tabIndex={0}
            aria-label={`${label}. ${t.helpText}`}
            onKeyDown={(event) => {
              if (event.key === "Enter" && props.onPointClick) {
                event.preventDefault();
                activate(selected, 0);
              }
              if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
                event.preventDefault();
                const next =
                  (selected +
                    (event.key === "ArrowRight" ? 1 : -1) +
                    data.labels.length) %
                  data.labels.length;
                setActive(next);
                instance.current?.dispatchAction({
                  type: "showTip",
                  seriesIndex: view === "waterfall" ? 1 : 0,
                  dataIndex: next,
                });
              }
            }}
          />
        ))}
      {view === "table" && (
        <div className="chart-table table-scroll" tabIndex={0}>
          <table>
            <caption className="sr-only">{t.table}</caption>
            <thead>
              <tr>
                <th scope="col">{t.date}</th>
                {data.details.map((s) => (
                  <th key={s.id} scope="col">
                    {marker(s.id)} {s.label} · {data.detailUnit}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.labels.map((name, i) => (
                <tr key={`${name}:${i}`}>
                  <th scope="row">{name}</th>
                  {data.details.map((s, seriesIndex) => (
                    <td key={s.id} className="numeric">
                      {props.onPointClick &&
                      chartPoint(data, i, seriesIndex) ? (
                        <button
                          className="text-link"
                          aria-label={`${p23.open}: ${name} · ${s.label}`}
                          onClick={() => activate(i, seriesIndex)}
                        >
                          {number(s.values[i])}
                        </button>
                      ) : (
                        number(s.values[i])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {guidance && (
        <div className="chart-guidance small muted">
          {guidance.plans.some((p) => p.plan !== null) && (
            <span>
              {t.plan}:{" "}
              {guidance.plans
                .filter((p) => p.plan !== null)
                .map((p) => `${p.month} · ${number(Number(p.plan))} ₽`)
                .join("; ")}
            </span>
          )}
          {guidance.plans
            .filter((p) => p.forecast !== null)
            .map((p) => (
              <span key={p.month} title={p.reason ?? undefined}>
                {t.forecast}: {number(Number(p.forecast))} ₽
              </span>
            ))}
          {guidance.annotations.length > 0 && (
            <details>
              <summary>
                {t.annotations} · {guidance.annotations.length}
              </summary>
              <ul>
                {guidance.annotations.map((a, i) => (
                  <li key={i}>
                    {a.day.split("-").reverse().join(".")} · {a.label}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
      <figcaption>
        <output
          className="chart-readout sr-only"
          aria-live="polite"
          aria-atomic="true"
        >
          {data.labels[selected]}
          {data.labels.length ? " · " : ""}
          {readout}
        </output>
        <div className="small muted" role="status">
          {preferences.status === "saving"
            ? t.saving
            : preferences.status === "saved"
              ? t.saved
              : ""}
          {preferences.status === "error" && (
            <Button variant="ghost" onClick={preferences.retry}>
              {t.saveError}
            </Button>
          )}
          {error && <span role="alert">{error}</span>}
        </div>
      </figcaption>
    </figure></BlockMenu>
  );
}
