import { calculationValues, useCalculationSettings } from "../settings/calculation-model";
import { ProvisionalDays, provisionalLabel } from "./ProvisionalDays";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { useExplain } from "../../explain/context";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { attentionTitle } from "../../ui/Attention";
import { SalesFreshness, SalesGaps, missingDates } from "./DataQuality";
import { Term } from "../../help/Term";
import { formatPct } from "../../lib/format";
import { useBlockProjection } from "../../experience/block-context";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { OverflowActions } from "../../ui/OverflowActions";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { useMemo, useState } from "react";
import { FieldHelp } from "../../help/FieldHelp";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { chartDestination } from "../../experience/chart-destination";
import {
  DrillLink,
  useAddressTab,
  useScreenState,
  useDrillDown,
} from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import type { Me, Prefs, SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Card,
  Kpi,
  Select,
  Badge,
  Sparkline,
  EmptyState,
} from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { periodCopy } from "../../ui/period-copy";
import RevenueBasis from "../../ui/RevenueBasis";
import { ProductThumb } from "../day/ProductThumb";
import { Tabs } from "../../ui/ContentTabs";
import { date } from "../../lib/format";
import { sales as t } from "./copy";
import {
  filters as readFilters,
  numeric,
  providerName,
  seriesFor,
  breakdownSeries,
  lastClosedSalesDay,
  signalPeriod,
  signalPeriodMaxDays,
  type Filters,
} from "./model";
import { useOverview, useTrends } from "./queries";
import { Value, Missing } from "./shared";
import Chart from "./Chart";
import { Trends, ABC, Geo, Funnel, Ads } from "./analytics";
import Prices, { usePriceTab } from "./Prices";
import { Elasticity } from "./A7Analytics";
import { a7 } from "../insights/analyses-copy";
import MarketplaceReport from "./MarketplaceReport";
import Signals from "./Signals";
import { ExportButton } from "../reports/ExportPrint";
import { response } from "../tables/shared";
import type { components } from "../../api/schema";
import Marketing, { useMarketingTab } from "../marketing/Marketing";
import "./sales.css";
export type SelectProduct = (item: SearchItem) => void;
export default function Sales({
  me,
  update,
  select,
}: {
  me: Me;
  update: (patch: Partial<Prefs>) => void;
  select: SelectProduct;
}) {
  const projection = useBlockProjection();
  const display = displayFilters(useDisplaySettings());
  const [storedFilters, setFilters] = useScreenState("filters", (params) => {
    return readFilters({
      ...me.prefs.sales,
      ...(params.get("tab") === "signals" && !params.has("period") ? {period: "7d"} : {}),
      ...display,
      ...(["previous_period", "previous_year", "none"].includes(params.get("compare") ?? "") ? {compare: params.get("compare") as Filters["compare"]} : {}),
      ...(params.get("period") ? { period: params.get("period")! } : {}),
      ...(["all", "wb", "ozon", "ym"].includes(params.get("provider") ?? "")
        ? { provider: params.get("provider") as Filters["provider"] }
        : {}),
    });
  });
  const salesAccess = me.permissions.includes("sales.read");
  const canReadMarketplaceReport = me.permissions.includes("marketplace_reports.read");
  const items = t.tabs.filter(item =>
    (salesAccess || item.value === "ads") &&
    (item.value !== "elasticity" || me.permissions.includes("finance.read")) &&
    (item.value !== "marketplaces" || canReadMarketplaceReport)
  );
  const [tab, setTab] = useAddressTab(items.map(item => item.value), salesAccess ? "overview" : "ads");
  const priceTabs = usePriceTab(me);
  const priceFilters = tab === "prices" ? priceTabs.active : undefined;
  const [marketingTab, setMarketingTab] = useMarketingTab(me);
  const showSalesFilters = tab !== "ads" || marketingTab === "campaigns";
  const calculations = useCalculationSettings(tab === "trends");
  const trendDays = calculationValues(calculations.data, storedFilters.provider)["trends.analytics_days"];
  const [periodTouched, setPeriodTouched] = useState(() => new URLSearchParams(location.search).has("period"));
  const lastClosedDay = tab === "signals" ? lastClosedSalesDay() : undefined;
  const period = lastClosedDay ? signalPeriod(storedFilters.period, lastClosedDay)
    : tab === "trends" && !periodTouched && !display.period && storedFilters.period === "30d" && typeof trendDays === "number"
      ? `${trendDays}d` : storedFilters.period;
  const filters = period === storedFilters.period ? storedFilters : { ...storedFilters, period };
  const change = (patch: Partial<Filters>) => {
    if (patch.period) setPeriodTouched(true);
    const next = { ...filters, ...patch };
    setFilters(next);
    update({ sales: next });
  };
  return (
    <div className="p5-sales stack dashboard-gap">
      {salesAccess && tab !== "ads" && <SalesFreshness prices={tab === "prices" || tab === "elasticity"} sales={tab !== "prices"} provider={filters.provider} />}
      <div className="p5-tabs">
        <Tabs
          afterList={showSalesFilters ? <>
      <Toolbar actions={<OverflowActions>      {(priceFilters?.export ?? !["marketplaces", "signals", "elasticity"].includes(tab)) && (
        <ExportButton
          run={() =>
            response(
              api.POST("/v3/sales/export", {
                body: {
                  ...filters,
                  q: "",
                  sort: "source",
                  breakdown: "sku",
                  tab: tab as components["schemas"]["SalesExport"]["tab"],
                },
              }),
            )
          }
        />
      )}</OverflowActions>}>
        <div className="p5-toolbar row">
          {(priceFilters?.period ?? true) && <PeriodPicker
            mode="period"
            label={t.period}
            value={filters.period}
            max={lastClosedDay}
            maxDays={lastClosedDay ? signalPeriodMaxDays : undefined}
            onChange={(period) => change({ period })}
          />}
          <Select
            label={t.provider}
            value={filters.provider}
            options={t.providers}
            onChange={(provider) =>
              change({ provider: provider as Filters["provider"] })
            }
          />
          {(priceFilters?.compare ?? true) && <span className="field-with-help">
            <Select
              label={t.compare}
              value={filters.compare}
              options={t.comparisons}
              onChange={(compare) =>
                change({ compare: compare as Filters["compare"] })
              }
            />
            <FieldHelp
              title={t.compare}
              text={motionCopy.compareHelp}
              example={motionCopy.compareExample}
            />
          </span>}
        </div>
      </Toolbar>

          </> : undefined}
          value={tab}
          onChange={(value) => setTab(value as typeof tab)}
          label={t.title}
          items={items.map((item) => ({
            ...item,
            content:
              tab === item.value ? (
                item.value === "overview" ? (
                  <Overview filters={filters} select={select} />
                ) : item.value === "trends" ? (
                  <Trends filters={filters} select={select} />
                ) : item.value === "abc" ? (
                  <ABC filters={filters} select={select} />
                ) : item.value === "elasticity" ? (
                  <Elasticity filters={filters}/>
                ) : item.value === "geo" ? (
                  <Geo filters={filters} />
                ) : item.value === "funnel" ? (
                  <Funnel filters={filters} />
                ) : item.value === "prices" ? (
                  <Prices filters={filters} me={me} tabs={priceTabs} />
                ) : item.value === "marketplaces" ? (
                  <MarketplaceReport filters={filters} me={me} />
                ) : item.value === "signals" ? (
                  <Signals filters={filters} me={me} onDefaultPeriod={projection || periodTouched ? undefined : period => change({period})}/>
                ) : (
                  <Marketing me={me} tab={marketingTab} setTab={setMarketingTab} campaigns={<Ads filters={filters} select={select}
                    draftActor={me.permissions.includes("ads_search.minus.write") && me.permissions.includes("mp_actions.write") ? me.id : undefined} />} />
                )
              ) : undefined,
          }))}
        />
        {tab === "elasticity" && !me.permissions.includes("finance.read") && <EmptyState title={t.noData} reason={a7.financeRequired}/>}
        {tab === "marketplaces" && !canReadMarketplaceReport && <EmptyState title={t.noData} reason={t.marketplaceReportDenied} />}
      </div>
    </div>
  );
}
function Overview({
  filters,
  select,
}: {
  filters: Filters;
  select: SelectProduct;
}) {
  const drill = useDrillDown();
  const explain = useExplain();
  const query = useOverview(filters),
    trends = useTrends(filters),
    data = query.data;
  const products = useQuery({
    queryKey: ["platform", "sales", "abc", filters],
    queryFn: () =>
      result(api.GET("/v3/sales/abc", { params: { query: filters } })),
    staleTime: 60_000,
  });
  const request = (metric: string, period: ExplainRequest["period"], provider = filters.provider, selection?: Record<string, string[]>): ExplainRequest => ({
    source: "sales_summary", metric, period: fixedPeriod(period),
    compare: filters.compare === "none" ? null : filters.compare,
    filters: { filters: { ...(provider === "all" || !provider ? {} : { provider: [provider] }), ...selection } },
  });
  const points = data?.daily;
  const provisional = points?.some(point => point.provisional);
  const daily = useMemo(() => (points ? seriesFor(points) : null), [points]);
  const dailyLabels = useMemo(() => daily?.labels.map(date) ?? [], [daily]);
  return (
    <ScreenLayout evidence={{ ...responseEvidence(data), filters }} page="sales" className="stack dashboard-gap p5-overview">
      <QueryState query={query} />
      {data && (
        <>
          {[
            ["revenue", "units", "average_price", "returns"],
            ["orders", "buyout_rate", "drr"],
          ].map((keys, index) => (
            <ScreenBlock
              key={index}
              id={`summary-${index}`}
              title={
                index
                  ? motionCopy.blockTitles.additionalSummary
                  : motionCopy.blockTitles.summary
              }
            >
              <div
                className={`kpi-grid ${index ? "p5-secondary-kpis" : "p5-primary-kpis"}`}
                key={index}
              >
                {keys.map((key) => (
                  <Kpi
                    key={key}
                    label={t.metrics[key as keyof typeof t.metrics]}
                    evidence={responseEvidence(data.current[key])}
                    explain={numeric(data.current[key]) === null ? undefined : request(key, data.period)}
                    attention={data.current[key].attention ? {
                      level: data.current[key].attention.level,
                      label: data.current[key].attention.text,
                      title: attentionTitle(data.current[key].attention),
                    } : undefined}
                    value={
                      key === "buyout_rate" && numeric(data.current[key]) === null ? t.noData :
                      <Value
                        value={data.current[key]}
                        currency={["revenue", "average_price"].includes(key)}
                        percent={["drr", "buyout_rate"].includes(key)}
                      />
                    }
                    change={["drr", "buyout_rate"].includes(key) ? undefined : numeric(data.delta_pct[key])}
                    hint={
                      <>
                        {key === "revenue" && <RevenueBasis basis="accrual" />}
                        {key === "drr" && <><Term id="drr">{t.formula}</Term> · </>}
                        {provisional && ["revenue", "units", "orders", "returns"].includes(key) && (
                          <span className="muted">{provisionalLabel} · </span>
                        )}
                        {key === "buyout_rate" && numeric(data.current[key]) === null ? t.buyoutMissing : filters.compare === "none" ? (
                          t.noComparison
                        ) : (
                          <>
                            <span
                              title={data.delta_pct[key]?.reason ?? undefined}
                            >
                              {t.absolute}:{" "}
                              {["drr", "buyout_rate"].includes(key) && numeric(data.delta[key]) !== null
                                ? formatPct(numeric(data.delta[key])).replace(" %", " п.п.") : <Value
                                value={data.delta[key]}
                                currency={["revenue", "average_price"].includes(
                                  key,
                                )}
                              />}
                            </span>
                          </>
                        )}
                      </>
                    }
                  />
                ))}
              </div>
            </ScreenBlock>
          ))}
          <ScreenBlock id="trend" title={motionCopy.blockTitles.trend}>
            <Card
              title={t.daily}
              aside={
                <Badge tone="info">
                  <DrillLink
                    href={`/products?period=${data.period.since}:${data.period.until}&provider=${filters.provider}`}
                    title={motionCopy.open}
                  />
                  {date(data.period.since)} — {date(data.period.until)}
                </Badge>
              }
            >
              <ProvisionalDays points={data.daily} />
              {daily && <SalesGaps days={missingDates(daily.labels, daily.series)} />}
              {daily && (
                <Chart
                  id="sales.daily"
                  comparison={filters.compare}
                  pointAttention={(point) => {
                    if (!point.metric || !point.provider) return;
                    if (point.breakdown === "categories") return trends.data?.categories?.find((row) =>
                      row.dimensions.category === point.pointId && row.dimensions.provider === point.provider)?.metrics[point.metric]?.attention;
                    if (!point.period || point.period[0] !== point.period[1]) return;
                    return data.daily.find((row) => row.day === point.period?.[0] && row.provider === point.provider)?.metrics[point.metric]?.attention;
                  }}
                  period={[data.period.since, data.period.until]}
                  previousPeriod={
                    data.previous_period
                      ? [data.previous_period.since, data.previous_period.until]
                      : undefined
                  }
                  onPointClick={(point) => {
                    if (!explain) {
                      drill(chartDestination("/products", point, [data.period.since, data.period.until], filters.provider));
                      return;
                    }
                    const dimension = point.breakdown === "category" || point.breakdown === "sku" ? point.breakdown : undefined;
                    const selection = dimension && point.pointId ? { [dimension]: [point.pointId] } : undefined;
                    explain(request(point.metric ?? "revenue", point.period ? { since: point.period[0], until: point.period[1] } : data.period,
                      point.provider ?? filters.provider, selection));
                  }}
                  basis={periodCopy.accrual}
                  reportQuery={{
                    source: "system",
                    metrics: ["revenue"],
                    dimensions: ["day", "provider"],
                    period: data.period,
                    filters:
                      filters.provider === "all"
                        ? {}
                        : { provider: [filters.provider ?? "wb"] },
                    limit: 1000,
                  }}
                  metrics={["revenue", "units", "orders", "returns"].map(
                    (metric) => {
                      const points = seriesFor(data.daily, metric);
                      const categories = breakdownSeries(
                        trends.data?.categories ?? [],
                        "category",
                        metric,
                      );
                      const unit = metric === "revenue" ? t.rubles : t.units;
                      return {
                        id: metric,
                        breakdowns: [
                          ...(["revenue", "units"].includes(metric) &&
                          trends.data
                            ? [
                                {
                                  id: "categories",
                                  label: t.categories,
                                  data: {
                                    labels: categories.labels,
                                    pointIds: categories.labels,
                                    series: categories.series,
                                    unit,
                                  },
                                },
                              ]
                            : []),
                          ...(["revenue", "units"].includes(metric) &&
                          products.data
                            ? [
                                {
                                  id: "products",
                                  label: t.products,
                                  data: {
                                    labels: products.data.items.map(
                                      (r) => r.name,
                                    ),
                                    series: [
                                      {
                                        id: "total",
                                        label:
                                          t.metrics[
                                            metric as "revenue" | "units"
                                          ],
                                        values: products.data.items.map((r) =>
                                          numeric(
                                            r[metric as "revenue" | "units"],
                                          ),
                                        ),
                                      },
                                    ],
                                    unit,
                                    pointIds: products.data.items.map(
                                      (r) => r.id,
                                    ),
                                    ranked: true,
                                  },
                                },
                              ]
                            : []),
                        ],
                        label: t.metrics[metric as keyof typeof t.metrics],
                        data: {
                          labels: points.labels.map(date),
                          series: points.series,
                          unit: metric === "revenue" ? t.rubles : t.units,
                        },
                      };
                    },
                  )}
                  label={t.daily}
                  labels={dailyLabels}
                  values={daily.series[0]?.values ?? []}
                  series={daily.series}
                  unit={t.rubles}
                />
              )}
            </Card>
          </ScreenBlock>
          <ScreenBlock id="providers" title={motionCopy.blockTitles.providers}>
            <Card title={t.shares} className="p5-channels">
              <div className="market-cards">
                {data.providers.map((p) => (
                  <Card
                    key={p.provider}
                    className={`market-card market-${p.provider}`}
                  >
                    <span className="market-card-name">
                      <span
                        className={`series-dot series-${["wb", "ozon", "ym"].indexOf(p.provider) + 1}`}
                      />
                      <DrillLink
                        href={`/products?provider=${p.provider}&period=${data.period.since}:${data.period.until}`}
                        title={providerName(p.provider)}
                      />
                    </span>
                    <Kpi
                      label={t.revenue}
                      explain={numeric(p.current.revenue) === null ? undefined : request("revenue", data.period, p.provider as Filters["provider"])}
                      attention={p.current.revenue.attention ? {
                        level: p.current.revenue.attention.level, label: p.current.revenue.attention.text,
                        title: attentionTitle(p.current.revenue.attention),
                      } : undefined}
                      value={<Value value={p.current.revenue} currency />}
                      hint={
                        <>
                          <RevenueBasis basis="accrual" /> {t.share}:{" "}
                          <Value value={p.share} percent /> ·{" "}
                          <Value value={p.current.units} /> {t.units}
                        </>
                      }
                    />
                  </Card>
                ))}
              </div>
              {data.providers.every((p) => numeric(p.share) !== null) ? (
                <div
                  className="p5-share-bar"
                  role="img"
                  aria-label={data.providers
                    .map(
                      (p) =>
                        `${providerName(p.provider)}: ${numeric(p.share)}%`,
                    )
                    .join(", ")}
                >
                  {data.providers.map((p) => (
                    <span
                      key={p.provider}
                      className={`p5-share-${p.provider}`}
                      style={{ flexGrow: numeric(p.share) ?? 0 }}
                    />
                  ))}
                </div>
              ) : (
                <p className="p5-note">
                  <Missing
                    reason={
                      data.providers.find((p) => numeric(p.share) === null)
                        ?.share.reason
                    }
                  />
                </p>
              )}
            </Card>
          </ScreenBlock>
          <ScreenBlock id="movers" title={motionCopy.blockTitles.movers}>
            <Card title={t.signals}>
              <QueryState query={trends} />
              {trends.data && (
                <Movers data={trends.data} select={select} filters={filters} />
              )}
            </Card>
          </ScreenBlock>
        </>
      )}
    </ScreenLayout>
  );
}
export function Movers({
  data,
  filters,
}: {
  data: NonNullable<ReturnType<typeof useTrends>["data"]>;
  filters?: Filters;
  select: SelectProduct;
}) {
  const period = data.movers_period ?? data.period;
  return (
    <div className="p5-movers">
      {(["growing", "falling"] as const).map((key) => (
        <div key={key}>
          <h3>{t[key]}</h3>
          <ul className="p5-mover-list">
            {data[key].map((row) => (
              <li key={row.id} className="mover">
                <DrillLink
                  className="product-cell"
                  href={`/products/${encodeURIComponent(row.id)}?tab=sales&period=${period.since}:${period.until}&provider=${filters?.provider ?? "all"}`}
                  title={row.name}
                  object={{ kind: "product", id: row.id, title: row.name }}
                >
                  <ProductThumb photo={row.photo_url} name={row.name} />
                  <span>
                    <strong title={row.name}>{row.name}</strong>
                    <small className="muted">{row.code}</small>
                  </span>
                </DrillLink>
                <div className="p5-mover-change">
                  <span
                    className={`delta ${(numeric(row.delta) ?? 0) >= 0 ? "positive" : "negative"}`}
                  >
                    <Value value={row.delta} currency />
                  </span>
                  <small className="muted">
                    {row.small_base ? (
                      <span title={t.small} aria-label={t.small}>
                        {t.missing}
                      </span>
                    ) : (
                      <Value value={row.delta_pct} percent />
                    )}
                  </small>
                </div>
                <Sparkline
                  id={`sales.mover.${row.id}`}
                  label={row.name}
                  grain="week"
                  compact
                  values={(row.sparkline ?? []).map((p) =>
                    numeric(p.metrics.revenue),
                  )}
                  labels={(row.sparkline ?? []).map((p) => date(p.day))}
                  unit={t.weeklyRubles}
                />
              </li>
            ))}
          </ul>
          {!data[key].length && <Missing reason={data.reason} />}
        </div>
      ))}
    </div>
  );
}
