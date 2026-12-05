import { calculationValues, useCalculationSettings } from "../settings/calculation-model";
import { pointChange } from "./MarketplaceSummary";
import { ParameterLink } from "../settings/ParameterLink";
import { SalesGaps, missingDates } from "./DataQuality";
import { Term } from "../../help/Term";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { kpiAttention } from "../../explain/screen";
import { ExplainValue } from "../../explain/ExplainValue";
import { useExplain } from "../../explain/context";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { Campaigns, useAdsDetail } from "./AdsDetail";
import { adChange, showMoney, showNumber, showPercent } from "../ads-search/model";
import type { components } from "../../api/schema";
import { a7, analysisPlain, analysisCopy } from "../insights/analyses-copy";
import { Seasonality, Buyouts } from "./A7Analytics";
import "../insights/analyses.css";
import { chartDestination } from "../../experience/chart-destination";
import { DrillLink, useDrillDown, useScreenState } from "../../experience/Navigation";
import { u22 } from "../../i18n/u22";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Card, Kpi, Badge, EmptyState, Button, Segmented } from "../../ui/primitives";
import { ProvisionalDays, provisionalLabel } from "./ProvisionalDays";
import { DataTable } from "../../ui/data";
import { date } from "../../lib/format";
import { sales as t } from "./copy";
import { numeric, providerName, breakdownSeries, seriesFor, type Filters } from "./model";
import { Value, Missing } from "./shared";
import Chart from "./Chart";
import { useOverview, useTrends } from "./queries";
import { charts as chartCopy } from "../../i18n/charts";
import { Movers, type SelectProduct } from "./Sales";
export function Trends({
  filters,
  select,
}: {
  filters: Filters;
  select: SelectProduct;
}) {
  const drill = useDrillDown();
  const explain = useExplain();
  const query = useTrends(filters),
    data = query.data;
  const daily = useOverview(filters).data?.daily;
  const timeline = daily ? seriesFor(daily) : undefined;
  return (
    <ScreenLayout page="sales:trends" className="stack dashboard-gap">
      <QueryState query={query} />
      {data && (
        <>
          <p className="muted">{t.trendsPeriod(
            Math.round((Date.parse(data.period.until) - Date.parse(data.period.since)) / 86_400_000) + 1,
          )} <ParameterLink parameter="trends.analytics_days" text={t.changeTrendPeriod} label={t.changeTrendPeriod} /></p>
          {!!daily?.length && timeline && <ScreenBlock id="daily" title={t.daily}>
            <Card title={t.daily}>
              <ProvisionalDays points={daily} />
              <SalesGaps days={missingDates(timeline.labels, timeline.series)} />
              <Chart id="sales.trends.daily" label={t.daily} labels={timeline.labels.map(date)}
                pointIds={timeline.labels} values={timeline.series[0]?.values ?? []} series={timeline.series}
                type="line" aggregation="none" unit={t.rubles} />
            </Card>
          </ScreenBlock>}
          {(["weekly", "monthly", "categories"] as const).map((key) => {
            const dim =
              key === "weekly"
                ? "week"
                : key === "monthly"
                  ? "month"
                  : "category";
            const rows = data[key] ?? [];
            const chart = breakdownSeries(rows, dim);
            const signals = new Map(rows.map((row) => [
              `${row.dimensions[dim] ?? t.noData}:${row.dimensions.provider}`,
              row.metrics.revenue?.attention,
            ]));
            return (
              <ScreenBlock
                id={`details-${String(key).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
                key={key}
                title={blockTitle(t[key], layoutCopy.details)}
              >
                <Card key={key} title={t[key]}>
                {rows.some(row => row.provisional) && <p className="muted">{provisionalLabel} · {Array.from(new Set(
                  rows.filter(row => row.provisional).map(row => {
                    const label = row.dimensions[dim];
                    return `${label && dim !== "category" ? `${date(label)} · ` : ""}${providerName(row.dimensions.provider ?? "all")}`;
                  }),
                )).join(", ")}</p>}
                <Chart
                  ranked={key === "categories"}
                  id={`sales.trends.${key}`}
                  comparison={filters.compare}
                  period={[data.period.since, data.period.until]}
                  previousPeriod={
                    data.previous_period
                      ? [
                            data.previous_period.since,
                            data.previous_period.until,
                          ]
                        : undefined
                  }
                  pointIds={chart.labels}
                  pointAttention={(point) => {
                    if (!point.pointId || !point.provider || (dim !== "category" && point.grain !== dim)) return;
                    return signals.get(`${point.pointId}:${point.provider}`);
                  }}
                  onPointClick={(point) => {
                    if (!explain) {
                      drill(chartDestination("/products", point, [data.period.since, data.period.until], filters.provider));
                      return;
                    }
                    const provider = point.provider ?? filters.provider;
                    const category = dim === "category" ? point.pointId : undefined;
                    const period = point.period && !category
                      ? { since: point.period[0], until: point.period[1] } : fixedPeriod(data.period);
                    explain({
                      source: "sales_summary", metric: point.metric ?? "revenue", period,
                      compare: filters.compare === "none" ? null : filters.compare,
                      filters: { filters: { ...(provider && provider !== "all" ? { provider: [provider] } : {}) },
                        selection: category ? { category } : undefined },
                    });
                  }}
                  grain={
                    key === "weekly"
                      ? "week"
                      : key === "monthly"
                        ? "month"
                        : "day"
                  }
                  label={t[key]}
                  labels={chart.labels.map((l) =>
                    dim === "category" ? l : date(l),
                  )}
                  values={chart.series[0]?.values ?? []}
                  series={chart.series}
                  type={key === "categories" ? "bar" : "line"}
                  unit={t.rubles}
                />
                {key === "categories" && (
                  <div className="p23-inline-actions">
                    {(data.categories ?? []).map((row, i) => (
                      <DrillLink
                        key={i}
                        href={`/products?category=${encodeURIComponent(row.dimensions.category ?? "")}&provider=${filters.provider}&period=${data.period.since}:${data.period.until}`}
                        title={row.dimensions.category ?? t.noData}
                      />
                    ))}
                  </div>
                )}
              </Card>
              </ScreenBlock>
            );
          })}
          <ScreenBlock id="seasonality" title={a7.index}><Seasonality filters={filters} /></ScreenBlock>
          <ScreenBlock
            id="details-1"
            title={blockTitle(t.movers, layoutCopy.details)}
          >
            <Card title={t.movers}>
            {data.provisional && <p className="muted">{t.provisionalTrends}</p>}
            <Movers data={data} select={select} filters={filters} />
          </Card>
          </ScreenBlock>
        </>
      )}
    </ScreenLayout>
  );
}
export function ABC({ filters }: { filters: Filters; select: SelectProduct }) {
  const query = useQuery({
    queryKey: ["platform", "sales", "abc", filters],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/sales/abc", { params: { query: filters }, signal })),
    staleTime: 60_000,
  });
  const data = query.data;
  const [cell, setCell] = useState("");
  const parameters = calculationValues(useCalculationSettings().data);
  const weeks = parameters["abc.xyz_weeks"];
  const x = parameters["abc.x_pct"], y = parameters["abc.y_pct"];
  const percent = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
  const attention = useAttentionFilter((data?.items ?? []).filter(
    (r) => !cell || `${r.abc}${r.xyz}` === cell,
  ), (row) => !!row.attention);
  const items = attention.rows;
  const show = useExplain();
  const explain = (metric: string, sku: string): ExplainRequest | undefined => data ? ({
    source: "sales_analysis", metric, period: data.period,
    filters: { view: "abc", provider: filters.provider, sku },
  }) : undefined;
  return (
    <ScreenLayout page="sales:abc" className="stack dashboard-gap">
      <QueryState query={query} />
      {data && (
        <>
          <ScreenBlock
            id="details"
            title={blockTitle(a7.matrix, layoutCopy.details)}
          >
            <Card title={a7.matrix}>
            <p className="muted"><Term id="classes" />. {analysisPlain.abc.why} {a7.xyzReason} {
              typeof weeks === "number" && x != null && y != null ? a7.xyzLimits(weeks, percent.format(Number(x)), percent.format(Number(y))) : null
            }</p>
            <div className="analysis-matrix">
                {(data.xyz_matrix ?? []).map((c) => (
                  <button
                    key={`${c.abc}${c.xyz}`} aria-pressed={cell === `${c.abc}${c.xyz}`}
                    onClick={() =>
                      setCell(
                        cell === `${c.abc}${c.xyz}` ? "" : `${c.abc}${c.xyz}`,
                      )
                    }
                  >
                    {c.abc}
                    {c.xyz} · {c.count} {a7.matrixProducts} · <Value value={{ value: c.share, complete: c.share != null }} interactive={false} percent /> {a7.matrixRevenue}
                  </button>
                ))}
              </div>
              {cell && (
                <Button onClick={() => setCell("")}>{a7.allProducts}</Button>
              )}
            </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-1"
            title={blockTitle(t.revenueClass, layoutCopy.details)}
          >
            <Card title={t.revenueClass}>
            <AttentionFilter {...attention.controls} />
            {items.some(row => numeric(row.revenue) !== null) ? <Chart
              id="sales.abc"
              period={[data.period.since, data.period.until]}
              label={t.revenueClass}
              type="bar"
              labels={items.map((r) => r.name)}
              values={items.map((r) => numeric(r.revenue))}
              pointIds={items.map((r) => r.id)}
              pointAttention={(point) => items.find((r) => r.id === point.pointId)?.attention}
              onPointClick={(point) => {
                const request = point.pointId && explain("revenue", point.pointId);
                if (request) show?.(request);
              }}
              unit={t.rubles}
            /> : <SalesGaps details={t.abcGaps} />}
            <DataTable
                defaultVisible={(ids) => ids.slice(0, 7)} tableId="sales.abc"
              caption={t.revenueClass}
              data={items}
              wide
              columns={[
                {
                  accessorKey: "name",
                  header: t.product,
                  cell: ({ row }) => (
                    <DrillLink
                      href={`/products/${encodeURIComponent(row.original.id)}?tab=sales&period=${data.period.since}:${data.period.until}&provider=${filters.provider}`}
                      title={row.original.name}
                      object={{
                        kind: "product",
                        id: row.original.id,
                        title: row.original.name,
                      }}
                    >
                      {row.original.name}
                      <small>{row.original.code}</small>
                    </DrillLink>
                  ),
                },
                {
                  id: "revenue",
                  header: t.revenue,
                  accessorFn: (r) => numeric(r.revenue),
                  cell: ({ row }) => (
                    <ExplainValue request={numeric(row.original.revenue) === null ? undefined : explain("revenue", row.original.id)} attention={row.original.attention}><Value value={row.original.revenue} currency /></ExplainValue>
                  ),
                },
                {
                  id: "units",
                  header: t.units,
                  accessorFn: (r) => numeric(r.units),
                  cell: ({ row }) => <ExplainValue request={numeric(row.original.units) === null ? undefined : explain("units", row.original.id)}>
                    <Value value={row.original.units} />
                  </ExplainValue>,
                },
                {
                  accessorKey: "abc",
                  header: t.class,
                  cell: ({ row }) =>
                    row.original.abc ? (
                      <ExplainValue request={explain("share", row.original.id)}>{row.original.abc}</ExplainValue>
                    ) : (
                      <Missing reason={data.reason || t.noClass} />
                    ),
                },
                { accessorKey: "xyz", header: a7.xyz, cell: ({ row }) => row.original.xyz
                    ? <ExplainValue request={explain("variation", row.original.id)}>{row.original.xyz}</ExplainValue>
                    : <Missing reason={a7.xyzReason} />,
                  },
                {
                  id: "profit",
                  header: t.profit,
                  accessorFn: (r) => numeric(r.profit),
                  cell: ({ row }) => (
                    <ExplainValue request={numeric(row.original.profit) === null ? undefined : explain("profit", row.original.id)}><Value value={row.original.profit} currency /></ExplainValue>
                  ),
                },
                {
                  accessorKey: "profit_abc",
                  header: t.profitClass,
                  cell: ({ row }) =>
                    row.original.profit_abc ? (
                      <Badge tone="info">{row.original.profit_abc}</Badge>
                    ) : (
                      <Missing reason={data.profit_reason || t.noClass} />
                    ),
                },
              ]}
            />
            <p className="p5-note">
                {data.profit_reason || t.positiveProfit}
              </p>
            </Card>
          </ScreenBlock>
          <ScreenBlock
            id="details-2"
            title={blockTitle(t.matrix, layoutCopy.details)}
          >
            <Card title={t.matrix}>
            <DataTable
                defaultVisible={(ids) => ids.slice(0, 6)} tableId="sales.abc-matrix"
              caption={t.matrix}
              data={data.matrix}
              columns={[
                {
                  accessorKey: "provider",
                  header: t.provider,
                  cell: ({ row }) => providerName(row.original.provider),
                },
                { accessorKey: "abc", header: t.class },
                {
                  accessorKey: "count",
                  meta: { numeric: true },
                  header: t.count,
                  cell: ({ row }) => <ExplainValue request={numeric(row.original.count) === null ? undefined : {
                    source: "sales_analysis", metric: "count", period: data.period,
                    filters: { view: "abc", provider: row.original.provider, abc_class: row.original.abc },
                  }}><Value value={row.original.count} /></ExplainValue>,
                },
              ]}
            />
          </Card>
          </ScreenBlock>
        </>
      )}
    </ScreenLayout>
  );
}
export function Geo({ filters }: { filters: Filters }) {
  const explain = useExplain();
  const query = useQuery({
    queryKey: ["platform", "sales", "geo", filters],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/sales/geo", { params: { query: filters }, signal })),
    staleTime: 60_000,
  });
  const data = query.data;
  const request = (metric: string, group: string, name: string): ExplainRequest | undefined => data ? ({
    source: "sales_summary", metric, period: fixedPeriod(data.period),
    filters: { view: "geo", provider: filters.provider ?? "all", group, name },
  }) : undefined;
  return (
    <ScreenLayout page="sales:geo" className="stack dashboard-gap">
      <QueryState query={query} />
      {data && (
        <>
          <p className="p5-note">
            {data.reason} · {date(data.period.since)} —{" "}
            {date(data.period.until)}
          </p>
          {(["regions", "countries", "warehouses"] as const).map((key) => (
            <ScreenBlock
              id={`details-${String(key).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
              key={key}
              title={blockTitle(t[key], layoutCopy.details)}
            >
              <Card title={t[key]} key={key}>
              <Chart
                id={`sales.geo.${key}`}
                period={[data.period.since, data.period.until]}
                  label={t[key]}
                type="bar"
                labels={(data[key] ?? []).map((r) => r.name)}
                values={(data[key] ?? []).map((r) => numeric(r.units))}
                pointIds={(data[key] ?? []).map((r) => r.name)}
                onPointClick={(point) => {
                  const payload = point.pointId && request("units", key, point.pointId);
                  if (payload) explain?.(payload);
                }}
                unit={t.units}
                reason={data.reason ?? undefined}
              />
              {(data[key] ?? []).length ? (
                <DataTable
                    defaultVisible={(ids) => ids.slice(0, 6)} tableId={`sales.geo.${key}`}
                  caption={t[key]}
                  data={data[key] ?? []}
                  columns={[
                    {
                      accessorKey: "name",
                      header: key === "warehouses" ? t.warehouses : key === "countries" ? t.countries : data.provider === "wb" || data.provider === "all" ? t.wbRegion : t.region,
                      cell: ({ row }) => <span title={row.original.name === "Не указан" ? t.regionUnknown : undefined}>{row.original.name}</span>,
                    },
                    {
                      id: "units",
                      header: t.units,
                      accessorFn: (r) => numeric(r.units),
                      cell: ({ row }) => <ExplainValue request={numeric(row.original.units) === null ? undefined : request("units", key, row.original.name)}><Value value={row.original.units} /></ExplainValue>,
                    },
                    {
                      id: "returns",
                      header: t.returns,
                      accessorFn: (r) => numeric(r.returns),
                      cell: ({ row }) => (
                          <ExplainValue request={numeric(row.original.returns) === null ? undefined : request("returns", key, row.original.name)}><Value value={row.original.returns} /></ExplainValue>
                        ),
                      },
                    {
                      id: "share",
                      header: t.share,
                      accessorFn: (r) => numeric(r.share),
                      cell: ({ row }) => (
                        <ExplainValue request={numeric(row.original.share) === null ? undefined : request("share", key, row.original.name)}><Value value={row.original.share} percent /></ExplainValue>
                      ),
                    },
                  ]}
                />
              ) : (
                <EmptyState
                  title={t.noData}
                  reason={
                    key === "warehouses"
                      ? data.warehouse_reason
                      : data.provider !== "wb" && data.reason
                        ? data.reason
                        : t.geoMissing
                  }
                  action={
                    data.provider === "ozon" || data.provider === "ym" ? (
                      <DrillLink
                        href={`/supply?tab=marketplace&provider=${data.provider}&group=${data.provider === "ozon" ? "regions" : "warehouses"}`}
                        title={u22.analytics.stockLink}
                      >
                        {u22.analytics.stockLink}
                      </DrillLink>
                    ) : undefined
                  }
                />
              )}
            </Card>
            </ScreenBlock>
          ))}
        </>
      )}
    </ScreenLayout>
  );
}
export function Funnel({ filters }: { filters: Filters }) {
  const drill = useDrillDown();
  const explain = useExplain();
  const [aggregation, setAggregation] = useScreenState<"week" | "day">("funnel:aggregation",
    params => params.get("aggregation") === "day" ? "day" : "week");
  const providers =
    filters.provider === "all"
      ? (["wb", "ozon", "ym"] as const)
      : [filters.provider ?? "wb"];
  const queries = useQueries({
    queries: providers.map((provider) => ({
      queryKey: ["platform", "sales", "funnel", filters, provider, provider === "wb" ? aggregation : "week"],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        result(
          api.GET("/v3/sales/funnel", {
            params: {
              query: { ...filters, provider: provider as "wb" | "ozon" | "ym", aggregation: provider === "wb" ? aggregation : "week" },
            },
            signal,
          }),
        ),
      staleTime: 60_000,
    })),
  });
  return (
    <ScreenLayout page="sales:funnel" className="stack dashboard-gap">
      <ScreenBlock id="buyouts" title={a7.buyouts}><Buyouts filters={filters} /></ScreenBlock>
      {queries.map((query, i) => {
        const data = query.data;
        const daily = providers[i] === "wb" && aggregation === "day";
        const request = (metric: string, conversion?: string): ExplainRequest | undefined => data?.period ? ({
          source: "sales_summary", metric, period: fixedPeriod(data.period), compare: filters.compare === "none" ? null : filters.compare,
          filters: { view: "funnel", provider: providers[i], conversion },
        }) : undefined;
        const stages = data
          ? Object.entries(t.stages).map(([key, name]) => ({
              key,
              name,
              current: data.current[key],
              previous: data.previous[key],
            }))
          : [];
        return (
          <ScreenBlock
            id={`details-${String(providers[i]).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
            key={providers[i]}
            title={blockTitle(
              `${t.funnel} · ${providerName(providers[i])}`,
              layoutCopy.details,
            )}
          >
            <Card
            key={providers[i]}
            title={`${t.funnel} · ${providerName(providers[i])}`}
            aside={providers[i] === "wb" && <Segmented label={t.funnelGrain} value={aggregation} onChange={setAggregation}
              items={[{ value: "week", label: t.funnelWeek }, { value: "day", label: t.funnelDay }]} />}
          >
            <QueryState query={query} />
            {data && daily && <DailyFunnel data={data} />}
            {data && !daily && (
              <>
                {data.period &&
                  stages.every((r) => numeric(r.current) === null) && (
                    <Button
                      onClick={() =>
                        drill(
                          `/sales?tab=funnel&period=${data.period!.since}:${data.period!.until}&provider=${providers[i]}`,
                        )
                      }
                    >
                      {chartCopy.availablePeriod}
                    </Button>
                  )}
                {data.period && (
                  <p className="p5-note">
                    {t.actualFunnel} {date(data.period.since)} —{" "}
                    {date(data.period.until)} · {t.units}
                  </p>
                )}
                {data.reason &&
                  stages.some((r) => numeric(r.current) !== null) && (
                    <p className="p5-note">{data.reason}</p>
                  )}
                {data.period_reason && (
                  <p className="p5-note">{data.period_reason}</p>
                )}
                {stages.some(r => numeric(r.current) !== null) && stages.some(r => numeric(r.current) === null)
                  && <SalesGaps details={t.funnelGaps} />}
                {stages.some((r) => numeric(r.current) !== null) ? (
                  <>
                    <Chart
                      id={`sales.funnel.${providers[i]}`}
                      aggregation="none"
                      label={`${t.funnel} · ${providerName(providers[i])}`}
                      type="bar"
                      labels={stages.map((r) => r.name)}
                      pointIds={stages.map((r) => r.key)}
                      onPointClick={(point) => {
                        const payload = point.pointId && request(point.pointId);
                        if (payload) explain?.(payload);
                      }}
                      series={[
                        {
                          id: providers[i],
                          label: providerName(providers[i]),
                          values: stages.map((r) => numeric(r.current)),
                          previousValues: stages.map((r) =>
                            numeric(r.previous),
                          ),
                        },
                      ]}
                      values={stages.map((r) => numeric(r.current))}
                      unit={t.units}
                    />
                    <DataTable
                        defaultVisible={(ids) => ids.slice(0, 6)} tableId={`sales.funnel.${providers[i]}`}
                      caption={t.funnel}
                      data={stages}
                      columns={[
                        { accessorKey: "name", header: t.stage },
                        {
                          id: "conversion",
                          header: chartCopy.conversion,
                          meta: { kind: "percent" },
                          cell: ({ row }) => {
                            const previous = stages[row.index - 1]?.current,
                              current = numeric(row.original.current),
                              base = numeric(previous);
                            return current === null ||
                              base === null ||
                              base <= 0
                              ? <Missing reason={t.unknownConversion} />
                              : <ExplainValue request={request(row.original.key, stages[row.index - 1]?.key)}>
                                  {new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format((current / base) * 100) + " %"}
                                </ExplainValue>;
                          },
                        },
                        {
                          id: "current",
                          header: t.current,
                          meta: { kind: "number" },
                          cell: ({ row }) => (
                            <ExplainValue request={numeric(row.original.current) === null ? undefined : request(row.original.key)}><Value value={row.original.current} /></ExplainValue>
                          ),
                        },
                        {
                          id: "previous",
                          header: t.previous,
                          meta: { kind: "number" },
                          cell: ({ row }) => (
                            <Value value={row.original.previous} />
                          ),
                        },
                      ]}
                    />
                  </>
                ) : (
                  <EmptyState
                    title={t.noData}
                    reason={data.reason ?? t.funnel}
                  />
                )}
              </>
            )}
          </Card>
          </ScreenBlock>
        );
      })}
    </ScreenLayout>
  );
}

const dailyFunnelFields = [
  ["openCount", t.stages.openCount], ["cartCount", t.stages.cartCount], ["orderCount", t.stages.orderCount],
  ["buyoutCount", t.stages.buyoutCount], ["addToCartConversion", t.funnelToCart], ["cartToOrderConversion", t.funnelToOrder],
] as const;

function DailyFunnel({ data }: { data: components["schemas"]["Funnel"] }) {
  const days = data.daily ?? [];
  if (!days.length) return <EmptyState title={t.noData} reason={data.reason ?? t.noFunnel} />;
  const series = dailyFunnelFields.slice(0, 4).map(([id, label]) => ({
    id, label, values: days.map(row => numeric(row.metrics[id])),
  }));
  return <>
    <ProvisionalDays points={days.map(row => ({ ...row, provider: "wb" }))} />
    <Chart id="sales.funnel.wb.daily" label={t.funnelDaily} labels={days.map(row => date(row.day))}
      pointIds={days.map(row => row.day)} values={series[0].values} series={series} type="line" aggregation="none" unit={t.units} />
    <DataTable caption={t.funnelDaily} data={days} columns={[
      { id: "day", header: "Дата", cell: ({ row }) => date(row.original.day) },
      ...dailyFunnelFields.map(([id, label]) => ({
        id, header: label, meta: { numeric: true },
        cell: ({ row }: { row: { original: components["schemas"]["FunnelDay"] } }) =>
          <Value value={row.original.metrics[id]} percent={id.endsWith("Conversion")} />,
      })),
    ]} />
  </>;
}
const adKpiKeys = ["spend", "drr", "orders"] as const;
const adLabel = (key: typeof adKpiKeys[number]) => key === "spend" ? t.spend : t.metrics[key];
const adFormat = { spend: showMoney, drr: showPercent, orders: showNumber };

function DrrHint({ current, previous }: { current: number | null; previous: number | null }) {
  return <><Term id="drr">{t.formula}</Term>{
    current !== null && previous !== null && <> · {pointChange(current, previous)}</>
  }</>;
}

function OzonAdKpis({ summary, previous, financial }: {
  summary: components["schemas"]["AdMetrics"];
  previous?: components["schemas"]["AdMetrics"] | null;
  financial: boolean;
}) {
  return <div className="kpi-grid">
    {adKpiKeys.filter(key => financial || key === "orders").map(key => <Kpi key={key}
      label={adLabel(key)}
      hint={key === "drr" ? <DrrHint current={summary.drr == null ? null : Number(summary.drr)} previous={previous?.drr == null ? null : Number(previous.drr)} /> : undefined}
      value={adFormat[key](summary[key])}
      change={key === "drr" ? undefined : adChange(summary[key], previous?.[key])}
    />)}
  </div>;
}

export function Ads({
  filters,
  select,
  draftActor,
}: {
  filters: Filters;
  select: SelectProduct;
  draftActor?: string;
}) {
  const detail = useAdsDetail(filters);
  const hasOzon = detail.data?.campaigns.some(row => row.provider === "ozon" && (row.clicks != null || row.orders != null || row.spend != null));
  const replacesLegacyOzon = filters.provider === "ozon" && hasOzon;
  const showExplain = useExplain();
  const [unprofitable, setUnprofitable] = useState(false);
  const query = useQuery({
      queryKey: ["platform", "sales", "ads", filters],
      enabled: !replacesLegacyOzon,
      queryFn: ({ signal }) =>
        result(
          api.GET("/v3/sales/ads", { params: { query: filters }, signal }),
        ),
      staleTime: 60_000,
    }),
    data = query.data;
  const showLegacy = !replacesLegacyOzon && (filters.provider !== "ozon" || !detail.data || !!data?.items.length);
  const marks = useAttentionFilter([...(data?.campaigns ?? []), ...(data?.items ?? [])], (row) => !!row.attention);
  const shown = (key: "campaigns" | "items") => (data?.[key] ?? []).filter((row) =>
    (!marks.controls.only || row.attention) && (!unprofitable || (row.romi?.value != null && Number(row.romi.value) < 0)),
  );
  const request = (metric: string, id?: string | null, kind?: "campaigns" | "items") => data && ({
    source: "marketing" as const, metric, period: data.period, compare: filters.compare === "none" ? null : filters.compare,
    filters: { view: "campaigns", provider: filters.provider, ...(id ? { [kind === "campaigns" ? "campaign" : "sku"]: id } : {}) },
  });
  return (
    <ScreenLayout page="sales:ads" className="stack dashboard-gap">
      {detail.error && <QueryState pending={false} error={detail.error} retry={() => void detail.refetch()} />}
      {detail.data && <ScreenBlock id="campaign-detail" title={t.campaigns}>
        <Campaigns data={detail.data} period={filters.period} provider={filters.provider} draftActor={draftActor} />
      </ScreenBlock>}
      {replacesLegacyOzon && detail.data?.summary && <ScreenBlock id="summary" title={layoutCopy.summary}>
        <OzonAdKpis summary={detail.data.summary} previous={detail.data.previous_summary} financial={detail.data.financial} />
      </ScreenBlock>}
      {!replacesLegacyOzon && <QueryState query={query} />}
      {showLegacy && data && (
        <>
          <SourceFreshness kinds={["ads", "finance"]} providers={filters.provider === "all" ? [] : [filters.provider]} />
          <AttentionFilter {...marks.controls} />
          <a className="text-link" href="/autopilot?tab=rules&rule=wb:ads_bid">{t.ratesLink}</a>
          <p className="muted">{analysisPlain.ads.why} {a7.romiPlain}</p>
          <details><summary>{analysisCopy.how}</summary><p>{a7.romiReason}</p></details>
          <Button aria-pressed={unprofitable}
            onClick={() => setUnprofitable((v) => !v)}
          >
            {a7.unprofitable}
          </Button>
          <ScreenBlock id="summary" title={layoutCopy.summary}>
            <div className="kpi-grid">
            {adKpiKeys.map((key) => (
              <Kpi
                key={key}
                label={adLabel(key)}
                hint={key === "drr" ? <DrrHint current={numeric(data.summary.drr)} previous={numeric(data.previous_summary?.drr)} /> : undefined}
                value={
                  <Value
                    value={data.summary[key]} interactive={false}
                    currency={key === "spend"}
                    percent={key === "drr"}
                  />
                }
                change={key === "drr" ? undefined : adChange(numeric(data.summary[key]), numeric(data.previous_summary?.[key]))}
                attention={kpiAttention(data.summary[key]?.attention)}
                explain={request(key)}
              />
            ))}
          </div>
          </ScreenBlock>
          {data.reason && !hasOzon && (filters.provider !== "ozon" || !detail.data) && <p className="p5-note">{data.reason}</p>}
          {/* U22: the server reason names each marketplace and what to connect; Ozon/ЯМ
              have spend by product from finance charges but no campaign statistics. */}
          {(["campaigns", "items"] as const)
            .filter((key) => !(key === "campaigns" && !data.campaigns.length && (filters.provider === "ozon" || filters.provider === "ym")))
            .map((key) => (
            <ScreenBlock
              id={`details-${String(key).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
              key={key}
              title={blockTitle(
                key === "campaigns" ? t.campaigns : t.products,
                layoutCopy.details,
              )}
            >
              <Card
              title={key === "campaigns" ? t.campaigns : t.products}
              key={key}
            >
              <Chart
                id={`sales.ads.${key}`}
                period={[data.period.since, data.period.until]}
                ranked
                label={key === "campaigns" ? t.campaigns : t.products}
                type="bar"
                labels={shown(key).map((r) => r.name)}
                values={shown(key).map((r) => numeric(r.spend))}
                pointAttention={(point) => shown(key)[Number(point.pointId)]?.attention}
                onPointClick={(point) => {
                  const row = shown(key)[Number(point.pointId)];
                  const detail = row && request(point.metric === "orders" ? "orders" : "spend", row.id, key);
                  if (detail) showExplain?.(detail);
                }}
                unit={t.rubles}
                reason={t.adsMissing}
                metrics={["spend", "orders"].map((metric) => ({
                  id: metric,
                  label: metric === "spend" ? t.spend : t.metrics.orders,
                  data: {
                    labels: shown(key).map((r) => r.name),
                    series: [
                      {
                        id: "wb",
                        label: t.providers[1].label,
                        values: shown(key).map((r) =>
                          numeric(r[metric as "spend" | "orders"]),
                        ),
                      },
                    ],
                    unit: metric === "spend" ? t.rubles : t.units,
                  },
                }))}
              />
              {shown(key).length ? (
                <DataTable
                    defaultVisible={(ids) => ids.slice(0, 7)} tableId={`sales.ads.${key}`}
                  caption={key === "campaigns" ? t.campaigns : t.products}
                  data={shown(key)}
                    columns={[
                    {
                      accessorKey: "name",
                      header: key === "campaigns" ? t.campaign : t.product,
                      cell: ({ row }) =>
                        key === "items" && row.original.id ? (
                          <button
                            className="p5-link"
                            onClick={() =>
                              select({
                                kind: "product",
                                id: row.original.id!,
                                title: row.original.name,
                              })
                            }
                          >
                            {row.original.name}
                          </button>
                        ) : (
                          row.original.name
                        ),
                    },
                    {
                      id: "spend",
                      header: t.spend,
                      accessorFn: (r) => numeric(r.spend),
                      cell: ({ row }) => (
                        <ExplainValue request={row.original.id ? request("spend", row.original.id, key) : undefined} attention={row.original.spend.attention}>
                          <Value value={row.original.spend} interactive={false} currency />
                        </ExplainValue>
                      ),
                    },
                    {
                      id: "revenue",
                      header: t.revenue,
                      accessorFn: (r) => numeric(r.revenue),
                      cell: ({ row }) => (
                        <ExplainValue request={row.original.id ? request("revenue", row.original.id, key) : undefined} attention={row.original.revenue.attention}>
                          <Value value={row.original.revenue} interactive={false} currency />
                        </ExplainValue>
                      ),
                    },
                    {
                      id: "drr",
                      header: t.metrics.drr,
                      accessorFn: (r) => numeric(r.drr),
                      cell: ({ row }) => (
                        <ExplainValue request={row.original.id ? request("drr", row.original.id, key) : undefined} attention={row.original.drr.attention}>
                          <Value value={row.original.drr} interactive={false} percent />
                        </ExplainValue>
                      ),
                    },
                      {
                        id: "romi", header: a7.romi, meta: { numeric: true },
                        cell: ({ row }) => row.original.romi?.value == null ? (
                            <Missing reason={a7.noMargin} />
                          ) : (
                            <Value value={row.original.romi} percent />
                          ),
                      },
                      {
                      id: "orders",
                      header: t.metrics.orders,
                      accessorFn: (r) => numeric(r.orders),
                      cell: ({ row }) => (
                          <ExplainValue request={row.original.id ? request("orders", row.original.id, key) : undefined} attention={row.original.orders.attention}>
                          <Value value={row.original.orders} interactive={false} />
                        </ExplainValue>
                        ),
                      },
                  ]}
                />
              ) : (
                <EmptyState title={t.noData} reason={filters.provider !== "all" && filters.provider !== "wb" && data.reason ? data.reason : t.adsMissing} />
              )}
            </Card>
            </ScreenBlock>
          ))}
        </>
      )}
    </ScreenLayout>
  );
}
