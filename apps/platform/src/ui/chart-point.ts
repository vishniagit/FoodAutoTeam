import { marketplace, type PreparedChart } from "./chart-model";

export type ChartPoint = {
  label: string;
  seriesId: string;
  provider?: "wb" | "ozon" | "ym";
  pointId?: string;
  period?: [string, string];
  breakdown?: string;
};

/** Use prepared identities: visible indices change after filtering and top-N. */
export function chartPoint(
  data: PreparedChart,
  index: number,
  seriesIndex: number,
): ChartPoint | null {
  const series = data.series[seriesIndex];
  if (
    !series ||
    !Number.isInteger(index) ||
    index < 0 ||
    index >= data.labels.length ||
    series.values[index] == null
  )
    return null;
  const provider = marketplace(data.categoryIds?.[index] ?? series.id);
  let period = data.periods[index] ?? undefined;
  if (period && series.id.endsWith(":previous") && data.range) {
    const days =
      (Date.parse(data.range[1]) - Date.parse(data.range[0])) / 86400000 + 1;
    period = period.map((day) =>
      new Date(Date.parse(day + "T12:00:00Z") - days * 86400000)
        .toISOString()
        .slice(0, 10),
    ) as [string, string];
  }
  return {
    label: data.labels[index],
    seriesId: series.id,
    provider: ["wb", "ozon", "ym"].includes(provider)
      ? (provider as ChartPoint["provider"])
      : undefined,
    pointId: data.pointIds[index],
    period,
  };
}
