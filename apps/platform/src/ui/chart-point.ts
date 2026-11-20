import { marketplace, type ChartSettings, type PreparedChart } from "./chart-model";

export type ChartPoint = {
  label: string;
  seriesId: string;
  provider?: "wb" | "ozon" | "ym";
  pointId?: string;
  period?: [string, string];
  breakdown?: string;
  metric?: string;
  grain?: ChartSettings["grain"];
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
    const previous = data.previousPeriod;
    const fullMonth =
      data.range[0].endsWith("-01") &&
      new Date(Date.parse(data.range[1]) + 86400000).getUTCDate() === 1;
    if (
      previous &&
      (fullMonth || data.range[0].slice(5) === previous[0].slice(5))
    ) {
      const offset =
        (Number(previous[0].slice(0, 4)) - Number(data.range[0].slice(0, 4))) *
          12 +
        Number(previous[0].slice(5, 7)) -
        Number(data.range[0].slice(5, 7));
      period = period.map((day, i) => {
        const index =
          Number(day.slice(0, 4)) * 12 + Number(day.slice(5, 7)) - 1 + offset;
        const year = Math.floor(index / 12),
          month = index % 12;
        const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
        const isEnd =
          i === 1 && new Date(Date.parse(day) + 86400000).getUTCDate() === 1;
        return new Date(
          Date.UTC(
            year,
            month,
            isEnd ? last : Math.min(Number(day.slice(8)), last),
          ),
        )
          .toISOString()
          .slice(0, 10);
      }) as [string, string];
    } else {
      const days = previous
        ? (Date.parse(data.range[0]) - Date.parse(previous[0])) / 86400000
        : (Date.parse(data.range[1]) - Date.parse(data.range[0])) / 86400000 +
          1;
      period = period.map((day) =>
        new Date(Date.parse(day + "T12:00:00Z") - days * 86400000)
          .toISOString()
          .slice(0, 10),
      ) as [string, string];
    }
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
