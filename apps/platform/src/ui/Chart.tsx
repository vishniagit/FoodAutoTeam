import { useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import * as Modal from "@radix-ui/react-dialog";
import { init, use as register, type EChartsType } from "echarts/core";
import { LineChart, BarChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
} from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import {
  MoreHorizontal,
  ChartLine,
  ChartArea,
  ChartColumn,
  Layers,
  Percent,
  Table2,
  Maximize2,
  Settings2,
  X,
} from "lucide-react";
import { charts as t } from "../i18n/charts";
import type { components } from "../api/schema";
import { Context } from "../lab/context";
import { Button, EmptyState, Tooltip } from "./primitives";
import PeriodPicker, { periodLabel } from "./PeriodPicker";
import {
  defaults,
  datasetGrain,
  chartShares,
  availableViews,
  stableChartId,
  marker,
  number,
  prepareChart,
  type ChartDataset,
  type ChartSettings,
  type ChartSeries,
} from "./chart-model";
import { chartOptions } from "./chart-options";
import { downloadCSV, downloadPNG, downloadXLSX } from "./chart-download";
import { useChartSettings } from "./use-chart-settings";
import { chartPoint, type ChartPoint } from "./chart-point";
import { p23 } from "../i18n/p23";
import "./charts.css";
register([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  SVGRenderer,
]);
export type { ChartSeries } from "./chart-model";
export type ChartProps = {
  values: (number | null)[];
  label: string;
  type?: "line" | "bar" | "waterfall";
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
  valueLabels?: "all" | "maximum";
  basis?: string;
  reason?: string;
  partial?: boolean;
  ranked?: boolean;
  guidance?: import("./use-chart-guidance").Guidance;
  aggregation?: ChartDataset["aggregation"];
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
function Field({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: readonly { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="chart-field">
      <span>{label}</span>
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((v) => (
          <option key={v.value} value={v.value}>
            {v.label}
          </option>
        ))}
      </select>
    </label>
  );
}
const grains = ["day", "week", "month"] as const;
const options = (values: Record<string, string>) =>
  Object.entries(values).map(([value, label]) => ({ value, label }));
export default function Chart(props: ChartProps) {
  const { label, type = "line", unit = "₽" } = props;
  const chartId = props.id ?? stableChartId(window.location.pathname, label);
  const base = useMemo<ChartDataset>(
    () => ({
      labels: props.labels ?? props.values.map((_, i) => String(i + 1)),
      series: props.series ?? [
        {
          id: "total",
          label,
          values: props.values,
          previousValues: props.previousValues,
        },
      ],
      unit,
      dates: props.dates,
      period: props.period,
      previousPeriod: props.previousPeriod,
      previousLabel: props.comparison === "previous_year" ? t.year : undefined,
      categoryIds: props.categoryIds,
      pointIds: props.pointIds,
      partial: props.partial,
      ranked: props.ranked,
      reason: props.reason,
      aggregation: props.aggregation,
      grain: props.grain,
    }),
    [
      props.labels,
      props.values,
      props.previousValues,
      props.series,
      props.dates,
      props.period,
      props.previousPeriod,
      props.comparison,
      props.categoryIds,
      props.pointIds,
      props.partial,
      props.ranked,
      props.reason,
      props.aggregation,
      props.grain,
      label,
      unit,
    ],
  );
  const initial = useMemo(
    () => ({
      ...defaults,
      view: type,
      grain: props.grain ?? "day",
      ...props.initialSettings,
    }),
    [type, props.grain, props.initialSettings],
  );
  const preferences = useChartSettings(chartId, initial, props.snapshot),
    settings = preferences.settings;
  const { metricOptions, onMetricChange } = props;
  useEffect(() => {
    if (metricOptions?.some((m) => m.id === settings.metric))
      onMetricChange?.(settings.metric);
  }, [settings.metric, metricOptions, onMetricChange]);
  const metric =
    props.metrics?.find((m) => m.id === settings.metric) ?? props.metrics?.[0];
  const breakdownChoices = metric?.breakdowns ?? props.breakdowns;
  const selectedDataset =
    breakdownChoices?.find((b) => b.id === settings.breakdown)?.data ??
    metric?.data ??
    base;
  const dataset = useMemo(
    () => ({
      ...selectedDataset,
      period: props.period ?? selectedDataset.period,
      previousPeriod: props.previousPeriod ?? selectedDataset.previousPeriod,
      previousLabel:
        props.comparison === "previous_year"
          ? t.year
          : selectedDataset.previousLabel,
    }),
    [selectedDataset, props.period, props.previousPeriod, props.comparison],
  );
  const views = availableViews(dataset, type === "waterfall"),
    view = views.includes(settings.view) ? settings.view : views[0];
  const sourceGrain = props.grain ?? datasetGrain(dataset);
  const effective = useMemo(
    () => ({
      ...settings,
      view,
      grain:
        dataset.aggregation === "none"
          ? sourceGrain
          : grains[
              Math.max(
                grains.indexOf(sourceGrain),
                grains.indexOf(settings.grain),
              )
            ],
      mode: type === "waterfall" ? ("absolute" as const) : settings.mode,
      compare:
        type === "waterfall"
          ? ("none" as const)
          : props.comparison
            ? props.comparison === "none"
              ? ("none" as const)
              : ("previous" as const)
            : dataset.series.some((s) => s.previousValues)
              ? settings.compare
              : ("none" as const),
    }),
    [
      settings,
      view,
      type,
      dataset.aggregation,
      dataset.series,
      sourceGrain,
      props.comparison,
    ],
  );
  const data = useMemo(
    () => prepareChart(dataset, effective, type === "waterfall"),
    [dataset, effective, type],
  );
  const context = useContext(Context),
    figure = useRef<HTMLElement>(null),
    plot = useRef<HTMLDivElement>(null),
    instance = useRef<EChartsType | null>(null);
  const onPointClick = useRef(props.onPointClick);
  useEffect(() => {
    onPointClick.current = props.onPointClick;
  }, [props.onPointClick]);
  const activate = (index: number, seriesIndex: number) => {
    const point = chartPoint(data, index, seriesIndex);
    if (point)
      props.onPointClick?.({ ...point, breakdown: effective.breakdown });
  };
  const titleId = useId(),
    descriptionId = useId();
  const [active, setActive] = useState(0),
    [open, setOpen] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const titlePeriod = data.range ?? dataset.period;
  const title = `${metric?.label ?? label} · ${titlePeriod ? `${titlePeriod.map((v) => v.split("-").reverse().join(".")).join(" — ")} · ` : ""}${data.unit}`;
  const basis = props.basis ?? t.defaultBasis,
    empty = !data.series.some((s) => s.values.some((v) => v !== null));
  const selected = Math.min(active, Math.max(0, data.labels.length - 1));
  useEffect(() => {
    if (!plot.current || view === "table" || empty) return;
    const chart = init(plot.current, undefined, { renderer: "svg" });
    instance.current = chart;
    const update = () => {
      chart.setOption(
        chartOptions(
          data,
          effective,
          chart.getWidth(),
          context?.chartPatterns ?? false,
          /₽|руб/.test(data.unit) ? props.guidance : undefined,
        ),
        true,
      );
      chart.getDom().querySelector("svg")?.setAttribute("aria-hidden", "true");
    };
    update();
    chart.on("updateAxisPointer", (raw: unknown) => {
      const event = raw as { axesInfo?: { value: number }[] };
      if (event.axesInfo?.[0]) setActive(Number(event.axesInfo[0].value));
    });
    chart.on("click", (raw: unknown) => {
      const event = raw as {
        componentType?: string;
        seriesIndex?: number;
        dataIndex?: number;
      };
      if (
        event.componentType !== "series" ||
        event.dataIndex === undefined ||
        event.seriesIndex === undefined
      )
        return;
      // The first waterfall series is an invisible positioning helper.
      const index = event.seriesIndex - (view === "waterfall" ? 1 : 0);
      const point = chartPoint(data, event.dataIndex, index);
      if (point)
        onPointClick.current?.({ ...point, breakdown: effective.breakdown });
    });
    const resize = new ResizeObserver(() => {
      chart.resize();
      update();
    });
    resize.observe(plot.current);
    const theme = new MutationObserver(update);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: [
        "data-theme",
        "data-density",
        "data-direction",
        "data-accent",
      ],
    });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
      instance.current = null;
    };
  }, [data, effective, view, empty, context?.chartPatterns, props.guidance]);
  async function action(task: () => void | Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await task();
    } catch {
      setError(t.error);
    } finally {
      setBusy(false);
    }
  }
  const identities = dataset.categoryIds
    ? [...new Set(dataset.categoryIds)].map((id) => ({
        id,
        label: dataset.labels[dataset.categoryIds!.indexOf(id)],
      }))
    : dataset.series;
  function toggle(id: string) {
    preferences.update({
      hidden: settings.hidden.includes(id)
        ? settings.hidden.filter((v) => v !== id)
        : [...settings.hidden, id],
    });
  }
  const readout = data.details
    .map(
      (s) =>
        `${marker(data.categoryIds?.[selected] ?? s.id)} ${s.label}: ${number(s.values[selected])}\u00a0${data.detailUnit}`,
    )
    .join(" · ");
  const shares = useMemo(
    () => chartShares(dataset, effective, type === "waterfall"),
    [dataset, effective, type],
  );
  const legend = (
    <div className="chart-legend" role="group" aria-label={t.summary}>
      {identities.map((s) => {
        return (
          <button
            type="button"
            key={s.id}
            aria-pressed={!settings.hidden.includes(s.id)}
            onClick={() => toggle(s.id)}
          >
            <span aria-hidden="true" className={`mp-marker mp-${s.id}`}>
              {marker(s.id)}
            </span>
            <span>{s.label}</span>
            {shares[s.id] !== undefined && identities.length > 1 && (
              <small>{number(shares[s.id])} %</small>
            )}
          </button>
        );
      })}
      {data.series
        .filter((s) => s.id.endsWith(":previous"))
        .map((s) => (
          <span key={s.id} className="chart-previous-legend">
            <span
              aria-hidden="true"
              className={`mp-marker mp-${s.id.replace(/:previous$/, "")}`}
            >
              ┄
            </span>
            {s.label}
          </span>
        ))}
    </div>
  );
  return (
    <figure
      ref={figure}
      className="chart-figure chart-panel"
      data-chart-id={chartId}
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
    >
      <div className="chart-heading">
        <div>
          <h2 id={titleId}>{title}</h2>
          <p
            id={descriptionId}
            className={data.incomplete ? "small muted" : "sr-only"}
          >
            {data.incomplete
              ? (dataset.reason ?? props.reason ?? t.incomplete)
              : t.helpText}
          </p>
        </div>
        <div className="chart-toolbar">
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
                <Tooltip key={v} text={t.views[v]}>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={t.views[v]}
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
          <Modal.Root open={open} onOpenChange={setOpen}>
            <Modal.Portal
              container={
                document.fullscreenElement === figure.current
                  ? figure.current
                  : undefined
              }
            >
              <Modal.Overlay className="overlay" />
              <Modal.Content className="chart-settings-sheet">
                <div className="row-between">
                  <Modal.Title>{t.settings}</Modal.Title>
                  <Modal.Close asChild>
                    <Button variant="ghost" size="icon" aria-label={t.close}>
                      <X size={16} />
                    </Button>
                  </Modal.Close>
                </div>
                <Modal.Description className="small muted">
                  {t.loadedHint}
                </Modal.Description>
                <div className="stack">
                  {(props.metrics || props.metricOptions) && (
                    <Field
                      label={t.metric}
                      value={
                        metric?.id ??
                        props.metricId ??
                        props.metricOptions![0].id
                      }
                      options={(props.metrics ?? props.metricOptions!).map(
                        (m) => ({
                          value: m.id,
                          label: m.label,
                        }),
                      )}
                      onChange={(metric) => {
                        preferences.update({ metric });
                        props.onMetricChange?.(metric);
                      }}
                    />
                  )}
                  {data.time && (
                    <>
                      <Field
                        label={t.period}
                        value={
                          settings.period === "loaded" ? "loaded" : "custom"
                        }
                        options={[
                          { value: "loaded", label: t.loaded },
                          {
                            value: "custom",
                            label:
                              settings.period === "loaded"
                                ? t.period
                                : periodLabel(settings.period),
                          },
                        ]}
                        onChange={(value) =>
                          preferences.update({
                            period:
                              value === "loaded" ? "loaded" : settings.period,
                          })
                        }
                      />
                      <PeriodPicker
                        portalContainer={
                          document.fullscreenElement === figure.current
                            ? figure.current
                            : undefined
                        }
                        mode="period"
                        label={t.period}
                        value={
                          settings.period === "loaded"
                            ? `${data.bounds![0]}:${data.bounds![1]}`
                            : settings.period
                        }
                        onChange={(period) => preferences.update({ period })}
                        min={data.bounds![0]}
                        max={data.bounds![1]}
                      />
                      <Field
                        label={t.grain}
                        value={effective.grain}
                        options={options(t.grains).filter(
                          (v) =>
                            (dataset.aggregation !== "none" ||
                              v.value === sourceGrain) &&
                            grains.indexOf(v.value as ChartSettings["grain"]) >=
                              grains.indexOf(sourceGrain),
                        )}
                        onChange={(grain) =>
                          preferences.update({
                            grain: grain as ChartSettings["grain"],
                          })
                        }
                      />
                      <Field
                        label={t.compare}
                        value={props.comparison ?? effective.compare}
                        options={
                          props.onComparisonChange
                            ? [
                                { value: "none", label: t.comparisons.none },
                                {
                                  value: "previous_period",
                                  label: t.comparisons.previous,
                                },
                                { value: "previous_year", label: t.year },
                              ]
                            : options(t.comparisons).filter(
                                (v) =>
                                  v.value === "none" ||
                                  dataset.series.some((s) => s.previousValues),
                              )
                        }
                        onChange={(compare) =>
                          props.onComparisonChange
                            ? props.onComparisonChange(
                                compare as
                                  "none" | "previous_period" | "previous_year",
                              )
                            : preferences.update({
                                compare: compare as ChartSettings["compare"],
                              })
                        }
                      />
                      <p className="small muted">{t.previousHint}</p>
                    </>
                  )}
                  {type !== "waterfall" && (
                    <>
                      <Field
                        label={t.breakdown}
                        value={settings.breakdown}
                        options={[
                          {
                            value: "original",
                            label: dataset.series.some((s) =>
                              ["wb", "ozon", "ym"].includes(s.id),
                            )
                              ? t.platforms
                              : t.original,
                          },
                          ...(!data.time && !props.categoryIds
                            ? [{ value: "top", label: t.top }]
                            : []),
                          ...(breakdownChoices?.map((b) => ({
                            value: b.id,
                            label: b.label,
                          })) ?? []),
                        ]}
                        onChange={(breakdown) =>
                          preferences.update({ breakdown })
                        }
                      />
                      {(settings.breakdown === "top" ||
                        settings.breakdown === "products" ||
                        dataset.ranked) && (
                        <Field
                          label={t.topCount}
                          value={String(settings.top)}
                          options={[3, 5, 7].map((value) => ({
                            value: String(value),
                            label: String(value),
                          }))}
                          onChange={(top) =>
                            preferences.update({ top: Number(top) })
                          }
                        />
                      )}
                      <Field
                        label={t.mode}
                        value={settings.mode}
                        options={options(t.modes).filter(
                          (v) =>
                            (v.value !== "share" ||
                              dataset.aggregation !== "none") &&
                            (v.value !== "change" ||
                              dataset.series.some((s) => s.previousValues)),
                        )}
                        onChange={(mode) =>
                          preferences.update({
                            mode: mode as ChartSettings["mode"],
                          })
                        }
                      />
                    </>
                  )}
                  <label className="chart-checkbox">
                    <input
                      type="checkbox"
                      checked={settings.zero}
                      onChange={(e) =>
                        preferences.update({ zero: e.target.checked })
                      }
                    />
<<<<<<< HEAD
                  </>
                )}
                <label className="chart-checkbox">
                  <input
                    type="checkbox"
                    checked={settings.zero}
                    onChange={(e) =>
                      preferences.update({ zero: e.target.checked })
                    }
                  />
                  {t.zero}
                </label>
                <fieldset className="chart-series">
                  <legend>{t.platforms}</legend>
                  {identities.map((s) => (
                    <label className="chart-checkbox" key={s.id}>
                      <input
                        type="checkbox"
                        checked={!settings.hidden.includes(s.id)}
                        onChange={() => toggle(s.id)}
                      />
                      <span
                        className={`mp-marker mp-${s.id}`}
                        aria-hidden="true"
                      >
                        {marker(s.id)}
                      </span>
                      {s.label}
                    </label>
                  ))}
                </fieldset>
                <Button onClick={preferences.reset}>{t.reset}</Button>
              </div>
            </Modal.Content>
          </Modal.Portal>
        </Modal.Root>
        <Button
          variant="ghost"
          size="icon"
          aria-label={t.fullscreen}
          onClick={() =>
            void action(async () => {
              if (document.fullscreenElement) await document.exitFullscreen();
              else await figure.current?.requestFullscreen();
            })
          }
        >
          <Maximize2 size={16} />
        </Button>
        <details className="chart-export">
          <summary>{t.export}</summary>
          <div>
            <Button
              variant="ghost"
              disabled={busy || view === "table" || empty}
              onClick={() =>
                void action(() => downloadPNG(figure.current!, title, data))
              }
            >
              {t.png}
            </Button>
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => downloadCSV(data, title)}
            >
              {t.csv}
            </Button>
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() =>
                void action(() =>
                  downloadXLSX(data, effective, title, basis, {
                    breakdown: breakdownChoices?.find(
                      (b) => b.id === effective.breakdown,
                    )?.label,
                    series: Object.fromEntries(
                      dataset.series.map((s) => [s.id, s.label]),
                    ),
                  }),
                )
              }
            >
              {t.xlsx}
            </Button>
          </div>
        </details>
        {!props.snapshot && preferences.canReport && (
          <Button
            variant="ghost"
            onClick={() => {
              const token = crypto.randomUUID();
              sessionStorage.setItem(
                "slimteam.chart-transfer." + token,
                JSON.stringify({
                  label,
                  data: dataset,
                  settings: effective,
                  basis,
                  source: props.reportSource,
                  owner: preferences.owner,
                  query: props.reportQuery
                    ? {
                        ...props.reportQuery,
                        metrics: effective.metric
                          ? [effective.metric]
                          : props.reportQuery.metrics,
                        period: data.range
                          ? { since: data.range[0], until: data.range[1] }
                          : props.reportQuery.period,
                        dimensions:
                          effective.breakdown === "categories"
                            ? ["category", "provider"]
                            : effective.breakdown === "products"
                              ? ["sku"]
                              : props.reportQuery.dimensions?.map((d) =>
                                  ["day", "week", "month"].includes(d)
                                    ? effective.grain
                                    : d,
                                ),
                        compare:
                          effective.compare === "previous" ||
                          effective.mode === "change"
                            ? "previous_period"
                            : null,
                        filters: {
                          ...props.reportQuery.filters,
                          ...(dataset.series.some((s) =>
                            ["wb", "ozon", "ym"].includes(s.id),
                          )
||||||| d70083f
                  </>
                )}
                <label className="chart-checkbox">
                  <input
                    type="checkbox"
                    checked={settings.zero}
                    onChange={(e) =>
                      preferences.update({ zero: e.target.checked })
                    }
                  />
                  {t.zero}
                </label>
                <fieldset className="chart-series">
                  <legend>{t.platforms}</legend>
                  {identities.map((s) => (
                    <label className="chart-checkbox" key={s.id}>
                      <input
                        type="checkbox"
                        checked={!settings.hidden.includes(s.id)}
                        onChange={() => toggle(s.id)}
                      />
                      <span
                        className={`mp-marker mp-${s.id}`}
                        aria-hidden="true"
                      >
                        {marker(s.id)}
                      </span>
                      {s.label}
                    </label>
                  ))}
                </fieldset>
                <Button onClick={preferences.reset}>{t.reset}</Button>
              </div>
            </Modal.Content>
          </Modal.Portal>
        </Modal.Root>
        <Button
          variant="ghost"
          size="icon"
          aria-label={t.fullscreen}
          onClick={() =>
            void action(async () => {
              if (document.fullscreenElement) await document.exitFullscreen();
              else await figure.current?.requestFullscreen();
            })
          }
        >
          <Maximize2 size={16} />
        </Button>
        <details className="chart-export">
          <summary>{t.export}</summary>
          <div>
            <Button
              variant="ghost"
              disabled={busy || view === "table" || empty}
              onClick={() =>
                void action(() => downloadPNG(figure.current!, title, data))
              }
            >
              {t.png}
            </Button>
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => downloadCSV(data)}
            >
              {t.csv}
            </Button>
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() =>
                void action(() => downloadXLSX(data, effective, title, basis))
              }
            >
              {t.xlsx}
            </Button>
          </div>
        </details>
        {!props.snapshot && preferences.canReport && (
          <Button
            variant="ghost"
            onClick={() => {
              const token = crypto.randomUUID();
              sessionStorage.setItem(
                "slimteam.chart-transfer." + token,
                JSON.stringify({
                  label,
                  data: dataset,
                  settings: effective,
                  basis,
                  source: props.reportSource,
                  owner: preferences.owner,
                  query: props.reportQuery
                    ? {
                        ...props.reportQuery,
                        metrics: effective.metric
                          ? [effective.metric]
                          : props.reportQuery.metrics,
                        period: data.range
                          ? { since: data.range[0], until: data.range[1] }
                          : props.reportQuery.period,
                        dimensions:
                          effective.breakdown === "categories"
                            ? ["category", "provider"]
                            : effective.breakdown === "products"
                              ? ["sku"]
                              : props.reportQuery.dimensions?.map((d) =>
                                  ["day", "week", "month"].includes(d)
                                    ? effective.grain
                                    : d,
                                ),
                        compare:
                          effective.compare === "previous" ||
                          effective.mode === "change"
                            ? "previous_period"
                            : null,
                        filters: {
                          ...props.reportQuery.filters,
                          ...(dataset.series.some((s) =>
                            ["wb", "ozon", "ym"].includes(s.id),
                          )
=======
                    {t.zero}
                  </label>
                  <fieldset className="chart-series">
                    <legend>{t.platforms}</legend>
                    {identities.map((s) => (
                      <label className="chart-checkbox" key={s.id}>
                        <input
                          type="checkbox"
                          checked={!settings.hidden.includes(s.id)}
                          onChange={() => toggle(s.id)}
                        />
                        <span
                          className={`mp-marker mp-${s.id}`}
                          aria-hidden="true"
                        >
                          {marker(s.id)}
                        </span>
                        {s.label}
                      </label>
                    ))}
                  </fieldset>
                  <Button onClick={preferences.reset}>{t.reset}</Button>
                </div>
              </Modal.Content>
            </Modal.Portal>
          </Modal.Root>
          <details className="chart-export chart-menu">
            <summary aria-label={t.actions}>
              <MoreHorizontal size={18} />
            </summary>
            <div>
              <Button
                variant="ghost"
                onClick={() => setOpen(true)}
                icon={<Settings2 size={16} />}
              >
                {t.settings}
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t.fullscreen}
                onClick={() =>
                  void action(async () => {
                    if (document.fullscreenElement)
                      await document.exitFullscreen();
                    else await figure.current?.requestFullscreen();
                  })
                }
              >
                <Maximize2 size={16} /> {t.fullscreen}
              </Button>
              <Button
                variant="ghost"
                disabled={busy || view === "table" || empty}
                onClick={() =>
                  void action(() => downloadPNG(figure.current!, title, data))
                }
              >
                {t.png}
              </Button>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => downloadCSV(data, title)}
              >
                {t.csv}
              </Button>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() =>
                  void action(() => downloadXLSX(data, effective, title, basis))
                }
              >
                {t.xlsx}
              </Button>
              {!props.snapshot &&
                !props.reportContext &&
                !/^\/reports(?:\/|$)/.test(window.location.pathname) &&
                preferences.canReport && (
                  <Button
                    variant="ghost"
                    onClick={() => {
                      const token = crypto.randomUUID();
                      sessionStorage.setItem(
                        "slimteam.chart-transfer." + token,
                        JSON.stringify({
                          label,
                          data: dataset,
                          settings: effective,
                          basis,
                          source: props.reportSource,
                          owner: preferences.owner,
                          query: props.reportQuery
>>>>>>> platform/F6b
                            ? {
                                ...props.reportQuery,
                                metrics: effective.metric
                                  ? [effective.metric]
                                  : props.reportQuery.metrics,
                                period: data.range
                                  ? {
                                      since: data.range[0],
                                      until: data.range[1],
                                    }
                                  : props.reportQuery.period,
                                dimensions:
                                  effective.breakdown === "categories"
                                    ? ["category", "provider"]
                                    : effective.breakdown === "products"
                                      ? ["sku"]
                                      : props.reportQuery.dimensions?.map(
                                          (d) =>
                                            ["day", "week", "month"].includes(d)
                                              ? effective.grain
                                              : d,
                                        ),
                                compare:
                                  props.comparison &&
                                  props.comparison !== "none"
                                    ? props.comparison
                                    : effective.compare === "previous" ||
                                        effective.mode === "change"
                                      ? "previous_period"
                                      : null,
                                filters: {
                                  ...props.reportQuery.filters,
                                  ...(dataset.series.some((s) =>
                                    ["wb", "ozon", "ym"].includes(s.id),
                                  )
                                    ? {
                                        provider: dataset.series
                                          .filter(
                                            (s) =>
                                              !effective.hidden.includes(s.id),
                                          )
                                          .map((s) => s.id),
                                      }
                                    : {}),
                                },
                              }
                            : undefined,
                          at: Date.now(),
                        }),
                      );
                      window.location.assign("/reports?chart=" + token);
                    }}
                  >
                    {t.report}
                  </Button>
                )}
            </div>
          </details>
        </div>
      </div>
      <div className="chart-total">
        <span>
          {data.total === null && data.knownTotal !== null
            ? t.known
            : data.method === "last"
              ? t.last
              : data.method === "average"
                ? t.average
                : t.total}
        </span>
        <strong>
          {number(data.knownTotal)}
          {data.knownTotal !== null ? `\u00a0${data.detailUnit}` : ""}
        </strong>
        {data.total === null && data.knownTotal === null && (
          <span className="small muted">
            {data.incomplete ? t.incomplete : t.noTotal}
          </span>
        )}
      </div>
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
      {legend}
      {props.guidance && /₽|руб/.test(data.unit) && (
        <div className="chart-guidance small muted">
          {props.guidance.plans.some((p) => p.plan !== null) && (
            <span>
              {t.plan}:{" "}
              {props.guidance.plans
                .filter((p) => p.plan !== null)
                .map((p) => `${p.month} · ${number(Number(p.plan))} ₽`)
                .join("; ")}
            </span>
          )}
          {props.guidance.plans
            .filter((p) => p.forecast !== null)
            .map((p) => (
              <span key={p.month} title={p.reason ?? undefined}>
                {t.forecast}: {number(Number(p.forecast))} ₽
              </span>
            ))}
          {props.guidance.annotations.length > 0 && (
            <details>
              <summary>
                {t.annotations} · {props.guidance.annotations.length}
              </summary>
              <ul>
                {props.guidance.annotations.map((a, i) => (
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
        <output className="chart-readout" aria-live="polite">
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
    </figure>
  );
}
