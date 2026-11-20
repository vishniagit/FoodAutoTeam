import type { components } from "../api/schema";
import { charts as t } from "../i18n/charts";
export type ChartSettings = Required<components["schemas"]["ChartPreferences"]>;
export type ChartView = ChartSettings["view"];
export type ChartSeries = {
  id: string;
  label: string;
  values: (number | null)[];
  previousValues?: (number | null)[];
  color?: string;
};
export type ChartDataset = {
  period?: [string, string];
  previousPeriod?: [string, string];
  previousLabel?: string;
  grain?: "day" | "week" | "month";
  ranked?: boolean;
  labels: string[];
  series: ChartSeries[];
  unit: string;
  dates?: string[];
  categoryIds?: string[];
  pointIds?: string[];
  aggregation?: "sum" | "last" | "average" | "none";
  waterfallUnit?: "source";
  partial?: boolean;
  reason?: string;
};
export const defaults: ChartSettings = {
  view: "line",
  metric: "",
  period: "loaded",
  compare: "none",
  compare_by: "total",
  grain: "day",
  hidden: [],
  breakdown: "original",
  mode: "absolute",
  zero: true,
  top: 5,
};
export const number = (v: number | null | undefined) =>
  v == null || !Number.isFinite(v)
    ? t.missing
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(v);
export const finite = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;
export function isoDate(label: string): string | null {
  let iso = label;
  if (/^\d{2}\.\d{2}\.\d{4}$/.test(label))
    iso = label.split(".").reverse().join("-");
  if (/^\d{4}-\d{2}$/.test(label)) iso += "-01";
  if (/^\d{2}\.\d{4}$/.test(label))
    iso = label.slice(3) + "-" + label.slice(0, 2) + "-01";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
  const d = new Date(iso + "T12:00:00Z");
  return Number.isFinite(d.valueOf()) && d.toISOString().slice(0, 10) === iso
    ? iso
    : null;
}
const dayMs = 86400000;
export function datasetGrain(data: ChartDataset): "day" | "week" | "month" {
  return (
    data.grain ??
    (data.labels.length > 0 &&
    data.labels.every((v) => /^(?:\d{2}\.\d{4}|\d{4}-\d{2})$/.test(v))
      ? "month"
      : "day")
  );
}
const shift = (day: string, amount: number) =>
  new Date(Date.parse(day + "T12:00:00Z") + amount * dayMs)
    .toISOString()
    .slice(0, 10);
export function dateRange(period: string, latest: string): [string, string] {
  if (period.includes(":")) return period.split(":") as [string, string];
  if (/^\d{4}-\d{2}$/.test(period))
    return [
      period + "-01",
      new Date(
        Date.UTC(Number(period.slice(0, 4)), Number(period.slice(5, 7)), 0),
      )
        .toISOString()
        .slice(0, 10),
    ];
  return [shift(latest, -(Number.parseInt(period) || 30) + 1), latest];
}
export function aggregate(
  values: (number | null)[],
  method: ChartDataset["aggregation"] = "sum",
): number | null {
  if (!values.length) return null;
  if (values.length === 1) return finite(values[0]);
  if (method === "none") return null;
  if (method === "last") return finite(values.at(-1));
  if (values.some((v) => v === null)) return null;
  const sum = values.reduce<number>((total, v) => total + v!, 0);
  return method === "average" ? sum / values.length : sum;
}
export function unitDetail(unit: string) {
  if (/тыс/.test(unit) && /₽|руб/.test(unit)) return { scale: 1000, unit: "₽" };
  if (/млн/.test(unit) && /₽|руб/.test(unit)) return { scale: 1e6, unit: "₽" };
  return { scale: 1, unit: /₽|руб/.test(unit) ? "₽" : unit };
}
export function stableChartId(path: string, label: string) {
  let hash = 2166136261;
  for (const ch of path + ":" + label)
    hash = Math.imul(hash ^ ch.charCodeAt(0), 16777619);
  return "chart." + (hash >>> 0).toString(36);
}
export const marketplace = (id: string) => id.replace(/:previous$/, "");
export const marker = (id: string) =>
  ({ wb: "●", ozon: "■", ym: "▲" })[marketplace(id)] ?? "◆";
