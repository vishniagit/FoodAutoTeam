import type { EChartsCoreOption } from "echarts/core";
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

export function chartColor(id: string, css: CSSStyleDeclaration) {
  const base = marketplace(id);
  if (["wb", "ozon", "ym"].includes(base))
    return css.getPropertyValue(`--mp-${base}`).trim();
  if (base === "total") return css.getPropertyValue("--accent").trim();
  const slot = palette.order.indexOf(base);
  return css.getPropertyValue(`--series-${slot >= 0 ? slot + 1 : 4}`).trim();
}
export function tooltipRows(data: PreparedChart, index: number) {
  const root = document.createElement("div");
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
    name.textContent = ` · ${marker(data.categoryIds?.[index] ?? s.id)} ${s.label}`;
    row.append(amount, name);
    root.append(row);
  }
  return root;
}
const horizontalChart = (data: PreparedChart, view: ChartSettings["view"]) =>
  !data.time && view !== "waterfall" && data.labels.length > 5;

export function chartMinHeight(
  data: PreparedChart,
  view: ChartSettings["view"],
) {
  // Reserve space for the grid and value axis, then at least 24px per row.
  return horizontalChart(data, view)
    ? data.labels.length * 24 + 160
    : undefined;
}
export function chartOptions(
  data: PreparedChart,
  settings: ChartSettings,
  width: number,
  texture: boolean,
  guidance?: import("./use-chart-guidance").Guidance,
): EChartsCoreOption {
  const css = getComputedStyle(document.documentElement),
    color = (name: string) => css.getPropertyValue(name).trim();
  const line = ["line", "area"].includes(settings.view),
    stacked = ["stacked", "percent"].includes(settings.view),
    waterfall = settings.view === "waterfall";
  const horizontal = horizontalChart(data, settings.view);
  const compact = width < 480,
    fontSize = parseFloat(color("--density-caption")) || 12;
  const currentSeries = data.series.filter((s) => !s.id.endsWith(":previous"));
  const endLabels =
    line && !compact && currentSeries.length > 1 && currentSeries.length <= 4;
  const offsets: (number | null)[] = [];
  let running: number | null = 0;
  data.series[0]?.values.forEach((v, i, values) => {
    if (i === values.length - 1)
      offsets.push(v === null ? null : Math.min(0, v));
    else if (v === null || running === null) {
      offsets.push(null);
      running = null;
    } else {
      offsets.push(Math.min(running, running + v));
      running += v;
    }
  });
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
    return {
      id: s.id,
      name: s.label,
      type: line ? "line" : "bar",
      stack: waterfall ? "flow" : stacked ? "stack" : undefined,
      data: s.values.map((v, index) => ({
        value: waterfall ? (v === null ? null : Math.abs(v)) : v,
        itemStyle: waterfall
          ? {
              color: color(
                index === s.values.length - 1
                  ? "--accent"
                  : v !== null && v < 0
                    ? "--danger"
                    : "--success",
              ),
            }
          : data.categoryIds
            ? { color: chartColor(data.categoryIds[index], css) }
            : undefined,
        symbol: data.coverage[index]
          ? "emptyCircle"
          : data.categoryIds
            ? symbol(data.categoryIds[index])
            : undefined,
      })),
      barMaxWidth: 24,
      barGap: "8%",
      smooth: false,
      connectNulls: false,
      symbol: symbol(s.id),
      symbolSize: 8,
      showSymbol: true,
      showAllSymbol: false,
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
        endLabels && !previous
          ? {
              show: true,
              formatter: () => `${marker(s.id)} ${s.label}`,
              color: seriesColor,
              opacity,
              fontSize,
              lineHeight: fontSize + 4,
              minMargin: 8,
              offset: [0, -8],
            }
          : undefined,
      labelLayout: { hideOverlap: true, moveOverlap: "shiftY" },
      // Numbers are deliberately selective; every point remains in the table.
      label:
        !line && !stacked
          ? {
              show: true,
              position: horizontal ? "insideRight" : "top",
              color: color(horizontal ? "--surface" : "--text"),
              fontSize,
              lineHeight: fontSize + 4,
              minMargin: 8,
              formatter: ({ dataIndex }: { dataIndex: number }) => {
                return dataIndex === maximumIndex
                  ? number(s.values[dataIndex])
                  : "";
              },
            }
          : undefined,
      emphasis: { focus: "series" },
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
        lineStyle: { color: color("--muted"), type: "dotted", opacity: 0.4 },
        data: marks,
      },
    });
  }
  const option: EChartsCoreOption = {
    animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    animationDuration: 180,
    animationDurationUpdate: 180,
    grid: {
      top: 36,
      bottom: compact ? 64 : 48,
      left: compact ? 44 : 64,
      right: endLabels ? 136 : 24,
      containLabel: true,
    },
    tooltip: {
      trigger: "axis",
      renderMode: "html",
      confine: true,
      backgroundColor: color("--surface"),
      borderColor: color("--border"),
      textStyle: { color: color("--text"), fontFamily: "Inter Variable" },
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
        hideOverlap: true,
        interval: "auto",
        margin: 16,
        width: compact ? 72 : 120,
        overflow: "truncate",
        formatter: (v: string) =>
          /^\d{2}\.\d{2}\.\d{4}$/.test(v) ? v.slice(0, 5) : v,
      },
    },
    yAxis: {
      type: "value",
      name: data.unit,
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
        margin: 12,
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
        width: compact ? 88 : 160,
        overflow: "truncate",
      },
    };
  }
  return option;
}
