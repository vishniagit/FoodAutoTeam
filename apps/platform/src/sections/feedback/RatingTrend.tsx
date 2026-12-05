import { useEffect, useMemo, useRef, useState } from "react";
import { Table2 } from "lucide-react";
import { init, use as register } from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { toast } from "sonner";
import { charts } from "../../i18n/charts";
import { date } from "../../lib/format";
import { defaults, number, prepareChart, type ChartSeries } from "../../ui/chart-model";
import { downloadCSV, downloadPNG, downloadXLSX } from "../../ui/chart-download";
import { OverflowActions } from "../../ui/OverflowActions";
import { chartColorToken, chartOptions } from "../../ui/chart-options";
import { echartsColors } from "../../ui/echarts-colors";
import { Button } from "../../ui/primitives";
import { f } from "./copy";

register([LineChart, GridComponent, TooltipComponent, SVGRenderer]);

const settings = { ...defaults, view: "line", zero: false } as const;

export default function RatingTrend({ dates, series }: { dates: string[]; series: ChartSeries[] }) {
  const figure = useRef<HTMLDivElement>(null);
  const plot = useRef<HTMLDivElement>(null);
  const [table, setTable] = useState(false);

  const data = useMemo(() => prepareChart({
    labels: dates.map(date), dates, series, unit: f.ratingUnit, aggregation: "none",
  }, settings), [dates, series]);

  useEffect(() => {
    const element = plot.current;
    if (!element || table) return;
    const chart = init(element, undefined, { renderer: "svg" });
    const update = () => {
      chart.resize();
      const options = chartOptions(data, settings, element.clientWidth, false);
      chart.setOption(echartsColors({
        ...options,
        yAxis: { ...(options.yAxis as Record<string, unknown>), min: 1, max: 5, interval: 1 },
      }), true);
      element.querySelector("svg")?.setAttribute("aria-hidden", "true");
    };
    const resize = new ResizeObserver(update);
    resize.observe(element);
    const theme = new MutationObserver(update);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "data-accent", "data-direction"],
    });
    update();
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [data, table]);

  const reportFailure = () => toast.error(charts.error);

  return <div ref={figure} className="stack" data-chart-id="feedback.ratings">
    <div className="row">
      <Button size="compact" icon={<Table2 size={16} />} onClick={() => setTable(!table)} aria-pressed={table}>
        {charts.table}
      </Button>
      <OverflowActions>
        <Button size="compact" disabled={table} onClick={() => {
          if (figure.current) void downloadPNG(figure.current, f.ratingTrend, data).catch(reportFailure);
        }}>{charts.png}</Button>
        <Button size="compact" onClick={() => downloadCSV(data, f.ratingTrend)}>{charts.csv}</Button>
        <Button size="compact" onClick={() => void downloadXLSX(data, settings, f.ratingTrend, f.analyticsHint).catch(reportFailure)}>{charts.xlsx}</Button>
      </OverflowActions>
      <ul className="p11-rating-legend" role="list">
        {series.map(line => <li key={line.id}>
          <span aria-hidden="true" style={{ backgroundColor: `var(${chartColorToken(line.id)})` }} />
          {line.label}
        </li>)}
      </ul>
    </div>
    {table ? <div className="table-scroll" tabIndex={0} role="region" aria-label={f.ratingTrend}>
      <table>
        <caption>{f.ratingTrend}</caption>
        <thead><tr><th scope="col">{f.date}</th>{series.map(line => <th key={line.id} scope="col">{line.label}</th>)}</tr></thead>
        <tbody>
          {dates.map((day, index) => <tr key={day}>
            <th scope="row">{date(day)}</th>
            {series.map(line => <td key={line.id} className="numeric">{line.values[index] == null ? f.noData : number(line.values[index])}</td>)}
          </tr>)}
        </tbody>
      </table>
    </div> : <div className="chart p11-rating-plot" ref={plot} role="img" aria-label={f.ratingTrend} />}
  </div>;
}
