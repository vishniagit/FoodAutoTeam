import { ms1 } from "../../i18n/ms1";
import { ProvisionalDays } from "../sales/ProvisionalDays";
import { LossValue, lossHint, lossRequest } from "../products/LostRevenue";
import { kpiAttention } from "../../explain/screen";
import { fixedPeriod, monthPeriod, type ExplainRequest } from "../../explain/model";
import { SourceFreshness, useSourceHealth } from "../../explain/SourceFreshness";
import { attentionTitle } from "../../ui/Attention";
import { UrgentMarketplace } from "../reports/UrgentMarketplace";
import { marketplaceAnalytics as marketplaceCopy } from "../reports/marketplace-analytics-copy";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { loadWithRetry, lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import AskData from "../ai-data/AskData";
import DaySummary from "../ai/DaySummary";
import Anomalies from "../ai/Anomalies";
import { ff } from "../supply/fulfillment-copy";
import { p27 } from "../../i18n/p27";
import { designIssue } from "../factory/queue-view";
import { system } from "../../i18n/system";
import { MarketplaceTag } from "../../ui/primitives";
import MarketingWeek from "../marketing/MarketingWeek";
import { m as marketingCopy } from "../marketing/copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { pinnedDayBlocks } from "../../experience/PinnedWidgets";
import { chartDestination } from "../../experience/chart-destination";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { AnimatedNumber } from "../../ui/AnimatedNumber";
import Approvals from "../tasks/Approvals";
import { t as newProductsCopy } from "../new-products/copy";
import RevenueBasis from "../../ui/RevenueBasis";
import { lazy as reactLazy, memo, Suspense, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, TriangleAlert } from "lucide-react";
import { api } from "../../api/client";
import { charts as chartCopy } from "../../i18n/charts";
import { p3 as t } from "../../i18n/p3";
import { ak12 } from "../../i18n/ak12";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  PageHeader,
  Badge,
  Button,
  Card,
  IconButton,
  Kpi,
  RowActions,
  Skeleton,
  Sparkline,
} from "../../ui/primitives";
import { date, money } from "../../lib/format";
import { TaskRow } from "../tasks/TaskRow";
import {
  chartSeries,
  number,
  type Day as DayData,
  type Measure,
} from "./model";
import Actions from "./Actions";
import Inputs from "./Inputs";
import { SalesPulse, Today } from "./Pulse";
import { NavIcon } from "../../ui/NavIcon";
import { ProductThumb } from "./ProductThumb";
import "./day.css";
import { AttentionIcon, AttentionMark, attentionProps, type AttentionLevel } from "../../ui/Attention";
import { v25 } from "../../i18n/v25";
import { attentionLevel, syncProblem } from "./model";
import "../tasks/tasks.css";
const InsightsHome = reactLazy(() => loadWithRetry(() => import("../insights/Insights")).then(m => ({ default: m.InsightsHome })));
const AnalysesHome = reactLazy(() => loadWithRetry(() => import("../insights/Analyses")).then(m => ({ default: m.AnalysesHome })));
const Chart = lazy(() => import("../../ui/LiveChart"));
function Amount({
  measure,
  currency = false,
  compact = false,
}: {
  measure: Measure | undefined;
  currency?: boolean;
  compact?: boolean;
}) {
  const value = number(measure?.value);
  return (
    <span title={measure?.reason || undefined}>
      {value == null ? (
        t.noData
      ) : (
        <AnimatedNumber
          scope="kpi"
          value={value}
          format={(n) =>
            currency
              ? compact
                ? new Intl.NumberFormat("ru-RU", {
                    style: "currency",
                    currency: "RUB",
                    notation: "compact",
                    maximumFractionDigits: 2,
                  }).format(n)
                : money(n)
              : new Intl.NumberFormat("ru-RU", {
                  maximumFractionDigits: 2,
                }).format(n)
          }
        />
      )}
    </span>
  );
}
export default function Day({
  createTask,
  me,
  select,
  go,
}: {
  me: Me;
  createTask?: () => void;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const drill = useDrillDown();
  const query = useQuery({
    queryKey: ["platform", "myday"],
    queryFn: () => result(api.GET("/v3/myday")),
  });
  const health = useSourceHealth();
  const day = query.data;
  const allowed = (block: DayData["visible_blocks"][number]) =>
    day?.visible_blocks.includes(block);
  const financial = allowed("finance");
  const explainDay = (metric: string, period: ExplainRequest["period"], filters?: ExplainRequest["filters"]): ExplainRequest =>
    ({ source: "myday_kpi", metric, period: fixedPeriod(period), filters, compare: "previous_period" });
  const metric = financial ? "revenue" : "units";
  const trend = day?.revenue_60d_total;
  const providerPoints = day?.sales.daily;
  const providers = useMemo(
    () => (providerPoints ? chartSeries(providerPoints, metric) : null),
    [providerPoints, metric],
  );
  const trendLabels = useMemo(
    () => trend?.map((p) => date(p.day)) ?? [],
    [trend],
  );
  const trendValues = useMemo(
    () =>
      trend?.map((p) => {
        const value = number(p.metrics[metric]?.value);
        return value === null ? null : value / (financial ? 1000 : 1);
      }) ?? [],
    [trend, metric, financial],
  );
  const providerLabels = useMemo(
    () => providers?.days.map(date) ?? [],
    [providers],
  );
  const providerSeries = useMemo(
    () =>
      providers?.series.map((s) => ({
        ...s,
        values: s.values.map((v) =>
          v === null ? null : v / (financial ? 1000 : 1),
        ),
      })) ?? [],
    [providers, financial],
  );
  const labels =
    day?.sales.daily
      .filter((p) => p.provider === "wb")
      .map((p) => date(p.day)) ?? [];
  const daily = (key: string) =>
    day?.revenue_60d_total
      ?.slice(-30)
      .map((p) => number(p.metrics[key]?.value));
  const trendHref = trend?.length
    ? `/sales?period=${trend[0].day}:${trend.at(-1)!.day}&provider=all&compare=previous_period`
    : "/sales";
  const salesHref = day
    ? `/sales?period=${day.sales.period.since}:${day.sales.period.until}&provider=all&compare=previous_period`
    : "/sales";
  const period = day
    ? `${date(day.sales.period.since).slice(0, 5)}–${date(day.sales.period.until).slice(0, 5)}`
    : "";
  const profit = day?.pnl.totals.find((row) => row.key === "before_tax");
  const profitAmount = number(profit?.amount ?? profit?.draft_amount);
  const contentQueueHref = `/factory?tab=queue&source=attention${day?.role === "designer" ? "&design=true" : ""}`;
  const contentQueue = day?.content_queue.filter(row => day.role !== "designer" || row.issues.some(issue => designIssue(issue.code))) ?? [];

  const reports = me.permissions.includes("reports.read");
  const kpiCount = day
    ? [
        allowed("sales") && financial,
        allowed("sales"),
        allowed("sales") && financial,
        allowed("sales") && allowed("tasks"),
        allowed("sales"),
        financial,
        allowed("content"),
        allowed("tasks") && !allowed("sales"),
        allowed("reviews"),
      ].filter(Boolean).length
    : 0;
  const footnote = (measure: Measure | undefined) => measure?.reason || period;

  return (
    <>
      <PageHeader title={t.day} subtitle={day && !allowed("sales") ? `${date(day.generated_at)} · ${system.dayHints[day.role as keyof typeof system.dayHints] ?? t.dayHint}` : ""} action={day && <div className="row st-day-actions">
        {createTask && <Button variant="primary" icon={<NavIcon id="plus" size={16}/>} onClick={createTask}>Новая задача</Button>}
        <Button className="st-mine" onClick={() => go("/tasks?scope=mine")}>{t.myTasks}</Button>
        {day.decisions.length > 0 && <Button onClick={() => document.querySelector('[data-block="decisions"]')?.scrollIntoView({behavior: "smooth"})}>{t.decisionsShort} · {day.decisions.length}</Button>}
      </div>}/>
      {day && allowed("sales") && me.permissions.includes("sales.read") && <SalesPulse day={day} me={me} />}
      {day && allowed("tasks") && <Today day={day} select={select} />}
      <Inputs me={me} />
    <ScreenLayout evidence={responseEvidence(day)} page="home" className="stack dashboard-gap p3-day">
      <SourceFreshness kinds={financial ? ["sales", "finance", "tonya", "fulfillment"] : ["sales", "fulfillment"]} />
      <QueryState query={query} />
      {reports && (
        <ScreenBlock id="ask" title={motionCopy.blockTitles.ask}>
          <AskData key={me.id} me={me} go={go} compact />
        </ScreenBlock>
      )}
      <ScreenBlock id="ai-summary" title={motionCopy.blockTitles.aiSummary} defaultWidth={reports ? "third" : "full"}>
        <DaySummary key={`summary-${me.id}`} me={me} />
      </ScreenBlock>
      {reports && (
        <ScreenBlock id="anomalies" title={motionCopy.blockTitles.anomalies} href="/insights?tab=anomalies" defaultWidth="large">
          <Anomalies key={`anomalies-${me.id}`} me={me} go={go} compact />
        </ScreenBlock>
      )}
      {reports && (
        <ScreenBlock id="analyses" title={motionCopy.blockTitles.analyses} href="/insights?tab=analyses">
          <Suspense fallback={<Skeleton rows={3}/>}><AnalysesHome enabled/></Suspense>
        </ScreenBlock>
      )}
      {reports && (
        <ScreenBlock id="changes" title={motionCopy.blockTitles.changes} href="/insights">
          <Suspense fallback={<Skeleton rows={3}/>}><InsightsHome me={me} go={go}/></Suspense>
        </ScreenBlock>
      )}
      {day && (
        <>
          {!!day.committee?.length && <ScreenBlock id="committee-events" title={ak12.day} defaultWidth="full">
            <Card title={ak12.day}><ul className="p3-list">
              {day.committee.map(event => <li key={event.id}><DrillLink href={event.href} title={event.title} /></li>)}
            </ul></Card>
          </ScreenBlock>}
          {day.new_products && day.new_products.count > 0 && (
            <ScreenBlock id="new-products" title={motionCopy.blockTitles.newProducts} href={day.new_products.href}>
              <Card
                title={newProductsCopy.newProductDecisions}
                footer={<DrillLink href={day.new_products.href} title={newProductsCopy.open} />}
              >
                <strong className="p3-count">{day.new_products.count}</strong>
              </Card>
            </ScreenBlock>
          )}
          {day.lost_revenue && <ScreenBlock id="lost-revenue" title={ms1.lost28}>
            <div className="kpi-grid ms1-day-loss">
              <Kpi label={ms1.lost28} hint={lossHint(day.lost_revenue.total, true)}
                explain={day.lost_revenue.total.amount.value != null ? lossRequest(day.lost_revenue.period) : undefined}
                attention={kpiAttention(day.lost_revenue.total.attention)}
                value={<LossValue value={day.lost_revenue.total} finance marked={false} />} />
              {!!day.lost_revenue.items?.length && <Card title={ms1.top}>
                <ul className="p3-list day-loss-list">
                  {day.lost_revenue.items.map(row => <li key={row.id}>
                    <DrillLink href={`/products/${encodeURIComponent(row.id)}`} title={row.name} />
                    <div className="day-loss-value">
                      <LossValue value={row} finance request={lossRequest(day.lost_revenue?.period, { sku: row.id })} />
                    </div>
                  </li>)}
                </ul>
              </Card>}
            </div>
          </ScreenBlock>}
          <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
            <Card title={motionCopy.blockTitles.summary} className="p3-kpis">
            {allowed("sales") && <ProvisionalDays points={day.sales.daily} />}
            <div className="kpi-grid" data-count={kpiCount}>
              {allowed("sales") && (
                <>
                  {financial && (
                    <Kpi
                      evidence={responseEvidence(day.sales.current.revenue)}
                      explain={explainDay("revenue", day.sales.period)}
                      attention={day.sales.current.revenue.attention ? { level: day.sales.current.revenue.attention.level, label: day.sales.current.revenue.attention.text, title: attentionTitle(day.sales.current.revenue.attention) } : undefined}
                      label={t.revenue} navigate={drill} href={salesHref}
                      value={
                        <Amount
                          measure={day.sales.current.revenue}
                          currency
                          compact
                        />
                      }
                      change={number(day.sales.delta_pct.revenue?.value)}
                      hintTitle={footnote(day.sales.current.revenue)}
                      values={daily("revenue")}
                      trendLabels={labels}
                      hint={
                        <>
                          <RevenueBasis basis="operational" />{" "}
                          {footnote(day.sales.current.revenue)}
                        </>
                      }
                    />
                  )}
                  <Kpi
                    evidence={responseEvidence(day.sales.current.units)}
                      explain={explainDay("units", day.sales.period)}
                      attention={day.sales.current.units.attention ? { level: day.sales.current.units.attention.level, label: day.sales.current.units.attention.text, title: attentionTitle(day.sales.current.units.attention) } : undefined}
                    label={t.units} navigate={drill} href={salesHref}
                    value={<Amount measure={day.sales.current.units} />}
                    change={number(day.sales.delta_pct.units?.value)}
                    values={daily("units")}
                    trendLabels={labels}
                    unit={t.units}
                    hint={footnote(day.sales.current.units)}
                  />
                  {financial && (
                    <Kpi
                      evidence={responseEvidence(day.sales.current.average_price)}
                      explain={explainDay("average_price", day.sales.period)}
                      attention={day.sales.current.average_price.attention ? { level: day.sales.current.average_price.attention.level, label: day.sales.current.average_price.attention.text, title: attentionTitle(day.sales.current.average_price.attention) } : undefined}
                      label={t.average} navigate={drill} href={salesHref}
                      value={
                        <Amount
                          measure={day.sales.current.average_price}
                          currency
                        />
                      }
                      change={number(day.sales.delta_pct.average_price?.value)}
                      hint={footnote(day.sales.current.average_price)}
                    />
                  )}
                  {allowed("tasks") && (
                    <Kpi
                      label={system.overdueAccessible} navigate={drill} href={"/tasks?overdue=true"}
                      explain={explainDay("task_overdue", day.sales.period)}
                      attention={day.task_counts.overdue > 0 ? { level: "critical", label: v25.overdue } : undefined}
                      value={day.task_counts.overdue}
                      hint={`${t.totalTasks}: ${day.task_counts.total}`}
                    />
                  )}
                  <Kpi
                    evidence={responseEvidence(day.sales.current.returns)}
                      explain={explainDay("returns", day.sales.period)}
                      attention={day.sales.current.returns.attention ? { level: day.sales.current.returns.attention.level, label: day.sales.current.returns.attention.text, title: attentionTitle(day.sales.current.returns.attention) } : undefined}
                    label={t.returns} navigate={drill} href={salesHref}
                    value={<Amount measure={day.sales.current.returns} />}
                    change={number(day.sales.delta_pct.returns?.value)}
                    hint={footnote(day.sales.current.returns)}
                  />
                </>
              )}
              {financial && (
                <Kpi
                  label={t.profit} note={v25.profitPeriod(day.pnl.month)} navigate={drill} href={`/finance?tab=pnl&month=${day.pnl.month}`}
                  explain={explainDay(profit?.key ?? "net_profit", monthPeriod(day.pnl.month))}
                  attention={profit?.attention ? { level: profit.attention.level, label: v25.loss, title: attentionTitle(profit.attention) } : undefined}
                  value={
                    profitAmount === null ? (
                      t.noData
                    ) : (
                      <span title={money(profitAmount)}>
                        <AnimatedNumber
                          scope="kpi"
                          value={profitAmount}
                          format={compactMoney}
                        />
                      </span>
                    )
                  }
                  hintTitle={`${profit?.preliminary
                    ? v25.profitReason(day.pnl.preliminary_reason)
                    : day.pnl.reason || v25.profitFinal(day.pnl.month)}. ${v25.profitWhy}`}
                  hint={profit?.preliminary
                    ? v25.profitPreliminary(day.pnl.preliminary_reason)
                    : day.pnl.reason || v25.profitFinal(day.pnl.month)}
                />
              )}
              {allowed("content") && (
                <Kpi
                  label={t.content} navigate={drill} href={contentQueueHref}
                  explain={explainDay("content", day.sales.period, { role: day.role })}
                  value={
                    day.role_data_reason ? t.noData : contentQueue.length
                  }
                  hint={day.role_data_reason || undefined}
                />
              )}
              {allowed("tasks") && !allowed("sales") && (
                <Kpi
                  label={system.overdueAccessible} navigate={drill} href={"/tasks?overdue=true"}
                      explain={explainDay("task_overdue", day.sales.period)}
                  attention={day.task_counts.overdue > 0 ? { level: "critical", label: v25.overdue } : undefined}
                  value={day.task_counts.overdue}
                  hint={`${t.totalTasks}: ${day.task_counts.total}`}
                />
              )}
              {allowed("reviews") && (
                <Kpi
                  label={t.reviews} navigate={drill} href={"/feedback?unanswered=true"}
                  explain={explainDay("reviews", day.sales.period, { role: day.role })}
                  value={day.unanswered_reviews ?? t.noData}
                  hint={day.reviews_reason || undefined}
                />
              )}
            </div>
            </Card>
          </ScreenBlock>
          {allowed("tasks") && (
            <ScreenBlock id="tasks" title={motionCopy.blockTitles.tasks} defaultWidth="half">
              <Card
                title={t.myTasks}
                className="p3-tasks"
                footer={
                  <DrillLink href="/tasks?scope=mine" title={`${t.allTasks} · ${day.tasks.total}`} />
                }
              >
                {day.tasks.items.slice(0, 5).map((task) => (
                  <TaskRow key={task.id} task={task} select={select} />
                ))}
                {!day.tasks.items.length && (
                  <p className="muted">{t.noTasksHint}</p>
                )}
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="approvals" title={motionCopy.blockTitles.approvals} defaultWidth="half">
            <Approvals compact />
          </ScreenBlock>
          {allowed("decisions") && (
            <ScreenBlock
              id="decisions"
              title={motionCopy.blockTitles.decisions}
            >
              <Actions me={me} decisions={day.decisions} />
            </ScreenBlock>
          )}
          {allowed("sales") && trend && providers && (
            <>
              <ScreenBlock
                id="trend"
                href={trendHref}
                title={motionCopy.blockTitles.trend}
                defaultWidth="half"
              >
                <Card
                  title={financial ? t.revenue60 : t.units}
                  aside={<DrillLink href={trendHref} title={motionCopy.open} />}
                >
                  <ProvisionalDays points={day.revenue_60d_total ?? []} />
                  <Suspense fallback={<Skeleton rows={5} />}>
                    <Chart
                      id="home.trend"
                      onPointClick={(point) =>
                        drill(
                          chartDestination("/sales", point, [
                            trend[0].day,
                            trend.at(-1)!.day,
                          ]),
                        )
                      }
                      label={financial ? t.revenue60 : t.units}
                      labels={trendLabels}
                      values={trendValues}
                      unit={financial ? t.thousand : chartCopy.units}
                    />
                  </Suspense>
                </Card>
              </ScreenBlock>
              <ScreenBlock
                id="providers"
                href={salesHref}
                title={motionCopy.blockTitles.providers}
                defaultWidth="half"
              >
                <Card
                  title={t.providers}
                  aside={<DrillLink href={salesHref} title={motionCopy.open} />}
                  blockMenu={{
                    actions: (["wb", "ozon", "ym"] as const).map((provider) => ({
                      label: `${motionCopy.open}: ${t.providersNames[provider]}`,
                      run: () => go(salesHref.replace("provider=all", `provider=${provider}`)),
                    })),
                  }}
                >
                  <Suspense fallback={<Skeleton rows={5} />}>
                    <Chart
                      id="home.providers"
                      onPointClick={(point) =>
                        drill(
                          chartDestination("/sales", point, [
                            day.sales.period.since,
                            day.sales.period.until,
                          ]),
                        )
                      }
                      label={t.providers}
                      values={providerSeries[0]?.values ?? []}
                      labels={providerLabels}
                      series={providerSeries}
                      unit={financial ? t.thousand : chartCopy.units}
                    />
                  </Suspense>
                </Card>
              </ScreenBlock>
              {financial && (
                <ScreenBlock
                  id="movers"
                  title={motionCopy.blockTitles.movers}
                  defaultWidth="half"
                >
                  <Card
                    title={t.movers}
                    subtitle={chartCopy.moversMetric}
                    footer={
                      day.movers.reason ? (
                        <p className="small muted">{day.movers.reason}</p>
                      ) : (
                        <DrillLink href="/sales?tab=trends" title={t.allMovers} />
                      )
                    }
                  >
                    <div className="movers">
                      {[...day.movers.growing, ...day.movers.falling]
                        .sort(
                          (a, b) =>
                            Math.abs(number(b.delta.value) ?? 0) -
                            Math.abs(number(a.delta.value) ?? 0),
                        )
                        .slice(0, 5)
                        .map((row) => (
                          <div key={row.id} className="mover">
                            <button
                              className="product-cell"
                              onClick={() =>
                                select({
                                  kind: "product",
                                  id: row.id,
                                  title: row.name,
                                })
                              }
                            >
                              <ProductThumb
                                photo={row.photo_url}
                                name={row.name}
                              />
                              <strong title={row.name}>{row.name}</strong>
                            </button>
                            <div className="mover-change">
                              <span
                                className={`delta ${(number(row.delta.value) ?? 0) >= 0 ? "positive" : "negative"}`}
                              >
                                <Amount measure={row.delta} currency />
                              </span>
                            </div>
                            <Sparkline
                              id={`home.mover.${row.id}`}
                              seriesId={
                                (number(row.delta.value) ?? 0) < 0
                                  ? "negative"
                                  : "positive"
                              }
                              label={row.name}
                              grain="week"
                              compact
                              values={
                                row.sparkline?.map((p) =>
                                  number(p.metrics.revenue?.value),
                                ) ?? []
                              }
                              labels={row.sparkline?.map((p) => date(p.day))}
                              unit={t.rubles}
                            />
                          </div>
                        ))}
                    </div>
                  </Card>
                </ScreenBlock>
              )}
              {financial && (
                <ScreenBlock
                  id="pnl"
                  title={motionCopy.blockTitles.pnl}
                  defaultWidth="half"
                >
                  <MiniPnl data={day.pnl} />
                </ScreenBlock>
              )}
            </>
          )}
          {allowed("attention") && (
            <ScreenBlock
              id="attention"
              title={motionCopy.blockTitles.attention}
              defaultWidth="half"
            >
              <Attention day={day} go={go} />
            </ScreenBlock>
          )}
          {allowed("content") && (
            <ScreenBlock id="content" title={motionCopy.blockTitles.content} defaultWidth="half">
              <Card
                title={day.role === "designer" ? system.designQueue : t.content}
                footer={<DrillLink href={contentQueueHref} title={`${t.allQueue} · ${contentQueue.length}`} />}
              >
                <ul className="block-list p3-content-queue">
                  {contentQueue.slice(0, 5).map((row) => (
                    <li
                      className="block-row p3-content-card"
                      key={`${row.provider}:${row.external_id}`}
                    >
                      <ProductThumb photo={row.photo_url} name={row.name} />
                      <div className="block-row-text">
                        <strong title={row.name}>{row.name}</strong>
                        <small title={row.issues.filter(issue => day.role !== "designer" || designIssue(issue.code)).map((issue) => issue.title).join(" · ")}>
                          <MarketplaceTag market={row.provider}/>
                          {" · "}
                          {row.issues.filter(issue => day.role !== "designer" || designIssue(issue.code)).map((issue) => issue.title).join(" · ")}
                        </small>
                      </div>
                      {row.sku_id && (
                        <RowActions>
                          <Button
                            onClick={() =>
                              go(`/factory?sku=${encodeURIComponent(row.sku_id!)}&step=${row.issues.some(issue => designIssue(issue.code)) ? 3 : 2}`)
                            }
                          >
                            {system.openFactory}
                          </Button>
                        </RowActions>
                      )}
                    </li>
                  ))}
                </ul>
                {!contentQueue.length && (
                  <p className="muted">{day.role_data_reason || t.noContent}</p>
                )}
              </Card>
            </ScreenBlock>
          )}
        </>
      )}
      {me.permissions.includes("marketing.read") && (
        <ScreenBlock id="marketing-week" title={marketingCopy.weekTitle} defaultWidth="half">
          <MarketingWeek canWrite={me.permissions.includes("marketing.write")} finance={me.permissions.includes("finance.read")} />
        </ScreenBlock>
      )}
      {me.permissions.includes("marketplace_reports.read") && !me.prefs.pinned_blocks?.some((pin) => pin.block_id === "reports.marketplaces.urgent-replenishment") && (
        <ScreenBlock id="urgent-replenishment" title={marketplaceCopy.urgent} href="/reports?tab=marketplaces&view=replenishment" defaultWidth="half">
          <UrgentMarketplace me={me} go={go} select={select} />
        </ScreenBlock>
      )}
      {pinnedDayBlocks(me)}
      <div className="p3-sync muted small" aria-label={t.sync}>
        {t.sync}:{" "}
        {health.data?.marketplaces.length
          ? health.data.marketplaces.map((row, index) => {
              const problem = syncProblem(row);
              return (
                <span key={row.provider}>
                  {index > 0 && " · "}
                  {t.providersNames[row.provider as keyof typeof t.providersNames] || row.provider} —{" "}
                  {row.last_success_at ? date(row.last_success_at) : row.reason || t.syncMissing}
                  {problem && (
                    <>
                      {" "}
                      <AttentionMark level="critical" title={problem}>{problem}</AttentionMark>
                    </>
                  )}
                </span>
              );
            })
          : t.syncMissing}
      </div>
    </ScreenLayout>
    </>
  );
}
const compactMoney = (n: number) =>
  new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(n);
function Attention({ day, go }: { day: DayData; go: (path: string) => void }) {
  const rows = [
    ...(day.fulfillment_stock_stale
      ? [{ key: "fulfillment_stock", label: p27.attention, count: 1, href: "/supply?tab=warehouse", level: "serious" as AttentionLevel | undefined }]
      : []),
    ...(day.fulfillment_pending
      ? [{ key: "fulfillment", label: ff.pending, count: day.fulfillment_pending, href: "/supply?tab=fulfillment", level: undefined as AttentionLevel | undefined }]
      : []),
    ...day.attention.map((row) => ({
      key: row.key,
      label: row.label,
      count: row.count,
      level: attentionLevel(row.key),
      href: `/products?attention=${encodeURIComponent(row.key === "cost" ? "no_cost" : row.key)}`,
    })),
  ];
  return (
    <Card
      title={t.attention}
      footer={rows.length > 5 ? <DrillLink href="/products" title={t.allSignals} /> : undefined}
    >
      <ul className="block-list">
        {rows.slice(0, 5).map((row) => (
          <li className="block-row" key={row.key} {...attentionProps(row.level)}>
            {row.level ? <AttentionIcon level={row.level} /> : <TriangleAlert size={18} aria-hidden="true" />}
            <span className="block-row-text">
              <span title={row.label} className={row.level ? "attention-text" : undefined} data-attention={row.level}>{row.label}</span>
            </span>
            <span className="row-count"><Badge>{row.count}</Badge></span>
            <RowActions>
              <IconButton
                label={`${t.openSignals}: ${row.label}`}
                onClick={() => go(row.href)}
              >
                <ArrowRight size={16} />
              </IconButton>
            </RowActions>
          </li>
        ))}
      </ul>
      {!rows.length && <p className="muted">{t.noAttention}</p>}
    </Card>
  );
}
const MiniPnl = memo(function MiniPnl({ data }: { data: DayData["pnl"] }) {
  const drill = useDrillDown();
  const rows = data.groups ?? [];
  return (
    <Card
      title={t.pnl}
      className="mini-waterfall"
      aside={
        <Badge tone="warning">
          {t.preliminary} · {data.month}
        </Badge>
      }
      footer={<p className="small muted" title={t.pnlNote}>{t.pnlNote}</p>}
    >
      {rows.some((row) => row.known_value !== null) ? (
        <Suspense fallback={<Skeleton rows={4} />}>
          <Chart
            id="home.pnl"
            onPointClick={() => drill(`/finance?month=${data.month}`)}
            partial={rows.some((row) => !row.complete)}
            reason={data.reason ?? undefined}
            label={t.pnl}
            type="waterfall"
            labels={Object.values(chartCopy.waterfallSteps)}
            axisLabels={Object.values(chartCopy.waterfallSteps)}
            unit={t.million}
            values={rows.map((row) => {
              const v = number(row.known_value);
              return v === null ? null : v / 1e6;
            })}
          />
        </Suspense>
      ) : (
        <p className="section-note">{data.reason || t.noPnl}</p>
      )}
    </Card>
  );
});
