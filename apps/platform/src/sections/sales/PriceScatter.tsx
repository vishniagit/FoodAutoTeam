import { useEffect, useRef } from "react";
import { init, use as register } from "echarts/core";
import { ScatterChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import type { components } from "../../api/schema";
import { echartsColors } from "../../ui/echarts-colors";
import { a7 } from "../insights/analyses-copy";
register([ScatterChart, GridComponent, TooltipComponent, SVGRenderer]);
type Point = components["schemas"]["ElasticityPoint"];
export default function PriceScatter({ points }: { points: Point[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = init(ref.current, undefined, { renderer: "svg" });
    const update = () => {
      const css = getComputedStyle(document.documentElement);
      const color = (key: string) => css.getPropertyValue(key).trim();
      chart.setOption(
        echartsColors({
          animation: false,
          textStyle: { color: color("--muted"), fontFamily: "inherit" },
          grid: {
            left: 16,
            right: 24,
            top: 24,
            bottom: 48,
            containLabel: true,
          },
          tooltip: {
            trigger: "axis",
            axisPointer: { type: "cross" },
            valueFormatter: (value: number) =>
              new Intl.NumberFormat("ru-RU").format(value),
          },
          xAxis: {
            type: "value",
            name: a7.buyerPrice,
            nameLocation: "middle",
            nameGap: 28,
            scale: true,
            axisLine: { lineStyle: { color: color("--border") } },
            splitLine: { show: false },
          },
          yAxis: {
            type: "value",
            name: a7.unitsWeek,
            nameLocation: "end",
            nameTextStyle: { align: "left" },
            axisLabel: { showMinLabel: false, hideOverlap: true },
            splitLine: { lineStyle: { color: color("--chart-grid") } },
          },
          series: [
            {
              name: a7.priceUnits,
              type: "scatter",
              symbolSize: 10,
              itemStyle: { color: color("--muted") },
              data: points
                .filter((p) => p.price !== null && p.units !== null)
                .map((p) => ({
                  value: [Number(p.price), Number(p.units)],
                  itemStyle: p.attention ? {
                    borderWidth: 2,
                    borderColor: color(p.attention.level === "critical" ? "--danger" : "--serious"),
                  } : undefined,
                })),
            },
          ],
        }),
        true,
      );
    };
    update();
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(ref.current);
    const theme = new MutationObserver(update);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "data-direction", "data-accent"],
    });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [points]);
  // The adjacent table exposes every point to keyboard and screen readers.
  return <div className="analysis-scatter" ref={ref} aria-hidden="true" />;
}