export const symbol = (id: string) =>
  ({ wb: "circle", ozon: "rect", ym: "triangle" })[marketplace(id)] ??
  "diamond";
export function availableViews(
  data: ChartDataset,
  waterfall = false,
): ChartView[] {
  const time =
    (data.dates ?? data.labels).length > 0 &&
    (data.dates ?? data.labels).every((v) => !!isoDate(v));
  const positive = data.series.every((s) =>
    s.values.every((v) => v === null || v >= 0),
  );
  return [
    ...(waterfall ? ["waterfall" as const] : []),
    ...(time && data.labels.length > 1 && !waterfall
      ? ["line" as const, "area" as const]
      : []),
    "bar",
    ...((data.series.length > 1 ||
      (!time && data.labels.length > 1 && data.labels.length <= 5)) &&
    positive &&
    !waterfall &&
    data.aggregation !== "none"
      ? [
          ...(data.series.length > 1 ? ["stacked" as const] : []),
          "percent" as const,
        ]
      : []),
    "table",
  ];
}
function bucket(date: string, grain: ChartSettings["grain"]) {
  if (grain === "month") return date.slice(0, 7);
  if (grain === "week")
    return shift(date, -(new Date(date + "T12:00:00Z").getUTCDay() + 6) % 7);
  return date;
}
export function prepareChart(
  data: ChartDataset,
  settings: ChartSettings,
  waterfall = false,
) {
  const dates = (data.dates ?? data.labels).map(isoDate),
    time = !!dates.length && dates.every(Boolean);
  const ordered = dates.filter((v): v is string => !!v).sort();
  const bounds = time
    ? (data.period ??
      ([
        ordered[0],
        datasetGrain(data) === "week"
          ? shift(ordered.at(-1)!, 6)
          : datasetGrain(data) === "month"
            ? new Date(
                Date.UTC(
                  Number(ordered.at(-1)!.slice(0, 4)),
                  Number(ordered.at(-1)!.slice(5, 7)),
                  0,
                ),
              )
                .toISOString()
                .slice(0, 10)
            : ordered.at(-1)!,
      ] as [string, string]))
    : null;
  const range =
    bounds && settings.period !== "loaded"
      ? dateRange(settings.period, bounds[1])
      : (data.period ?? bounds);
  const selected = data.labels
    .map((_, i) => i)
    .filter(
      (i) =>
        (!time ||
          !range ||
          (dates[i]! <= range[1] &&
            (datasetGrain(data) === "week"
              ? shift(dates[i]!, 6)
              : datasetGrain(data) === "month"
                ? new Date(
                    Date.UTC(
                      Number(dates[i]!.slice(0, 4)),
                      Number(dates[i]!.slice(5, 7)),
                      0,
                    ),
                  )
                    .toISOString()
                    .slice(0, 10)
                : dates[i]!) >= range[0])) &&
        (!data.categoryIds || !settings.hidden.includes(data.categoryIds[i])),
    );
  // Snapshot sources may arrive newest first; "last" means latest by date.
  if (time) selected.sort((a, b) => dates[a]!.localeCompare(dates[b]!));
  const keys = new Map<string, number[]>();
  for (const i of selected) {
    const key = time ? bucket(dates[i]!, settings.grain) : String(i);
    keys.set(key, [...(keys.get(key) ?? []), i]);
  }
  // A day omitted by the source is a gap, not a straight line or zero sales.
  if (
    time &&
    bounds &&
    range &&
    (Date.parse(range[1]) - Date.parse(range[0])) / dayMs < 366
  ) {
    const present = new Set(selected.map((i) => dates[i]));
    const grain = datasetGrain(data);
    let day = range[0] < bounds[0] ? bounds[0] : range[0];
    const end = range[1] > bounds[1] ? bounds[1] : range[1];
    while (day <= end) {
      if (
        !present.has(day) &&
        ![...present].some(
          (d) => d && bucket(d, grain) === bucket(day, grain),
        ) &&
        !(
          data.aggregation === "last" &&
          settings.grain !== grain &&
          keys.has(bucket(day, settings.grain))
        )
      ) {
        const key = bucket(day, settings.grain);
        keys.set(key, [...(keys.get(key) ?? []), -1]);
      }
      day =
        grain === "month"
          ? new Date(
              Date.UTC(Number(day.slice(0, 4)), Number(day.slice(5, 7)), 1),
            )
              .toISOString()
              .slice(0, 10)
          : shift(day, grain === "week" ? 7 : 1);
    }
  }
  const entries = [...keys.entries()];
  if (time) entries.sort(([a], [b]) => a.localeCompare(b));
  let labels = entries.map(([key, indices]) =>
    time
      ? key.length === 7
        ? key.slice(5) + "." + key.slice(0, 4)
        : key.split("-").reverse().join(".")
      : data.labels[indices[0]],
  );
  let categoryIds = data.categoryIds
    ? entries.map(([, indices]) => data.categoryIds![indices[0]])
    : undefined;
  let pointIds: (string | undefined)[] = entries.map(
    ([, indices]) => data.pointIds?.[indices[0]],
  );
  let periods = entries.map(([key]) => {
    if (!time || !range) return null;
    const since = key.length === 7 ? key + "-01" : key;
    const until =
      settings.grain === "month"
        ? new Date(
            Date.UTC(Number(since.slice(0, 4)), Number(since.slice(5, 7)), 0),
          )
            .toISOString()
            .slice(0, 10)
        : shift(since, settings.grain === "week" ? 6 : 0);
    const sourceGrain = datasetGrain(data);
    const coverageUntil =
      settings.period !== "loaded" || sourceGrain === "day"
        ? range[1]
        : sourceGrain === "week"
          ? shift(range[1], 6)
          : new Date(
              Date.UTC(
                Number(range[1].slice(0, 4)),
                Number(range[1].slice(5, 7)),
                0,
              ),
            )
              .toISOString()
              .slice(0, 10);
    return [
      since < range[0] ? range[0] : since,
      until > coverageUntil ? coverageUntil : until,
    ] as [string, string];
  });
  const coverage = periods.map((period, i) => {
    if (!period) return null;
    const key = entries[i][0];
    const start = key.length === 7 ? key + "-01" : key;
    const expected =
      settings.grain === "month"
        ? new Date(
            Date.UTC(Number(start.slice(0, 4)), Number(start.slice(5, 7)), 0),
          ).getUTCDate()
        : settings.grain === "week"
          ? 7
          : 1;
    const days =
      Math.round((Date.parse(period[1]) - Date.parse(period[0])) / dayMs) + 1;
    return days < expected ? { days, expected } : null;
  });
  const method = data.aggregation ?? "sum";
  const dayCount = range
    ? Math.round((Date.parse(range[1]) - Date.parse(range[0])) / dayMs) + 1
    : 0;
  const indexByDate = new Map(dates.map((date, i) => [date, i]));
  const previous = (s: ChartSeries, index: number) => {
    if (index < 0) return null;
    if (s.previousValues) return finite(s.previousValues[index]);
    if (!time || !range) return null;
    const previousIndex = indexByDate.get(shift(dates[index]!, -dayCount));
    return previousIndex === undefined ? null : finite(s.values[previousIndex]);
  };
  let series = data.series
    .filter((s) => !settings.hidden.includes(s.id))
    .map((s) => ({
      ...s,
      values: entries.map(([, indices]) =>
        aggregate(
          indices.map((i) => finite(s.values[i])),
          method,
        ),
      ),
      previousValues: entries.map(([, indices]) =>
        aggregate(
          indices.map((i) => previous(s, i)),
          method,
        ),
      ),
    }));
  const comparing =
    settings.compare === "previous" || settings.mode === "change";
  const missingPrevious =
    comparing && series.some((s) => s.previousValues.some((v) => v === null));
  if (settings.mode === "change")
    series = series.map((s) => ({
      ...s,
      values: s.values.map((v, i) =>
        v === null || s.previousValues[i] === null || s.previousValues[i] === 0
          ? null
          : ((v - s.previousValues[i]!) / Math.abs(s.previousValues[i]!)) * 100,
      ),
    }));
  if (
    !time &&
    !waterfall &&
    (settings.breakdown === "top" ||
      settings.breakdown === "products" ||
      data.ranked ||
      (settings.view !== "table" && labels.length > 12 && method === "sum")) &&
    labels.length > 0
  ) {
    const ranked = labels
      .map((_, i) => i)
      .sort((a, b) =>
        series.reduce(
          (n, s) => n + Math.abs(s.values[b] ?? 0) - Math.abs(s.values[a] ?? 0),
          0,
        ),
      );
    const top = ranked.slice(0, settings.top),
      rest = ranked.slice(settings.top);
    labels = [...top.map((i) => labels[i]), ...(rest.length ? [t.other] : [])];
    pointIds = [
      ...top.map((i) => pointIds[i]),
      ...(rest.length ? [undefined] : []),
    ];
    periods = [...top.map((i) => periods[i]), ...(rest.length ? [null] : [])];
    categoryIds = categoryIds
      ? [...top.map((i) => categoryIds![i]), ...(rest.length ? ["other"] : [])]
      : undefined;
    series = series.map((s) => ({
      ...s,
      values: [
        ...top.map((i) => s.values[i]),
        ...(rest.length
          ? [
              aggregate(
                rest.map((i) => s.values[i]),
                method,
              ),
            ]
          : []),
      ],
      previousValues: [
        ...top.map((i) => s.previousValues[i]),
        ...(rest.length
          ? [
              aggregate(
                rest.map((i) => s.previousValues[i]),
                method,
              ),
            ]
          : []),
      ],
    }));
  }
  const share = settings.mode === "share" || settings.view === "percent";
  if (share) {
    const denominators =
      series.length === 1
        ? labels.map(() => aggregate(series[0].values))
        : labels.map((_, i) => aggregate(series.map((s) => s.values[i])));
    series = series.map((s) => ({
      ...s,
      values: s.values.map((v, i) =>
        v === null || !denominators[i] || denominators[i]! < 0 || v < 0
          ? null
          : (v / denominators[i]!) * 100,
      ),
    }));
  }
  if (
    settings.compare === "previous" &&
    settings.mode === "absolute" &&
    !share &&
    !waterfall
  ) {
    // Like with like: the total against the previous total, or each
    // marketplace against its own previous period. A single series (one
    // marketplace selected) is compared with itself.
    const across = method === "average" ? "average" : "sum";
    const previousLabel = " · " + (data.previousLabel ?? t.previous);
    if (series.length === 1 || settings.compare_by === "series")
      series = [
        ...series,
        ...series.map((s) => ({
          ...s,
          id: s.id + ":previous",
          label: s.label + previousLabel,
          values: s.previousValues,
        })),
      ];
    else if (series.length > 1) {
      const total = {
        id: "total",
        label: t.comparisonTotal,
        values: labels.map((_, i) =>
          aggregate(
            series.map((s) => s.values[i] ?? null),
            across,
          ),
        ),
        previousValues: labels.map((_, i) =>
          aggregate(
            series.map((s) => s.previousValues[i] ?? null),
            across,
          ),
        ),
      };
      series = [
        total,
        {
          ...total,
          id: "total:previous",
          label: total.label + previousLabel,
          values: total.previousValues,
        },
      ];
    }
  }
  const detail = unitDetail(data.unit);
  const scaleWaterfall = waterfall && detail.unit === "₽" && data.waterfallUnit !== "source";
  const details = series.map((s) => ({
    ...s,
    values: s.values.map((v) => {
      if (v === null) return null;
      const value =
        v * (share || settings.mode === "change" ? 1 : detail.scale);
      return detail.unit === "₽" && !share && settings.mode !== "change"
        ? Number(value.toFixed(2))
        : value;
    }),
  }));
  const incomplete =
    !!data.partial ||
    series
      .filter((s) => !s.id.endsWith(":previous"))
      .some((s) => s.values.some((v) => v === null));
  const summarySeries = details.filter((s) => !s.id.endsWith(":previous"));
  const valuesForTotal =
    waterfall || method === "last"
      ? summarySeries.map((s) => s.values.at(-1) ?? null)
      : summarySeries.flatMap((s) => s.values);
  const total =
    data.partial ||
    (bounds && range && (range[0] < bounds[0] || range[1] > bounds[1])) ||
    share ||
    settings.mode === "change" ||
    method === "none"
      ? null
      : aggregate(valuesForTotal, method === "last" ? "sum" : method);
  return {
    labels,
    series:
      scaleWaterfall
        ? series.map((s) => ({
            ...s,
            values: s.values.map((v) =>
              v === null ? null : (v * detail.scale) / 1e6,
            ),
          }))
        : series,
    details,
    coverage,
    previousPeriod: data.previousPeriod,
    pointIds,
    periods,
    categoryIds,
    unit:
      share || settings.mode === "change"
        ? "%"
        : scaleWaterfall
          ? t.million
          : data.unit,
    detailUnit: share || settings.mode === "change" ? "%" : detail.unit,
    total,
    knownTotal:
      total ??
      (share || settings.mode === "change" || method === "none"
        ? null
        : aggregate(
            (waterfall || method === "last"
              ? valuesForTotal
              : data.series
                  .filter((s) => !settings.hidden.includes(s.id))
                  .flatMap((s) =>
                    selected.map((i) => {
                      const v = finite(s.values[i]);
                      return v === null ? null : v * detail.scale;
                    }),
                  )
            ).filter((v): v is number => v !== null),
            method === "last" ? "sum" : method,
          )),
    incomplete,
    missingPrevious,
    bounds,
    range,
    time,
    outside:
      !!bounds && !!range && (range[0] < bounds[0] || range[1] > bounds[1]),
    noSeries: series.length === 0,
    method,
  };
}
export type PreparedChart = ReturnType<typeof prepareChart>;
/** Period shares use the same range and enabled identities as the plotted data. */
export function chartShares(
  data: ChartDataset,
  settings: ChartSettings,
  waterfall = false,
): Record<string, number> {
  if (
    waterfall ||
    settings.mode === "change" ||
    data.aggregation === "none" ||
    data.aggregation === "average"
  )
    return {};
  const raw = prepareChart(
    data,
    {
      ...settings,
      mode: "absolute",
      compare: "none",
      view: settings.view === "percent" ? "stacked" : settings.view,
    },
    waterfall,
  );
  if (
    raw.total === null ||
    raw.total <= 0 ||
    raw.incomplete ||
    raw.details.some((s) => s.values.some((v) => v !== null && v < 0))
  )
    return {};
  if (raw.categoryIds) {
    return Object.fromEntries(
      [...new Set(raw.categoryIds)].map((id) => [
        id,
        (raw.details.reduce(
          (n, s) =>
            n +
            s.values.reduce<number>(
              (sum, value, i) =>
                sum + (raw.categoryIds![i] === id ? (value ?? 0) : 0),
              0,
            ),
          0,
        ) /
          raw.total!) *
          100,
      ]),
    );
  }
  return Object.fromEntries(
    raw.details.map((s) => [
      s.id,
      ((aggregate(s.values, data.aggregation) ?? 0) / raw.total!) * 100,
    ]),
  );
}
// CSV and the hover/table layer share this exact matrix, including nulls.
export function exportRows(data: PreparedChart) {
  return data.labels.map(
    (label, i) =>
      [
        data.time ? (isoDate(label) ?? label) : label,
        ...data.details.map((s) => s.values[i]),
      ] as (string | number | null)[],
  );
}
export function csv(data: PreparedChart) {
  const cell = (v: string | number | null) => {
    const text =
      v === null
        ? t.missing
        : typeof v === "number"
          ? String(v).replace(".", ",")
          : /^[=+\-@\t\r]/.test(v)
            ? "'" + v
            : v;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  return (
    "\uFEFF" +
    [
      [t.date, ...data.details.map((s) => s.label + " · " + data.detailUnit)],
      ...exportRows(data),
    ]
      .map((row) => row.map(cell).join(";"))
      .join("\r\n")
  );
}
