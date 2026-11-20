import type { EChartsCoreOption } from "echarts/core";
import { chartPoint, type ChartPoint } from "./chart-point";
import {
  marker,
  marketplace,
  number,
  symbol,
  type PreparedChart,
  type ChartSettings,
} from "./chart-model";
import palette from "./palette.tokens.json" with { type: "json" };
import { charts as t } from "../i18n/charts";
import { responsiveChartHeight, waterfallLayout } from "./chart-layout";

export function chartColor(id: string, css: CSSStyleDeclaration) {
  const base = marketplace(id);
  if (["wb", "ozon", "ym"].includes(base))
    return css.getPropertyValue(`--mp-${base}`).trim();
  if (base === "total") return css.getPropertyValue("--accent").trim();
  const slot = palette.order.indexOf(base);
  const hash = [...base].reduce(
    (n, ch) => (n * 31 + ch.charCodeAt(0)) >>> 0,
    0,
  );
  return css
    .getPropertyValue(
      `--series-${slot >= 0 ? slot + 1 : (hash % palette.order.length) + 1}`,
    )
    .trim();
}
export function tooltipRows(data: PreparedChart, index: number) {
  const root = document.createElement("div");
  root.className = "chart-tooltip";
  const heading = document.createElement("strong");
  heading.textContent = data.labels[index] ?? "";
  root.append(heading);
  const coverage = data.coverage[index];
  if (coverage) {
    const note = document.createElement("div");
    note.textContent = `${coverage.days} из ${coverage.expected} ${t.partialDays}`;
    root.append(note);
  }
  for (const s of data.details) {
    const row = document.createElement("div"),
      amount = document.createElement("strong"),
      name = document.createElement("span");
    amount.textContent = `${number(s.values[index])}\u00a0${data.detailUnit}`;
    name.textContent = `${marker(data.categoryIds?.[index] ?? s.id)} ${s.label}`;
    row.className = "chart-tooltip-row";
    row.append(name, amount);
    root.append(row);
  }
  return root;
}
const horizontalChart = (
  data: PreparedChart,
  view: ChartSettings["view"],
  width = 1000,
) =>
  !data.time &&
  (view === "waterfall"
    ? width < 600
    : data.labels.length > 5 || data.labels.some((label) => label.length > 14));

