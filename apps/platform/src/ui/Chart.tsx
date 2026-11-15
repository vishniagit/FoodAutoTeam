import { useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import * as Modal from "@radix-ui/react-dialog";
import { init, use as register, type EChartsType } from "echarts/core";
import { LineChart, BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { Info, Maximize2, Settings2, X } from "lucide-react";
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
  type ChartView,
} from "./chart-model";
import { chartOptions } from "./chart-options";
import { downloadCSV, downloadPNG, downloadXLSX } from "./chart-download";
import { useChartSettings } from "./use-chart-settings";
import { chartPoint, type ChartPoint } from "./chart-point";
import { p23 } from "../i18n/p23";
import "./charts.css";
register([LineChart, BarChart, GridComponent, TooltipComponent, SVGRenderer]);
export type { ChartSeries } from "./chart-model";
export type ChartProps = {
  values: (number | null)[];
  label: string;
  type?: "line" | "bar" | "waterfall";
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
      categoryIds: props.categoryIds,
      pointIds: props.pointIds,
      partial: props.partial,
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
      props.categoryIds,
      props.pointIds,
      props.partial,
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
  const dataset =
    breakdownChoices?.find((b) => b.id === settings.breakdown)?.data ??
    metric?.data ??
    base;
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
      compare: type === "waterfall" ? ("none" as const) : settings.compare,
    }),
    [settings, view, type, dataset.aggregation, sourceGrain],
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
  const title = `${metric?.label ?? label} · ${data.time && data.range ? `${data.range.map((v) => v.split("-").reverse().join(".")).join(" — ")} · ` : ""}${data.unit}`;
  const basis = props.basis ?? t.defaultBasis,
    empty = !data.series.some((s) => s.values.some((v) => v !== null));
  const selected = Math.min(active, Math.max(0, data.labels.length - 1));
  useEffect(() => {
    if (!plot.current || view === "table" || empty) return;
    const chart = init(plot.current, undefined, { renderer: "svg" });
    instance.current = chart;
    const update = () =>
      chart.setOption(
        chartOptions(
          data,
          effective,
          chart.getWidth(),
          context?.chartPatterns ?? false,
        ),
        true,
      );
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
  }, [data, effective, view, empty, context?.chartPatterns]);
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
          <p id={descriptionId} className="small muted">
            {basis}
          </p>
        </div>
        <Tooltip text={t.helpText}>
          <Button variant="ghost" size="icon" aria-label={t.help}>
            <Info size={16} />
          </Button>
        </Tooltip>
      </div>
      <div className="chart-toolbar">
        <Field
          label={t.view}
          value={view}
          options={views.map((v) => ({ value: v, label: t.views[v] }))}
          onChange={(v) =>
            preferences.update({
              view: v as ChartView,
              ...(v === "percent" ? { mode: "share" as const } : {}),
            })
          }
        />
        <Modal.Root open={open} onOpenChange={setOpen}>
          <Modal.Trigger asChild>
            <Button variant="ghost" icon={<Settings2 size={16} />}>
              {t.settings}
            </Button>
          </Modal.Trigger>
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
                      metric?.id ?? props.metricId ?? props.metricOptions![0].id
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
                      value={settings.period === "loaded" ? "loaded" : "custom"}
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
                      value={settings.compare}
                      options={options(t.comparisons)}
                      onChange={(compare) =>
                        preferences.update({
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
                            data.time ||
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
                            ? {
                                provider: dataset.series
                                  .filter(
                                    (s) => !effective.hidden.includes(s.id),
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
      <div className="chart-total">
        <span>
          {data.method === "last"
            ? t.last
            : data.method === "average"
              ? t.average
              : t.total}
        </span>
        <strong>
          {number(data.total)}
          {data.total !== null ? `\u00a0${data.detailUnit}` : ""}
        </strong>
        {data.total === null && (
          <span className="small muted">
            {data.incomplete ? t.incomplete : t.noTotal}
          </span>
        )}
      </div>
      {data.outside && <p className="chart-notice">{t.outOfRange}</p>}
      {data.incomplete && (
        <p className="chart-notice">
          {dataset.reason ?? props.reason ?? t.incomplete}
        </p>
      )}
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
