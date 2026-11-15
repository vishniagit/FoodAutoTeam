import { c } from "../i18n/real";
import { msg, fmt } from "../i18n/ru";
import { useEffect, useRef, useState, useMemo } from "react";
import { init, use as register, type EChartsType } from "echarts/core";
import { LineChart, BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { Button } from "./primitives";
import { useLab } from "../lab/context";
import palette from "./palette.tokens.json" with { type: "json" };
import { valueLabelTarget } from "./chart-labels";
register([LineChart, BarChart, GridComponent, TooltipComponent, SVGRenderer]);
const formatMetric = (value: number | null | undefined) =>
  value == null
    ? c.unknown
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
        value,
      );
export type ChartSeries = {
  id: string;
  label: string;
  values: (number | null)[];
};
export default function Chart({
  values,
  label,
  type = "line",
  labels,
  axisLabels,
  unit = msg("chart_unit_money"),
  series: provided,
  categoryIds,
  valueLabels = "all",
}: {
  values: (number | null)[];
  label: string;
  type?: "line" | "bar" | "waterfall";
  categoryIds?: string[];
  labels?: string[];
  axisLabels?: string[];
  unit?: string;
  series?: ChartSeries[];
  valueLabels?: "all" | "maximum";
}) {
  const detailScale =
    unit === c.moneyUnit ? 1000 : unit === c.millionUnit ? 1000000 : 1;
  const detailUnit = detailScale === 1 ? unit : "₽";
  const ref = useRef<HTMLDivElement>(null);
  const instance = useRef<EChartsType | null>(null);
  const [view, setView] = useState("chart");
  const { chartPatterns: texture } = useLab();
  const [active, setActive] = useState(0);
  const [isolated, setIsolated] = useState<string | null>(null);
  const series = useMemo(
    () => provided ?? [{ id: "wb", label, values }],
    [provided, label, values],
  );
  const names = useMemo(
    () =>
      labels ??
      values.map((_, i) => `${String(i + 1).padStart(2, "0")}.10.2026`),
    [labels, values],
  );
  const visible = useMemo(
    () => (isolated ? series.filter((s) => s.id === isolated) : series),
    [series, isolated],
  );
  useEffect(() => {
    if (!ref.current || view !== "chart") return;
    const chart = init(ref.current, undefined, { renderer: "svg" });
    instance.current = chart;
    const update = () => {
      const compact = chart.getWidth() < 480;
      const css = getComputedStyle(document.documentElement);
      const color = (name: string) => css.getPropertyValue(name).trim();
      const fontSize = parseFloat(color("--density-caption")) || 12.5;
      const colors =
        palette[
          document.documentElement.dataset.theme === "dark" ? "dark" : "light"
        ].series;
      const nf = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
      const target = valueLabelTarget(
        visible,
        chart.getWidth() - 80,
        type === "waterfall",
      );
      const labelNumber = new Intl.NumberFormat("ru-RU", {
        maximumFractionDigits: detailScale > 1 ? 0 : 2,
      });
      const positions: number[] = [];
      let running = 0;
      values.forEach((v, i) => {
        if (i === values.length - 1) {
          positions.push(0);
        } else {
          const next = running + (v ?? 0);
          positions.push(Math.min(running, next));
          running = next;
        }
      });
      chart.setOption({
        animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
        animationDuration: 180,
        animationDurationUpdate: 180,
        grid: {
          top: 32,
          bottom: type === "waterfall" ? 48 : 40,
          left: 56,
          right: !compact && type === "line" && visible.length > 1 ? 128 : 24,
        },
        tooltip: {
          trigger: type === "line" ? "axis" : "item",
          renderMode: "html",
          confine: true,
          axisPointer:
            type === "line"
              ? {
                  type: "cross",
                  lineStyle: { width: 1, color: color("--muted") },
                  label: { show: false },
                }
              : undefined,
          backgroundColor: color("--surface"),
          borderColor: color("--border"),
          textStyle: { color: color("--text"), fontFamily: "Inter Variable" },
          formatter: (raw: unknown) => {
            const rows = (Array.isArray(raw) ? raw : [raw]) as {
              seriesName: string;
              value: number;
              name: string;
              dataIndex: number;
            }[];
            const root = document.createElement("div");
            for (const r of rows) {
              const row = document.createElement("div");
              const amount = document.createElement("strong");
              amount.textContent = `${nf.format((type === "waterfall" ? (values[r.dataIndex] ?? 0) : r.value) * detailScale)} ${detailUnit}`;
              const name = document.createElement("span");
              name.textContent = ` · ${r.seriesName} · ${r.name}`;
              row.append(amount, name);
              root.append(row);
            }
            return root;
          },
        },
        xAxis: {
          type: "category",
          data: names,
          axisLine: { lineStyle: { color: color("--border") } },
          axisTick: { show: false },
          axisLabel: {
            interval: !compact && type === "waterfall" ? 0 : "auto",
            hideOverlap: true,
            color: color("--muted"),
            fontFamily: "Inter Variable",
            fontSize,
            lineHeight:
              type === "waterfall" ? Math.ceil(fontSize / 4) * 4 : undefined,
            formatter: (v: string, i: number) =>
              axisLabels?.[i] ?? (v.includes(".2026") ? v.slice(0, 5) : v),
          },
        },
        yAxis: {
          type: "value",
          name: unit,
          nameTextStyle: { color: color("--muted"), fontSize },
          splitNumber: 3,
          min: 0,
          axisLabel: {
            color: color("--muted"),
            fontSize,
            formatter: (v: number) => nf.format(v),
          },
          splitLine: {
            lineStyle: {
              width: 1,
              type: "solid",
              color: color("--chart-grid"),
            },
          },
        },
        series: [
          ...(type === "waterfall"
            ? [
                {
                  name: "offset",
                  type: "bar",
                  stack: "flow",
                  silent: true,
                  itemStyle: { color: "transparent" },
                  data: positions,
                  emphasis: { disabled: true },
                  tooltip: { show: false },
                },
              ]
            : []),
          ...visible.map((s, i) => {
            const slot = Math.max(palette.order.indexOf(s.id), 0);
            return {
              id: s.id,
              name: s.label,
              type: type === "waterfall" ? "bar" : type,
              stack: type === "waterfall" ? "flow" : undefined,
              data:
                type === "waterfall"
                  ? s.values.map((v) => (v === null ? null : Math.abs(v)))
                  : categoryIds
                    ? s.values.map((value, index) => ({
                        value,
                        itemStyle: {
                          color:
                            colors[
                              Math.max(
                                palette.order.indexOf(categoryIds[index]),
                                0,
                              )
                            ],
                        },
                      }))
                    : s.values,
              barWidth: type === "waterfall" ? "50%" : undefined,
              barMaxWidth: type === "waterfall" ? undefined : 24,
              barGap: "8%",
              smooth: 0.18,
              symbol: "circle",
              symbolSize: 8,
              showSymbol: false,
              lineStyle: {
                width: 2,
                type:
                  texture || matchMedia("(forced-colors: active)").matches
                    ? ["solid", "dashed", "dotted"][slot % 3]
                    : "solid",
                color: colors[slot],
                cap: "round",
                join: "round",
              },
              itemStyle: {
                color: colors[slot],
                borderRadius: type !== "line" ? [4, 4, 0, 0] : 0,
                ...(texture || matchMedia("(forced-colors: active)").matches
                  ? {
                      decal: {
                        symbol: "rect",
                        dashArrayX: [1, 0],
                        dashArrayY: [2, 6],
                        rotation: slot % 2 ? Math.PI * 0.75 : Math.PI * 0.25,
                      },
                    }
                  : {}),
              },
              endLabel:
                !compact && type === "line" && visible.length > 1 && visible.length <= 4
                  ? {
                      show: true,
                      formatter: () => s.label,
                      color: color("--text"),
                      fontSize,
                    }
                  : undefined,
              label:
                type !== "line"
                  ? {
                      show: true,
                      position: "top",
                      formatter: ({
                        value,
                        dataIndex,
                      }: {
                        value: number;
                        dataIndex: number;
                      }) => {
                        if (
                          (valueLabels === "maximum" || compact) &&
                          (target?.series !== i || target.index !== dataIndex)
                        )
                          return "";
                        const amount =
                          type === "waterfall" ? values[dataIndex] : value;
                        return valueLabels === "maximum" && amount != null
                          ? `${labelNumber.format(amount)} ${unit}`
                          : formatMetric(amount);
                      },
                      color: color("--text"),
                      fontSize,
                    }
                  : undefined,
              emphasis: {
                focus: "series",
                itemStyle: {
                  borderColor: color("--chart-selection"),
                  borderWidth: 2,
                },
              },
              areaStyle:
                type === "line" &&
                (visible.length === 1 ||
                  document.documentElement.dataset.direction === "b")
                  ? {
                      color: {
                        type: "linear",
                        x: 0,
                        y: 0,
                        x2: 0,
                        y2: 1,
                        colorStops: [
                          { offset: 0, color: colors[slot] },
                          { offset: 1, color: `${colors[slot]}00` },
                        ],
                      },
                      opacity:
                        Number.parseFloat(color("--chart-fill-opacity")) || 0.1,
                    }
                  : undefined,
              z: i + 1,
            };
          }),
        ],
      });
    };
    update();
    chart.on("updateAxisPointer", (event: unknown) => {
      const e = event as { axesInfo?: { value: number }[] };
      if (e.axesInfo?.[0]) setActive(Number(e.axesInfo[0].value));
    });
    const resize = new ResizeObserver(() => {
      chart.resize();
      update();
    });
    resize.observe(ref.current);
    const theme = new MutationObserver(update);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: [
        "data-theme",
        "data-direction",
        "data-accent",
        "data-density",
      ],
    });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
      instance.current = null;
    };
  }, [
    values,
    label,
    type,
    names,
    axisLabels,
    unit,
    visible,
    texture,
    view,
    categoryIds,
    detailScale,
    detailUnit,
    valueLabels,
  ]);
  const selected = Math.min(active, values.length - 1);
  return (
    <figure className="chart-figure">
      <div
        className="chart-controls"
        role="group"
        aria-label={msg("chart_view")}
      >
        <Button
          variant="ghost"
          aria-pressed={view === "chart"}
          onClick={() => setView("chart")}
        >
          {msg("chart_plot")}
        </Button>
        <Button
          variant="ghost"
          aria-pressed={view === "table"}
          onClick={() => setView("table")}
        >
          {msg("chart_table")}
        </Button>
      </div>
      {categoryIds && categoryIds.length > 1 && (
        <div className="chart-legend">
          {categoryIds.map((id, i) => (
            <span className="chart-category-legend" key={id}>
              <span
                className={`series-key series-${palette.order.indexOf(id) + 1}`}
              />
              {names[i]}
            </span>
          ))}
        </div>
      )}
      {series.length > 1 && (
        <div className="chart-legend" aria-label={msg("chart_summary")}>
          {series.map((s) => (
            <button
              key={s.id}
              aria-pressed={isolated === s.id}
              onClick={() => setIsolated((v) => (v === s.id ? null : s.id))}
            >
              <span
                className={`series-key series-${palette.order.indexOf(s.id) + 1}`}
              />
              {s.label}
            </button>
          ))}
        </div>
      )}
      {view === "chart" ? (
        <div
          key="plot"
          className="chart"
          ref={ref}
          role="img"
          tabIndex={0}
          aria-label={fmt(
            "chart_values",
            label,
            visible.map((s) => `${s.label}: ${s.values.join(", ")}`).join("; "),
            unit,
          )}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault();
              const next =
                (selected + (e.key === "ArrowRight" ? 1 : -1) + values.length) %
                values.length;
              setActive(next);
              instance.current?.dispatchAction({
                type: "showTip",
                seriesIndex: type === "waterfall" ? 1 : 0,
                dataIndex: next,
              });
            }
          }}
        />
      ) : (
        <div key="table" className="chart-table table-scroll" tabIndex={0}>
          <table>
            <caption className="sr-only">{msg("chart_data")}</caption>
            <thead>
              <tr>
                <th scope="col">{msg("chart_category")}</th>
                {visible.map((s) => (
                  <th scope="col" key={s.id}>
                    {s.label} · {detailUnit}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {names.map((name, i) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  {visible.map((s) => (
                    <td key={s.id} className="numeric">
                      {formatMetric(
                        s.values[i] === null
                          ? null
                          : s.values[i]! * detailScale,
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <figcaption>
        <output className="chart-readout" aria-live="polite">
          {names[selected]} ·{" "}
          {visible
            .map(
              (s) =>
                `${s.label}: ${formatMetric(s.values[selected] === null ? null : s.values[selected]! * detailScale)} ${detailUnit}`,
            )
            .join(" · ")}
        </output>
        <span className="muted small">{fmt("chart_caption", label, unit)}</span>
      </figcaption>
    </figure>
  );
}
