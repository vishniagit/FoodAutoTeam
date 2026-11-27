import { lazy, Suspense, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { ms1 } from "../../i18n/ms1";
import { date, delta, formatPct, money } from "../../lib/format";
import { Card, EmptyState, Kpi, Segmented, Select, Skeleton } from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { ExportButton } from "../../ui/WorkbookExport";
import { ExplainValue } from "../../explain/ExplainValue";
import { kpiAttention } from "../../explain/screen";
import { providerName } from "./model";
import { ProvisionalDays, provisionalLabel } from "../sales/ProvisionalDays";
import "./pulse.css";

const Chart = lazy(() => import("../../ui/LiveChart"));
const labels = ms1.pulseMetrics;
type Metric = keyof typeof labels;
type Day = components["schemas"]["PulseDay"];
type Week = components["schemas"]["PulseWeek"];
type KpiData = components["schemas"]["PulseKpi"];
type Provider = Day["provider"];
const currency: Metric[] = ["order_amount", "sales_amount", "seller_price", "buyer_price", "ad_spend"];
const financePercentages: Metric[] = ["drr", "spp"];
const percentages: Metric[] = [...financePercentages, "funnel_to_cart", "funnel_to_order"];
const funnelKeys = ["funnel_opens", "funnel_cart", "funnel_orders", "funnel_to_cart", "funnel_to_order"] as const;
const groups = {
  operations: ["orders", "order_amount", "sales", "sales_amount", "buyouts", "returns"],
  commercial: ["seller_price", "buyer_price", "spp", "ad_spend", "ad_orders", "drr"],
  availability: ["stock", "rating", "reviews"],
} satisfies Record<string, Metric[]>;
type Group = keyof typeof groups;
const counts = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const windows = ["14", "28", "90"] as const;
const providers = ["wb", "ozon", "ym"] as const;
const tiles = Object.keys(ms1.pulseKpis) as (keyof typeof ms1.pulseKpis)[];
const charts = [
  { key: "orders", metrics: ["orders", "buyouts", "returns"], unit: ms1.units, finance: false },
  { key: "price", metrics: ["seller_price", "buyer_price"], unit: ms1.rubles, finance: true },
  { key: "stock", metrics: ["stock"], unit: ms1.units, finance: false },
  { key: "ads", metrics: ["ad_spend"], unit: ms1.rubles, finance: true },
] as const;

export function pulseMetrics(group: Group, finance: boolean) {
  return groups[group].filter(key => finance || !currency.includes(key) && !financePercentages.includes(key));
}

function formatted(key: Metric, raw: string | null | undefined) {
  if (raw == null) return <span className="muted" title={ms1.noObservation} aria-label={ms1.noData}>—</span>;
  const value = Number(raw);
  return currency.includes(key) ? money(value) : percentages.includes(key) ? formatPct(value) : counts.format(value);
}

const weekColumns: ColumnDef<Week>[] = [
  { id: "week", header: ms1.week, size: 174, cell: ({ row: { original } }) => `${date(original.since)} – ${date(original.until)}` },
  ...(["views", "opens", "cart", "orders", "to_cart", "to_order"] as const).map((key): ColumnDef<Week> => ({
    id: key,
    header: { views: ms1.views, opens: ms1.opens, cart: ms1.cart, orders: ms1.orderCount, to_cart: ms1.toCart, to_order: ms1.toOrder }[key],
    size: 109,
    meta: { numeric: true },
    cell: ({ row: { original } }) => original[key] == null ? ms1.noData
      : key === "to_cart" || key === "to_order" ? formatPct(Number(original[key])) : counts.format(Number(original[key])),
  })),
];

const number = (raw?: string | null) => raw == null ? null : Number(raw);

function change(tile?: KpiData) {
  const current = number(tile?.value);
  const previous = number(tile?.previous);
  if (current == null || previous == null) return null;
  if (!previous) return current === 0 ? 0 : null;
  return (current - previous) / Math.abs(previous) * 100;
}

function PulseKpis({ data, daily, finance }: { data: Record<string, KpiData>; daily: Day[]; finance: boolean }) {
  const keys = tiles.filter(key => finance || key !== "ad_spend" && key !== "drr");
  const dates = daily.map(row => date(row.day));
  const provisional = daily.some(row => row.provisional);
  return <div className="kpi-grid ms1-pulse-kpis" data-count={keys.length}>
    {keys.map(key => {
      const tile = data[key];
      const value = number(tile?.value);
      const unit = key === "buyout_rate" || key === "drr" ? ms1.pct
        : key === "rating" ? "" : key === "ad_spend" || key === "lost" && finance ? ms1.rubles : ms1.units;
      const amount = key === "orders" && finance ? data.order_amount : undefined;
      const comparison = provisional && (key === "orders" || key === "buyout_rate") ? null : change(tile);
      const moneyChange = provisional ? null : change(amount);
      const hint = amount ? money(number(amount.value)) : tile?.reason ??
        (comparison == null ? ms1.noComparison : ms1.periodComparison);
      const trend = tile?.trend.map(number);
      const attention = kpiAttention(tile?.attention);
      return <Kpi key={key} label={ms1.pulseKpis[key]}
        value={value == null ? (key === "lost" ? ms1.little : ms1.noData) : unit === ms1.pct ? formatPct(value)
          : unit === ms1.rubles ? money(value) : [counts.format(value), unit].filter(Boolean).join("\u00a0")}
        change={comparison} values={trend?.some(value => value != null) ? trend : undefined}
        trendLabels={dates} unit={unit} inverse={key === "lost" || key === "drr" || key === "ad_spend"}
        hint={hint} hintTitle={amount ? [hint, moneyChange == null ? ms1.noComparison
          : `${ms1.periodComparison} ${delta(moneyChange)}`].join(" · ") : undefined} attention={attention}
        attentionIconOnly />;
    })}
  </div>;
}

export default function ProductPulse({ id }: { id: string }) {
  const [window, setWindow] = useState<(typeof windows)[number]>("28");
  const [group, setGroup] = useState<Group>("operations");
  const [provider, setProvider] = useState<Provider>();
  const days = Number(window);
  const query = useQuery({
    queryKey: ["platform", "products", id, "pulse", days],
    queryFn: ({ signal }) => result(api.GET("/v3/products/{sku}/pulse", { signal, params: { path: { sku: id }, query: { days } } })),
  });
  const data = query.data;
  const available = providers.filter(key => data?.daily.some(row => row.provider === key));
  const hasEvidence = (key: Provider) => data?.daily.some(row => row.provider === key &&
    Object.values(row.metrics).some(value => value != null))
    || Object.values(data?.kpis?.[key] ?? {}).some(tile => tile.value != null)
    || key === "wb" && !!data?.weeks.length;
  const selectedProvider = provider ?? available.find(hasEvidence) ?? available[0];
  const daily = data?.daily.filter(row => row.provider === selectedProvider) ?? [];
  const finance = !!data?.finance_visible;
  const metrics = pulseMetrics(group, finance);
  const evidence = !!selectedProvider && hasEvidence(selectedProvider);
  // Stock-outs are already visible on the stock chart; marking every such day buried the price and promo events.
  const annotations = daily.flatMap(row => {
    const events = row.events.filter(key => key !== "stockout");
    return events.length ? [{ day: row.day, label: events.map(key => ms1.event[key]).join(" · ") }] : [];
  });
  const columns: ColumnDef<Day>[] = [
    { id: "day", header: ms1.date, size: 145, cell: ({ row }) => <>{date(row.original.day)}
      {row.original.provisional && <div className="muted">{provisionalLabel}</div>}</> },
    ...metrics.map((key): ColumnDef<Day> => ({
      id: key,
      header: labels[key],
      size: 127,
      meta: { numeric: true },
      cell: ({ row }) => <ExplainValue attention={row.original.attention[key]}>{formatted(key, row.original.metrics[key])}</ExplainValue>,
    })),
    { id: "events", header: ms1.events, size: 170, cell: ({ row }) => row.original.events.map(key => ms1.event[key]).join(" · ") || "—" },
  ];
  return (
    <div className="stack ms1-pulse">
      <div className="ms1-pulse-filters">
        <Segmented label={ms1.days} value={window} onChange={setWindow}
          items={windows.map(value => ({ value, label: ms1.dayWindow(Number(value)) }))} />
        {selectedProvider && <Select label={ms1.provider} value={selectedProvider} onChange={value => setProvider(value as Provider)}
          options={available.map(value => ({ value, label: providerName(value) }))} />}
      </div>
      <QueryState query={query} />
      {data && !evidence && <EmptyState title={ms1.noData} reason={available.length > 1 ? ms1.pulseEmptyProvider
        : available.length ? ms1.pulseEmptySingle : data.reason ?? ms1.noObservation} />}
      {data && selectedProvider && evidence && <>
        <ProvisionalDays points={daily} />
        <PulseKpis data={data.kpis?.[selectedProvider] ?? {}} daily={daily} finance={finance} />
        <div className="ms1-pulse-charts">
          {charts.filter(chart => finance || !chart.finance).map(chart => {
            const title = ms1.pulseCharts[chart.key];
            const series = chart.metrics.map(id => ({
              id, label: ms1.pulseSeries[id], values: daily.map(row => number(row.metrics[id])),
            }));
            return <Card key={chart.key} title={title}>
              <Suspense fallback={<Skeleton rows={4} />}>
                <Chart id={`products.pulse.${chart.key}`} label={title} heading={title}
                  labels={daily.map(row => date(row.day))} dates={daily.map(row => row.day)} pointIds={daily.map(row => row.day)}
                  values={series[0].values} series={series} type="line" unit={chart.unit} aggregation="none"
                  annotations={annotations} pointAttention={point => daily.find(row => row.day === point.pointId)?.attention[point.seriesId]}
                  reason={ms1.noObservation} />
              </Suspense>
            </Card>;
          })}
        </div>
        {selectedProvider === "wb" && <Card title={ms1.weekly}>
          {data.weeks.length ? <DataTable data={data.weeks} columns={weekColumns} caption={ms1.weekly} defaultWrap={2} />
            : <EmptyState title={ms1.noData} reason={ms1.weeklyHint} />}
        </Card>}
        {selectedProvider === "wb" && <Card title={ms1.dailyFunnel}>
          {daily.some(row => row.metrics.funnel_orders != null) ?
            <DataTable caption={ms1.dailyFunnel} data={daily.filter(row => row.metrics.funnel_orders != null)} columns={[
              columns[0], ...funnelKeys.map((key): ColumnDef<Day> => ({
                id: key, header: labels[key], size: 144, meta: { numeric: true },
                cell: ({ row }) => formatted(key, row.original.metrics[key]),
              })),
            ]} /> : <EmptyState title={ms1.noData} reason={ms1.dailyFunnelHint} />}
        </Card>}
        <Card title={ms1.daily} aside={
          <ExportButton disabled={!daily.length} run={() => result(api.POST("/v3/products/{sku}/pulse/export",
            { params: { path: { sku: id }, query: { days } } }))} />
        }>
          <div className="ms1-pulse-table-filter">
            <Select label={ms1.metricGroup} value={group} onChange={value => setGroup(value as Group)}
              options={(Object.keys(groups) as Group[]).map(value => ({ value, label: ms1[value] }))} />
          </div>
          <DataTable key={group} data={daily} columns={columns} caption={ms1.daily} defaultWrap={2} />
        </Card>
      </>}
    </div>
  );
}
