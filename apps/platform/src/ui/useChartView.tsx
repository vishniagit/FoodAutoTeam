import { useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { useScreenActive } from "../experience/address";
import { init, type EChartsType } from "echarts/core";
import { charts as t } from "../i18n/charts";
import { Context } from "../lab/context";
import { CardTitleScope } from "./primitives";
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
import { chartColorToken, chartOptions } from "./chart-options";
import { echartsColors } from "./echarts-colors";
import {
  defaultChartGrain,
  legendMode,
  recommendedChartView,
} from "./chart-layout";
import { useChartSettings } from "./use-chart-settings";
import { chartPoint } from "./chart-point";
import { explainCopy } from "../explain/copy";
import { type ChartProps } from "./Chart";
import { grains } from "./ChartSettingsSheet";

export function useChartView(props: ChartProps) {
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
      waterfallUnit: props.waterfallUnit,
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
      props.waterfallUnit,
      props.grain,
      label,
      unit,
    ],
  );
  const initial = useMemo(
    () => ({
      ...defaults,
      view:
        type === "auto"
          ? recommendedChartView(props.metrics?.[0]?.data ?? base)
          : type,
      grain: defaultChartGrain(props.metrics?.[0]?.data ?? base),
      ...props.initialSettings,
    }),
    [type, props.metrics, base, props.initialSettings],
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
            ? props.comparison === "none" || settings.compare === "off"
              ? ("none" as const)
              : ("previous" as const)
            : dataset.series.some((s) => s.previousValues) &&
                settings.compare === "previous"
              ? ("previous" as const)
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
  // Comparison on/off: a section-driven comparison is switched off with
  // "off"; a chart's own comparison with "previous" / "none".
  const comparable =
    type !== "waterfall" &&
    (props.comparison
      ? props.comparison !== "none"
      : dataset.series.some((s) => s.previousValues));
  const previousName =
    props.comparison === "previous_year" ? t.year : t.comparisons.previous;
  const setCompare = (on: boolean) =>
    preferences.update({
      compare: on ? "previous" : props.comparison ? "off" : "none",
    });
  const data = useMemo(
    () => prepareChart(dataset, effective, type === "waterfall"),
    [dataset, effective, type],
  );
  const context = useContext(Context),
    figure = useRef<HTMLElement>(null),
    plot = useRef<HTMLDivElement>(null),
    menu = useRef<HTMLButtonElement>(null),
    instance = useRef<EChartsType | null>(null);
  const onPointClick = useRef(props.onPointClick);
  useEffect(() => {
    onPointClick.current = props.onPointClick;
  }, [props.onPointClick]);
  const activate = (index: number, seriesIndex: number) => {
    const point = chartPoint(data, index, seriesIndex);
    if (point)
      props.onPointClick?.({ ...point, breakdown: effective.breakdown, metric: effective.metric ?? props.metricId });
  };
  const titleId = useId(),
    descriptionId = useId();
  const menuDismissedByScroll = useRef(false);
  const [active, setActive] = useState(0),
    [width, setWidth] = useState(0),
    [open, setOpen] = useState(false),
    [menuOpen, setMenuOpen] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const screenActive = useScreenActive();
  useEffect(() => {
    const anchor = menu.current;
    if (!menuOpen || !anchor || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) {
        menuDismissedByScroll.current = true;
        setMenuOpen(false);
      }
    });
    observer.observe(anchor);
    return () => observer.disconnect();
  }, [menuOpen]);
  const titlePeriod = data.range ?? dataset.period;
  // H17 §1: inside a card with the same title the chart does not repeat it;
  // only the period and unit stay visible as a caption.
  const cardTitle = useContext(CardTitleScope);
  const compact = !!cardTitle && cardTitle === (metric?.label ?? label);
  const title = props.heading ?? `${metric?.label ?? label}${titlePeriod ? ` · ${titlePeriod.map((v) => v.split("-").reverse().join(".")).join(" — ")}` : ""}${data.unit ? ` · ${data.unit}` : ""}`;
  const basis = props.basis ?? t.defaultBasis,
    empty = !data.series.some((s) => s.values.some((v) => v !== null));
  const selected = Math.min(active, Math.max(0, data.labels.length - 1));
  const guidance = useMemo(() => {
    const financial = /₽|руб/.test(data.unit) ? props.guidance : undefined;
    if (!props.annotations?.length) return financial;
    return {
      metric: financial?.metric ?? "",
      plans: financial?.plans ?? [],
      annotations: [...(financial?.annotations ?? []), ...props.annotations],
    };
  }, [data.unit, props.annotations, props.guidance]);
  useEffect(() => {
    if (!plot.current || view === "table" || empty) return;
    const chart = init(plot.current, undefined, { renderer: "svg" });
    instance.current = chart;
    const update = () => {
      chart.setOption(
        echartsColors(
          chartOptions(
            data,
            effective,
            chart.getWidth(),
            context?.chartPatterns ?? false,
            guidance,
            {
              endLabels: props.endLabels,
              hideCompactValueLabels: props.hideCompactValueLabels,
              pointAttention: props.pointAttention,
              metric: props.metricId,
              containsPlotPoint: (point) => chart.containPixel({ gridIndex: 0 }, point),
            },
          ),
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
        seriesId?: string;
        dataIndex?: number;
      };
      if (
        !["series", "markPoint"].includes(event.componentType ?? "") ||
        event.dataIndex === undefined ||
        event.seriesIndex === undefined
      )
        return;
      // The first waterfall series is an invisible positioning helper.
      // Dashed partial-bucket overlays ("<id>:partial") map back to their series.
      const own = event.seriesId?.replace(/:partial$/, "");
      const found = own ? data.series.findIndex((s) => s.id === own) : -1;
      const index =
        found >= 0 ? found : event.seriesIndex - (view === "waterfall" ? 1 : 0);
      const point = chartPoint(
        data,
        event.componentType === "markPoint"
          ? (data.series[index]?.values.reduce<number>(
              (last, value, at) => (value === null ? last : at),
              -1,
            ) ?? -1)
          : event.dataIndex,
        index,
      );
      if (point)
        onPointClick.current?.({ ...point, breakdown: effective.breakdown, metric: effective.metric ?? props.metricId });
    });
    const resize = new ResizeObserver(() => {
      setWidth(chart.getDom().clientWidth);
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
  }, [data, effective, view, empty, context?.chartPatterns, guidance, props.endLabels, props.hideCompactValueLabels, props.metricId, props.pointAttention]);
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
  const identities: Pick<ChartSeries, "id" | "label" | "color">[] = dataset.categoryIds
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
    .map((s) => {
      const point = props.pointAttention && !s.id.endsWith(":previous") &&
        chartPoint(data, selected, data.series.findIndex((series) => series.id === s.id));
      const signal = point && props.pointAttention?.({
        ...point, breakdown: effective.breakdown, metric: effective.metric ?? props.metricId, grain: effective.grain,
      });
      return `${marker(data.categoryIds?.[selected] ?? s.id)} ${s.label}: ${number(s.values[selected])}\u00a0${data.detailUnit}${
        signal ? ` · ${explainCopy[signal.level]}. ${signal.text}` : ""
      }`;
    })
    .join(" · ");
  const shares = useMemo(
    () => chartShares(dataset, effective, type === "waterfall"),
    [dataset, effective, type],
  );
  const legendDisplay = legendMode(dataset.series.length, type === "waterfall");
  const viewName = (value: ChartSettings["view"]) =>
    value === "percent" && !data.time && dataset.series.length === 1
      ? t.donut
      : t.views[value];
  const legend =
    legendDisplay === "inline" ? (
      <div className="chart-legend" role="group" aria-label={t.summary}>
        {identities.map((s) => {
          return (
            <button
              type="button"
              key={s.id}
              aria-pressed={!settings.hidden.includes(s.id)}
              onClick={() => toggle(s.id)}
            >
              <span aria-hidden="true" className={`mp-marker mp-${s.id}`}
                style={{ color: s.color ?? `var(${chartColorToken(s.id)})` }}>
                {marker(s.id)}
              </span>
              <span>{s.label}</span>
              {shares[s.id] !== undefined && identities.length > 1 && (
                <small>{number(shares[s.id])} %</small>
              )}
            </button>
          );
        })}
        {/* H18: one «previous period» key for all dashed lines; its colour only when there is one. */}
        {data.series
          .filter((s) => s.id.endsWith(":previous"))
          .slice(0, 1)
          .map((s) => (
            <span key={s.id} className="chart-previous-legend">
              <span
                aria-hidden="true"
                className={`mp-marker mp-${
                  data.series.filter((x) => x.id.endsWith(":previous"))
                    .length > 1
                    ? "previous"
                    : s.id.replace(/:previous$/, "")
                }`}
              >
                ┄
              </span>
              {t.previous}
            </span>
          ))}
      </div>
    ) : null;
  const total =
    data.method === "none" ||
    effective.mode !== "absolute" ||
    view === "percent" ? null : (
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
          <span className="muted">
            {data.incomplete ? t.incomplete : t.noTotal}
          </span>
        )}
      </div>
    );
  return {
    props,
    label,
    type,
    chartId,
    preferences,
    settings,
    metric,
    breakdownChoices,
    dataset,
    views,
    view,
    sourceGrain,
    effective,
    comparable,
    previousName,
    setCompare,
    data,
    figure,
    plot,
    menu,
    instance,
    activate,
    titleId,
    descriptionId,
    menuDismissedByScroll,
    setActive,
    width,
    open,
    setOpen,
    menuOpen,
    setMenuOpen,
    error,
    busy,
    screenActive,
    compact,
    title,
    basis,
    empty,
    selected,
    guidance,
    action,
    identities,
    toggle,
    readout,
    legendDisplay,
    viewName,
    legend,
    total,
  };
}