export function chartMinHeight(
  data: PreparedChart,
  view: ChartSettings["view"],
  width = 1000,
) {
  const rowHeight =
    view === "waterfall"
      ? 36
      : view === "bar"
        ? Math.max(28, data.series.length * 16)
        : 28;
  return Math.max(
    responsiveChartHeight(width),
    horizontalChart(data, view, width)
      ? data.labels.length * rowHeight + 64
      : 0,
  );
}
export function chartOptions(
  data: PreparedChart,
  settings: ChartSettings,
  width: number,
  texture: boolean,
  guidance?: import("./use-chart-guidance").Guidance,
  /** H18: name each line at its last point (≤ 4 series, legend stays). */
  options: {
    endLabels?: boolean;
    metric?: string;
    pointAttention?: (point: ChartPoint) => import("../explain/model").Attention | null | undefined;
  } = {},
): EChartsCoreOption {
  const css = getComputedStyle(document.documentElement),
    color = (name: string) => css.getPropertyValue(name).trim();
  const line = ["line", "area"].includes(settings.view),
    stacked = ["stacked", "percent"].includes(settings.view),
    waterfall = settings.view === "waterfall";
  const horizontal = horizontalChart(data, settings.view, width);
  const compact = width < 480,
    fontSize = parseFloat(color("--density-caption")) || 12;
  const { offsets, levels } = waterfallLayout(data.series[0]?.values ?? []);
  const series = data.series.map((s, i) => {
    const previous = s.id.endsWith(":previous");
    const seriesColor = s.color ? color(s.color) : chartColor(s.id, css);
    const opacity = previous ? 0.4 : 1;
    const maximum = s.values.reduce<number>(
      (max, value) => Math.max(max, Math.abs(value ?? 0)),
      0,
    );
    const maximumIndex = s.values.findIndex(
      (value) => value !== null && Math.abs(value) === maximum,
    );
    const lastIndex = s.values.reduce<number>(
      (last, value, index) => (value === null ? last : index),
      -1,
    );
    const signals = !previous && options.pointAttention ? s.values.map((_, index) => {
      const point = chartPoint(data, index, i);
      return point && options.pointAttention?.({ ...point, metric: settings.metric ?? options.metric,
        breakdown: settings.breakdown, grain: settings.grain });
    }) : [];
    const marked = signals.some(Boolean);
    return {
      id: s.id,
      name: s.label,
      type: line ? "line" : "bar",
      // The previous period is a reference line, never part of the stack.
      stack: waterfall ? "flow" : stacked && !previous ? "stack" : undefined,
      data: s.values.map((v, index) => {
        const signal = signals[index];
        const style = waterfall
          ? {
              color: color(
                index === 0 || index === s.values.length - 1
                  ? "--accent"
                  : v !== null && v < 0
                    ? "--danger"
                    : "--success",
              ),
            }
          : data.categoryIds
            ? { color: chartColor(data.categoryIds[index], css) }
            : undefined;
        return {
          value: waterfall ? (v === null ? null : Math.abs(v)) : v,
          itemStyle: signal ? { ...style, borderWidth: 3,
            borderColor: color(signal.level === "critical" ? "--danger" : "--serious") } : style,
          symbol: marked && line && !signal ? "none" : data.coverage[index]
            ? "emptyCircle"
            : data.categoryIds
              ? symbol(data.categoryIds[index])
              : undefined,
        };
      }),
      barMaxWidth: waterfall ? 72 : 36,
      barCategoryGap: waterfall ? "35%" : "30%",
      barGap: "8%",
      smooth: false,
      connectNulls: false,
      symbol: symbol(s.id),
      symbolSize: 8,
      showSymbol: line && marked,
      showAllSymbol: line && marked,
      lineStyle: {
        width: 2,
        cap: "round",
        join: "round",
        color: seriesColor,
        type: previous ? "dashed" : "solid",
        opacity,
      },
      itemStyle: {
        color: seriesColor,
        opacity,
        ...(previous
          ? {
              decal: {
                symbol: "rect",
                dashArrayX: [1, 0],
                dashArrayY: [2, 5],
                rotation: -Math.PI / 4,
              },
            }
          : {}),
        borderRadius: line ? 0 : [4, 4, 0, 0],
        borderColor: color("--surface"),
        borderWidth: 2,
        ...(!previous &&
        (texture || matchMedia("(forced-colors: active)").matches)
          ? {
              decal: {
                symbol: symbol(s.id),
                dashArrayX: [1, 0],
                dashArrayY: [2, 6],
                rotation: i % 2 ? Math.PI * 0.75 : Math.PI * 0.25,
              },
            }
          : {}),
      },
      areaStyle:
        settings.view === "area"
          ? { color: seriesColor, opacity: 0.1 }
          : undefined,
      endLabel:
        options.endLabels && !compact && line && !previous && data.series.length <= 8
          ? {
              show: true,
              formatter: s.label,
              color: color("--text"),
              fontSize,
              distance: 6,
            }
          : undefined,
      markPoint:
        line && !previous && lastIndex >= 0
          ? {
              silent: true,
              symbol: symbol(s.id),
              symbolSize: 7,
              label: { show: false },
              data: s.values.length
                ? [{ coord: [data.labels[lastIndex], s.values[lastIndex]] }]
                : [],
            }
          : undefined,
      labelLayout: { hideOverlap: true, moveOverlap: "shiftY" },
      // Numbers are deliberately selective; every point remains in the table.
      label:
        !line && !stacked
          ? {
              show: true,
              position: horizontal ? "right" : "top",
              color: color("--text"),
              fontSize,
              lineHeight: fontSize + 4,
              minMargin: 8,
              formatter: ({ dataIndex }: { dataIndex: number }) => {
                const value = s.values[dataIndex];
                if (
                  value === null ||
                  (!waterfall &&
                    data.labels.length > 12 &&
                    dataIndex !== maximumIndex)
                )
                  return "";
                if (waterfall) {
                  const millions = /₽|руб/.test(data.unit)
                    ? value *
                      (/млн/.test(data.unit)
                        ? 1
                        : /тыс/.test(data.unit)
                          ? 0.001
                          : 0.000001)
                    : value;
                  return new Intl.NumberFormat("ru-RU", {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  }).format(millions);
                }
                return new Intl.NumberFormat("ru-RU", {
                  notation: Math.abs(value) >= 10000 ? "compact" : "standard",
                  maximumFractionDigits: 2,
                }).format(value);
              },
            }
          : undefined,
      emphasis: { focus: "series" },
      ...(waterfall
        ? {
            markLine: {
              silent: true,
              symbol: "none",
              label: { show: false },
              lineStyle: { color: color("--muted"), width: 1, type: "dashed" },
              data: levels
                .slice(0, -1)
                .flatMap((level, index) =>
                  level === null || offsets[index + 1] === null
                    ? []
                    : [
                        [
                          horizontal
                            ? { xAxis: level, yAxis: index }
                            : { xAxis: index, yAxis: level },
                          horizontal
                            ? { xAxis: level, yAxis: index + 1 }
                            : { xAxis: index + 1, yAxis: level },
                        ],
                      ],
                ),
            },
          }
        : {}),
    };
  });
  const referenceSeries =
    data.time && guidance
      ? (["plan", "forecast"] as const).flatMap((kind) => {
          const values = data.periods.map((period) => {
            if (!period) return null;
            let sum = 0,
              covered = 0;
            for (
              let at = Date.parse(period[0]);
              at <= Date.parse(period[1]);
              at += 86400000
            ) {
              const day = new Date(at).toISOString().slice(0, 10);
              const plan = guidance.plans.find(
                (p) => p.month === day.slice(0, 7),
              );
              if (plan?.[kind] == null) return null;
              sum +=
                Number(plan[kind]) /
                new Date(
                  Date.UTC(Number(day.slice(0, 4)), Number(day.slice(5, 7)), 0),
                ).getUTCDate();
              covered++;
            }
            return covered
              ? sum /
                  (data.unit.includes("млн")
                    ? 1e6
                    : data.unit.includes("тыс")
                      ? 1000
                      : 1)
              : null;
          });
          return values.some((v) => v !== null)
            ? [
                {
                  id: "reference:" + kind,
                  name: kind === "plan" ? t.plan : t.forecast,
                  type: "line",
                  data: values,
                  showSymbol: false,
                  lineStyle: {
                    color: color(kind === "plan" ? "--muted" : "--accent"),
                    type: kind === "plan" ? "dotted" : "dashed",
                    width: 2,
                  },
                  silent: true,
                  tooltip: { show: false },
                },
              ]
            : [];
        })
      : [];
  // An incomplete first or last bucket (e.g. 5 of 7 days) is drawn as a dashed
  // segment, so a partial sum does not read as a real rise or fall.
  if (line && !stacked && !waterfall && data.labels.length >= 3) {
    const n = data.labels.length;
    const edge = (i: number) => (i === 0 || i === n - 1) && !!data.coverage[i];
    if (edge(0) || edge(n - 1)) {
      const dashed = (i: number) =>
        (edge(0) && i <= 1) || (edge(n - 1) && i >= n - 2);
      for (const main of [...series]) {
        if (String(main.id).endsWith(":previous")) continue;
        const points = main.data;
        series.push({
          ...main,
          id: `${main.id}:partial`,
          markPoint: undefined,
          areaStyle: undefined,
          lineStyle: { ...main.lineStyle, type: "dashed" },
          data: points.map((point, i) =>
            dashed(i) ? point : { ...point, value: null },
          ),
        });
        main.data = points.map((point, i) =>
          edge(i) ? { ...point, value: null } : point,
        );
      }
    }
  }
  if (series[0] && guidance) {
    const marks: { name: string; xAxis?: string; yAxis?: number }[] =
      guidance.annotations
        .map((a) => ({
          name: a.label,
          xAxis: data.labels.find(
            (_, i) =>
              data.periods[i] &&
              data.periods[i]![0] <= a.day &&
              data.periods[i]![1] >= a.day,
          ),
        }))
        .filter((a) => a.xAxis);
    if (waterfall)
      for (const plan of guidance.plans) {
        if (plan.forecast !== null)
          marks.push({
            name: t.forecast,
            yAxis:
              Number(plan.forecast) /
              (data.unit.includes("млн")
                ? 1e6
                : data.unit.includes("тыс")
                  ? 1000
                  : 1),
          });
        if (plan.plan !== null)
          marks.push({
            name: t.plan,
            yAxis:
              Number(plan.plan) /
              (data.unit.includes("млн")
                ? 1e6
                : data.unit.includes("тыс")
                  ? 1000
                  : 1),
          });
      }
    Object.assign(series[0], {
      markLine: {
        silent: true,
        symbol: "none",
        label: { show: false },
        lineStyle: series[0].markLine?.lineStyle ?? {
          color: color("--muted"),
          type: "dotted",
          opacity: 0.4,
        },
        data: [
          ...(series[0].markLine?.data ?? []),
          ...marks.map((mark) =>
            waterfall && horizontal && mark.yAxis !== undefined
              ? { name: mark.name, xAxis: mark.yAxis }
              : mark,
          ),
        ],
      },
    });
  }
  const option: EChartsCoreOption = {
    animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    animationDuration: 180,
    animationDurationUpdate: 180,
    grid: {
      top: waterfall ? 24 : 16,
      bottom: 12,
      left: 8,
      right: horizontal
        ? 68
        : options.endLabels && !compact && line
          ? Math.min(
              128,
              16 +
                7 *
                  Math.max(
                    0,
                    ...data.series
                      .filter((s) => !s.id.endsWith(":previous"))
                      .map((s) => s.label.length),
                  ),
            )
          : 16,
      containLabel: true,
    },
    tooltip: {
      trigger: "axis",
      renderMode: "html",
      confine: true,
      backgroundColor: color("--surface"),
      borderColor: color("--border"),
      textStyle: { color: color("--text"), fontFamily: color("--font") },
      axisPointer: {
        type: line ? "cross" : "shadow",
        lineStyle: { color: color("--muted"), width: 1 },
        label: { show: false },
      },
      formatter: (raw: unknown) => {
        const values = (Array.isArray(raw) ? raw : [raw]) as {
          dataIndex: number;
        }[];
        return tooltipRows(data, values[0]?.dataIndex ?? 0);
      },
    },
    xAxis: {
      type: "category",
      data: data.labels,
      axisLine: { lineStyle: { color: color("--border") } },
      axisTick: { show: false },
      tooltip: {
        show: true,
        formatter: ({ value }: { value: string }) => {
          const name = document.createElement("div");
          name.textContent = value;
          return name;
        },
      },
      axisLabel: {
        color: color("--muted"),
        fontSize,
        hideOverlap: !waterfall,
        interval: waterfall ? 0 : "auto",
        margin: 10,
        width: waterfall
          ? Math.max(40, (width - 72) / Math.max(1, data.labels.length) - 12)
          : compact
            ? 72
            : 120,
        overflow: waterfall ? "break" : "truncate",
        lineHeight: fontSize + 3,
        formatter: (v: string) =>
          /^\d{2}\.\d{2}\.\d{4}$/.test(v) ? v.slice(0, 5) : v,
      },
    },
    yAxis: {
      type: "value",
      name: "",
      nameTextStyle: { color: color("--muted"), fontSize },
      scale: !settings.zero,
      min:
        settings.zero &&
        !data.series.some((s) => s.values.some((v) => v !== null && v < 0))
          ? 0
          : undefined,
      max: settings.view === "percent" ? 100 : undefined,
      splitNumber: 3,
      axisLabel: {
        color: color("--muted"),
        fontSize,
        margin: 8,
        hideOverlap: true,
        formatter: (v: number) =>
          new Intl.NumberFormat("ru-RU", {
            notation: Math.abs(v) >= 10000 ? "compact" : "standard",
            maximumFractionDigits: 1,
          }).format(v),
      },
      splitLine: {
        lineStyle: { color: color("--chart-grid"), width: 1, type: "solid" },
      },
    },
    series: [
      ...(waterfall
        ? [
            {
              name: "offset",
              type: "bar",
              stack: "flow",
              silent: true,
              data: offsets,
              itemStyle: { color: "transparent" },
              tooltip: { show: false },
              emphasis: { disabled: true },
            },
          ]
        : []),
      ...series,
      ...referenceSeries,
    ],
  };
  if (horizontal) {
    const category = option.xAxis as Record<string, unknown>;
    option.xAxis = option.yAxis;
    option.yAxis = {
      ...category,
      inverse: true,
      axisLabel: {
        ...(category.axisLabel as Record<string, unknown>),
        color: color("--muted"),
        fontSize,
        hideOverlap: false,
        interval: 0,
        width: waterfall ? 124 : Math.min(160, width * 0.3),
        overflow: waterfall ? "break" : "truncate",
      },
    };
  }
  // A single categorical share series is a composition, not a 100% stacked bar.
  if (
    settings.view === "percent" &&
    !data.time &&
    data.series.length === 1 &&
    data.labels.length <= 5
  ) {
    option.xAxis = undefined;
    option.yAxis = undefined;
    option.grid = undefined;
    option.tooltip = {
      ...(option.tooltip as Record<string, unknown>),
      trigger: "item",
    };
    option.series = [
      {
        id: data.series[0].id,
        name: data.series[0].label,
        type: "pie",
        radius: ["44%", "70%"],
        center: ["50%", "48%"],
        minAngle: 3,
        avoidLabelOverlap: true,
        label: {
          show: true,
          position: "outside",
          color: color("--text"),
          formatter: "{b}\n{c}%",
          fontSize,
          width: compact ? 64 : 120,
          overflow: "truncate",
        },
        labelLine: {
          length: 8,
          length2: 8,
          lineStyle: { color: color("--muted") },
        },
        labelLayout: { hideOverlap: true },
        itemStyle: { borderColor: color("--surface"), borderWidth: 2 },
        data: data.labels.map((name, index) => ({
          name,
          value: data.series[0].values[index],
          itemStyle: {
            color: chartColor(data.categoryIds?.[index] ?? name, css),
          },
        })),
      },
    ];
  }
  return option;
}
