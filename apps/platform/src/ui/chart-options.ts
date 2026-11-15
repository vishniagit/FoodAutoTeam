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

export function chartColor(id: string, css: CSSStyleDeclaration) {
  const base = marketplace(id);
  if (["wb", "ozon", "ym"].includes(base))
    return css.getPropertyValue(`--mp-${base}`).trim();
  const slot = palette.order.indexOf(base);
  return css.getPropertyValue(`--series-${slot >= 0 ? slot + 1 : 4}`).trim();
}
export function tooltipRows(data: PreparedChart, index: number) {
  const root = document.createElement("div");
  const heading = document.createElement("strong");
  heading.textContent = data.labels[index] ?? "";
  root.append(heading);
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
export function chartOptions(
  data: PreparedChart,
  settings: ChartSettings,
  width: number,
  texture: boolean,
): EChartsCoreOption {
  const css = getComputedStyle(document.documentElement),
    color = (name: string) => css.getPropertyValue(name).trim();
  const line = ["line", "area"].includes(settings.view),
    stacked = ["stacked", "percent"].includes(settings.view),
    waterfall = settings.view === "waterfall";
  const compact = width < 480,
    fontSize = parseFloat(color("--density-caption")) || 12;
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
    const seriesColor = chartColor(s.id, css);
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
        itemStyle: data.categoryIds
          ? { color: chartColor(data.categoryIds[index], css) }
          : undefined,
        symbol: data.categoryIds ? symbol(data.categoryIds[index]) : undefined,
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
        type: s.id.endsWith(":previous")
          ? "dashed"
          : marketplace(s.id) === "ozon"
            ? "dashed"
            : marketplace(s.id) === "ym"
              ? "dotted"
              : "solid",
      },
      itemStyle: {
        color: seriesColor,
        borderRadius: line ? 0 : [4, 4, 0, 0],
        borderColor: color("--surface"),
        borderWidth: 2,
        ...(texture || matchMedia("(forced-colors: active)").matches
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
        line && !compact && data.series.length <= 4
          ? {
              show: true,
              formatter: () => `${marker(s.id)} ${s.label}`,
              color: color("--text"),
              fontSize,
            }
          : undefined,
      labelLayout: { hideOverlap: true },
      // Numbers are deliberately selective; every point remains in the table.
      label:
        !line && !stacked
          ? {
              show: true,
              position: "top",
              color: color("--text"),
              fontSize,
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
  return {
    animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    animationDuration: 180,
    animationDurationUpdate: 180,
    grid: {
      top: 36,
      bottom: compact ? 64 : 48,
      left: compact ? 44 : 64,
      right: line && !compact && data.series.length <= 4 ? 136 : 24,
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
      axisLabel: {
        color: color("--muted"),
        fontSize,
        hideOverlap: true,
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
    ],
  };
}
