import type { Day, Measure } from "./model";

export type Targets = Record<string, number>;
type Metric = "revenue" | "units";
type Point = Day["sales"]["daily"][number];
type Value = number | null;

// Sales API carries decimals. Sum time series in minor units, never sum
// channels to substitute for a missing server total with another source. Partial sums stay explicitly marked.
function value(m: Measure | undefined, metric: Metric): Value {
  const input = m?.complete ? m.value : m?.known_value;
  if (!input?.trim()) return null;
  const raw = Number(input);
  const scaled = Math.round(raw * (metric === "units" ? 1 : 100));
  return Number.isSafeInteger(scaled) ? scaled : null;
}
function total(values: Value[]): Value {
  if (!values.length || values.includes(null)) return null;
  const n = values.reduce<number>((sum, v) => sum + (v ?? 0), 0);
  return Number.isSafeInteger(n) ? n : null;
}

export function running(values: Value[]) {
  return values.map((_, i) => total(values.slice(0, i + 1)));
}

export function pulse(
  day: Day,
  days: number,
  metric: Metric,
  filter: string,
  targets: Targets | null,
) {
  const { sales } = day;
  const last = Date.parse(sales.period.until);
  const dates = Array.from({ length: days * 2 }, (_, i) =>
    new Date(last - (days * 2 - 1 - i) * 86400000).toISOString().slice(0, 10),
  );
  const labels = dates.slice(days);
  const full = sales.period.since === labels[0];
  const series = (data: Point[]) => {
    const index = new Map(data.map((point) => [point.day, point]));
    const points = labels.map((d) => index.get(d));
    const actual = points.map((p) => value(p?.metrics[metric], metric));
    const before = dates
      .slice(0, days)
      .map(
        (d, i) =>
          index.get(d)?.metrics[metric] ??
          (full ? points[i]?.previous_metrics?.[metric] : undefined),
      );
    const previous = before.map((m) => value(m, metric));
    return {
      actual,
      previous,
      partial: points.some((p) => !p?.metrics[metric]?.complete),
      pastPartial: before.some((m) => !m?.complete),
      provisional: points.some((p) => p?.provisional),
    };
  };
  const make = (
    data: Point[],
    summary: Day["sales"] | Day["sales"]["providers"][number],
  ) => {
    const s = series(data);
    return {
      ...s,
      partial: full ? !summary.current[metric]?.complete : s.partial,
      pastPartial: full ? !summary.previous?.[metric]?.complete : s.pastPartial,
      amount: full ? value(summary.current[metric], metric) : total(s.actual),
      before: full
        ? value(summary.previous?.[metric], metric)
        : total(s.previous),
    };
  };
  const channels = sales.providers.map((summary) => ({
    provider: summary.provider,
    ...make(
      sales.daily.filter((p) => p.provider === summary.provider),
      summary,
    ),
  }));
  const shown = channels.filter(
    (s) => filter === "all" || filter === s.provider,
  );
  const overall =
    shown.find((s) => s.provider === filter) ??
    make(day.revenue_60d_total ?? [], sales);
  const reference = targets
    ? total(shown.map((s) => targets[s.provider] ?? null))
    : overall.before;
  const diff = (a: Value, b: Value) =>
    a === null || b === null ? null : a - b;
  const rows = shown.map((row) => {
    const ref = targets ? (targets[row.provider] ?? null) : row.before;
    return { ...row, ref, delta: diff(row.amount, ref) };
  });
  const cumulative =
    overall.amount !== null && total(overall.actual) === overall.amount;
  const actual = cumulative ? running(overall.actual) : overall.actual;
  const comparison =
    targets && reference !== null
      ? labels.map((_, i) =>
          Math.round((reference * (cumulative ? i + 1 : 1)) / days),
        )
      : cumulative
        ? running(overall.previous)
        : overall.previous;
  return {
    labels,
    rows,
    reference,
    actual,
    comparison,
    cumulative,
    partial:
      overall.partial ||
      (!targets && overall.pastPartial) ||
      shown.some((row) => row.partial || (!targets && row.pastPartial)),
    provisional: overall.provisional || shown.some((row) => row.provisional),
    amount: overall.amount,
    delta: diff(overall.amount, reference),
    start: labels[0],
    end: labels.at(-1)!,
  };
}
