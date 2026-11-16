import {
  datasetGrain,
  isoDate,
  type ChartDataset,
  type ChartView,
} from "./chart-model";

/** Size the plot itself, independently of toolbars, notes and viewport breakpoints. */
export function responsiveChartHeight(width: number) {
  if (width < 480)
    return Math.round(Math.max(220, Math.min(260, width * 0.72)));
  if (width < 900)
    return Math.round(Math.max(260, Math.min(300, width * 0.36)));
  return Math.round(Math.max(320, Math.min(380, 320 + (width - 1000) * 0.08)));
}

export function legendMode(series: number, waterfall = false) {
  return waterfall || series <= 1 ? "none" : series <= 4 ? "inline" : "menu";
}

export function defaultChartGrain(data: ChartDataset) {
  const grain = datasetGrain(data);
  const dates = (data.dates ?? data.labels)
    .map(isoDate)
    .filter((d): d is string => !!d)
    .sort();
  const range = data.period ?? [dates[0], dates.at(-1)];
  return grain === "day" &&
    data.aggregation !== "none" &&
    dates.length === data.labels.length &&
    (Date.parse(range[1] ?? "") - Date.parse(range[0] ?? "")) / 86400000 >= 45
    ? "week"
    : grain;
}

export function isComposition(
  data: Pick<ChartDataset, "labels" | "series" | "unit" | "aggregation">,
) {
  const values = data.series[0]?.values ?? [];
  return (
    data.labels.length > 1 &&
    data.labels.length <= 5 &&
    data.series.length === 1 &&
    data.unit === "%" &&
    data.aggregation !== "none" &&
    values.every((v) => v !== null && v >= 0) &&
    Math.abs(values.reduce<number>((sum, v) => sum + (v ?? 0), 0) - 100) < 0.01
  );
}

/** Automatic defaults never turn arbitrary percentages into additive shares. */
export function recommendedChartView(data: ChartDataset): ChartView {
  if (
    (data.dates ?? data.labels).length &&
    (data.dates ?? data.labels).every((v) => isoDate(v))
  )
    return "line";
  if (isComposition(data)) return "percent";
  return data.labels.length <= 12 ? "bar" : "table";
}

export function waterfallLayout(values: (number | null)[]) {
  let running: number | null = 0;
  const levels: (number | null)[] = [];
  const offsets = values.map((value, index) => {
    if (index === values.length - 1) {
      levels.push(value);
      return value === null ? null : Math.min(0, value);
    }
    if (value === null || running === null) {
      running = null;
      levels.push(null);
      return null;
    }
    const offset = Math.min(running, running + value);
    running += value;
    levels.push(running);
    return offset;
  });
  return { offsets, levels };
}
