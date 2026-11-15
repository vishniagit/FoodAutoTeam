import { useEffect, useRef, useState } from "react";
import { init, use as register, type EChartsType } from "echarts/core";
import { LineChart, BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { Button, EmptyState } from "../../ui/primitives";
import palette from "../../ui/palette.tokens.json";
import { p3 as t } from "../../i18n/p3";
register([LineChart, BarChart, GridComponent, TooltipComponent, SVGRenderer]);
export type Series = { id: string; label: string; values: (number | null)[] };
/** Live-data counterpart of the P1 chart; it has no dependency on lab fixtures. */
export default function Chart({
  label,
  labels,
  series,
  waterfall = false,
  unit = t.rubles,
}: {
  label: string;
  labels: string[];
  series: Series[];
  waterfall?: boolean;
  unit?: string;
}) {
  const [view, setView] = useState("chart");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || view !== "chart") return;
    const chart: EChartsType = init(ref.current, undefined, {
      renderer: "svg",
    });
    const update = () => {
      const css = getComputedStyle(document.documentElement);
      const color = (name: string) => css.getPropertyValue(name).trim();
      const colors =
        palette[
          document.documentElement.dataset.theme === "dark" ? "dark" : "light"
        ].series;
      // Geometry uses signed values supplied by the accounting API; no money
      // aggregation or profit calculation is performed in the browser.
      let running = 0;
      const values = series[0]?.values || [];
      const positions = values.map((value, i) => {
        if (i === values.length - 1) return 0;
        const next = running + (value || 0);
        const position = Math.min(running, next);
        running = next;
        return position;
      });
      chart.setOption(
        {
          animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
          textStyle: { fontFamily: color("--font"), color: color("--text") },
          grid: {
            top: 16,
            left: 16,
            right: 16,
            bottom: waterfall ? 100 : 32,
            containLabel: true,
          },
          tooltip: { trigger: "axis", renderMode: "richText" },
          xAxis: {
            type: "category",
            data: labels,
            axisLabel: {
              color: color("--muted"),
              rotate: waterfall ? 30 : 0,
              width: waterfall ? 80 : undefined,
              overflow: "truncate",
            },
            axisLine: { lineStyle: { color: color("--border") } },
          },
          yAxis: {
            type: "value",
            axisLabel: {
              color: color("--muted"),
              formatter: (value: number) =>
                new Intl.NumberFormat("ru-RU", { notation: "compact" }).format(
                  value,
                ),
            },
            splitLine: { lineStyle: { color: color("--chart-grid") } },
          },
          series: [
            ...(waterfall
              ? [
                  {
                    type: "bar",
                    stack: "flow",
                    silent: true,
                    itemStyle: { color: "transparent" },
                    data: positions,
                    tooltip: { show: false },
                  },
                ]
              : []),
            ...series.map((row, i) => ({
              name: row.label,
              type: waterfall ? "bar" : "line",
              stack: waterfall ? "flow" : undefined,
              data: waterfall
                ? row.values.map((value) =>
                    value === null ? null : Math.abs(value),
                  )
                : row.values,
              barWidth: waterfall ? "50%" : undefined,
              showSymbol: false,
              smooth: 0.18,
              connectNulls: false,
              lineStyle: {
                color:
                  colors[
                    Math.max(palette.order.indexOf(row.id), i) % colors.length
                  ],
                type: (["solid", "dashed", "dotted"] as const)[i % 3],
              },
              itemStyle: {
                color:
                  colors[
                    Math.max(palette.order.indexOf(row.id), i) % colors.length
                  ],
              },
            })),
          ],
        },
        true,
      );
    };
    update();
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(ref.current);
    const theme = new MutationObserver(update);
    theme.observe(document.documentElement, { attributes: true });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [label, labels, series, unit, view, waterfall]);
  if (!series.some((row) => row.values.some((value) => value !== null)))
    return <EmptyState title={t.noData} reason={t.missing} />;
  return (
    <figure className="chart-figure">
      <div className="chart-legend">
        {series.map((row) => (
          <span className={`market ${row.id}`} key={row.id}>
            <span className="market-key" aria-hidden="true" />
            {row.label}
          </span>
        ))}
      </div>
      <div className="row-between">
        <span className="small muted">{unit}</span>
        <Button
          variant="ghost"
          onClick={() => setView(view === "chart" ? "table" : "chart")}
        >
          {view === "chart" ? t.table : t.chart}
        </Button>
      </div>
      {view === "chart" ? (
        <div className="chart" ref={ref} role="img" aria-label={label} />
      ) : (
        <div className="table-scroll" tabIndex={0}>
          <table>
            <caption className="sr-only">
              {t.chartData}: {label}
            </caption>
            <thead>
              <tr>
                <th>{t.date}</th>
                {series.map((row) => (
                  <th key={row.id}>
                    {row.label} · {unit}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {labels.map((day, index) => (
                <tr key={`${day}:${index}`}>
                  <th scope="row">{day}</th>
                  {series.map((row) => (
                    <td key={row.id}>
                      {row.values[index] == null
                        ? t.noData
                        : new Intl.NumberFormat("ru-RU", {
                            maximumFractionDigits: 2,
                          }).format(row.values[index]!)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <figcaption className="muted small">
        {label} · {unit}
      </figcaption>
    </figure>
  );
}
