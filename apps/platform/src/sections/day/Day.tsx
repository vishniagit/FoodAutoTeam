<<<<<<< HEAD
import { ff } from "../supply/fulfillment-copy";
||||||| d70083f
=======
import { designIssue } from "../factory/queue-view";
import { system } from "../../i18n/system";
import { MarketplaceTag } from "../../ui/primitives";
>>>>>>> platform/F6a
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { chartDestination } from "../../experience/chart-destination";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { AnimatedNumber } from "../../ui/AnimatedNumber";
import Approvals from "../tasks/Approvals";
import { t as newProductsCopy } from "../new-products/copy";
import RevenueBasis from "../../ui/RevenueBasis";
import { lazy, memo, Suspense, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, TriangleAlert } from "lucide-react";
import { api } from "../../api/client";
import { charts as chartCopy } from "../../i18n/charts";
import { p3 as t } from "../../i18n/p3";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  PageHeader,
  Badge,
  Button,
  Card,
  Kpi,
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
import { ProductThumb } from "./ProductThumb";
import "./day.css";
import "../tasks/tasks.css";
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
  me,
  select,
  go,
}: {
  me: Me;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const drill = useDrillDown();
  const query = useQuery({
    queryKey: ["platform", "myday"],
    queryFn: () => result(api.GET("/v3/myday")),
  });
  const health = useQuery({
    queryKey: ["platform", "health"],
    queryFn: () => result(api.GET("/v3/health")),
  });
  const day = query.data;
  const allowed = (block: DayData["visible_blocks"][number]) =>
    day?.visible_blocks.includes(block);
  const financial = allowed("finance");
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

  return (
    <>
      <PageHeader title={t.day} subtitle={day ? `${date(day.generated_at)} · ${system.dayHints[day.role as keyof typeof system.dayHints] ?? t.dayHint}` : ""} action={day && <div className="row">
        <Button onClick={() => go("/tasks?scope=mine")}>{t.myTasks}</Button>
        {day.decisions.length > 0 && <Button onClick={() => document.querySelector('[data-block="decisions"]')?.scrollIntoView({behavior: "smooth"})}>{t.decisions} · {day.decisions.length}</Button>}
      </div>}/>
    <ScreenLayout page="home" className="stack dashboard-gap p3-day">
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {day && (
        <>
          {day.new_products && day.new_products.count > 0 && (
            <Card
              title={newProductsCopy.newProductDecisions}
              aside={
                <Button onClick={() => go(day.new_products!.href)}>
                  {newProductsCopy.open}
                </Button>
              }
            >
              <strong>{day.new_products.count}</strong>
            </Card>
          )}
          <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
            <div className="kpi-grid">
              {allowed("sales") && (
                <>
                  {financial && (
                    <Kpi
                      label={t.revenue} navigate={go} href={salesHref}
                      value={
                        <Amount
                          measure={day.sales.current.revenue}
                          currency
                          compact
                        />
                      }
                      change={number(day.sales.delta_pct.revenue?.value)}
                      values={daily("revenue")}
                      trendLabels={labels}
                      hint={
                        <>
                          <DrillLink
                            href={salesHref}
                            title={t.revenue}
                            className="p23-kpi-link"
                          />
                          <RevenueBasis basis="operational" />{" "}
                          {day.sales.current.revenue?.reason || period}
                        </>
                      }
                    />
                  )}
                  <Kpi
                    label={t.units} navigate={go} href={salesHref}
                    value={<Amount measure={day.sales.current.units} />}
                    change={number(day.sales.delta_pct.units?.value)}
                    values={daily("units")}
                    trendLabels={labels}
                    unit={t.units}
                    hint={
                      <>
                        <DrillLink href={salesHref} title={t.units} />
                        {day.sales.current.units?.reason || period}
                      </>
                    }
                  />
                  {financial && (
                    <Kpi
                      label={t.average} navigate={go} href={salesHref}
                      value={
                        <Amount
                          measure={day.sales.current.average_price}
                          currency
                        />
                      }
                      change={number(day.sales.delta_pct.average_price?.value)}
                      hint={
                        <>
                          <DrillLink href={salesHref} title={t.average} />
                          {day.sales.current.average_price?.reason || period}
                        </>
                      }
                    />
                  )}
                  {allowed("tasks") && (
                    <Kpi
                      label={system.overdueAccessible} navigate={go} href={"/tasks?overdue=true"}
                      value={day.task_counts.overdue}
                      hint={
                        <button
                          className="text-link"
                          onClick={() => go("/tasks?overdue=true")}
                        >
                          {t.totalTasks}: {day.task_counts.total}
                        </button>
                      }
                    />
                  )}
                  <Kpi
                    label={t.returns} navigate={go} href={salesHref}
                    value={<Amount measure={day.sales.current.returns} />}
                    change={number(day.sales.delta_pct.returns?.value)}
                    hint={
                      <>
                        <DrillLink href={salesHref} title={t.returns} />
                        {day.sales.current.returns?.reason || period}
                      </>
                    }
                  />
                </>
              )}
              {financial && (
                <Kpi
                  label={t.profit} navigate={go} href={`/finance?tab=pnl&month=${day.pnl.month}`}
                  value={
                    profitAmount === null ? (
                      t.noData
                    ) : (
                      <AnimatedNumber
                        scope="kpi"
                        value={profitAmount}
                        format={(value) =>
                          new Intl.NumberFormat("ru-RU", {
                            style: "currency",
                            currency: "RUB",
                            notation: "compact",
                            maximumFractionDigits: 2,
                          }).format(value)
                        }
                      />
                    )
                  }
                  hint={
                    <>
                      <DrillLink
                        href={`/finance?tab=pnl&month=${day.pnl.month}`}
                        title={t.pnl}
                      />
                      {profit?.preliminary
                        ? `${t.preliminary} · ${t.known} · ${day.pnl.month}`
                        : day.pnl.reason || day.pnl.month}
                    </>
                  }
                />
              )}
              {allowed("content") && (
                <Kpi
                  label={t.content} navigate={go} href={contentQueueHref}
                  value={
                    day.role_data_reason ? t.noData : contentQueue.length
                  }
                  hint={
                    <DrillLink
                      href={contentQueueHref}
                      title={day.role_data_reason || t.content}
                    />
                  }
                />
              )}
              {allowed("tasks") && !allowed("sales") && (
                <Kpi
                  label={system.overdueAccessible} navigate={go} href={"/tasks?overdue=true"}
                  value={day.task_counts.overdue}
                  hint={
                    <DrillLink
                      href="/tasks?overdue=true"
                      title={`${t.totalTasks}: ${day.task_counts.total}`}
                    />
                  }
                />
              )}
              {allowed("reviews") && (
                <Kpi
                  label={t.reviews} navigate={go} href={"/feedback?unanswered=true"}
                  value={day.unanswered_reviews ?? t.noData}
                  hint={
                    <DrillLink
                      href="/feedback?unanswered=true"
                      title={day.reviews_reason || t.reviews}
                    />
                  }
                />
              )}
            </div>
          </ScreenBlock>
          {allowed("tasks") && (
            <ScreenBlock id="tasks" title={motionCopy.blockTitles.tasks}>
              <Card
                title={t.myTasks}
                aside={
                  <Button variant="ghost" onClick={() => go("/tasks?scope=mine")}>
                    {t.tasks} · {day.tasks.total}
                  </Button>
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
          <ScreenBlock id="approvals" title={motionCopy.blockTitles.approvals}>
            <Approvals />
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
                title={motionCopy.blockTitles.trend}
                defaultWidth="half"
              >
                <Card
                  title={financial ? t.revenue60 : t.units}
                  aside={<DrillLink href={trendHref} title={motionCopy.open} />}
                >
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
                id="movers"
                title={motionCopy.blockTitles.movers}
                defaultWidth="half"
              >
                {financial ? (
                  <Card title={t.movers}>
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
                              <small>{chartCopy.moversMetric}</small>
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
                    {day.movers.reason && (
                      <p className="muted">{day.movers.reason}</p>
                    )}
                  </Card>
                ) : (
                  <Attention day={day} go={go} />
                )}
              </ScreenBlock>
              <ScreenBlock
                id="providers"
                title={motionCopy.blockTitles.providers}
                defaultWidth="half"
              >
                <Card
                  title={t.providers}
                  aside={
                    <span className="p23-inline-actions">
                      {(["wb", "ozon", "ym"] as const).map((provider) => (
                        <DrillLink
                          key={provider}
                          href={salesHref.replace("provider=all", `provider=${provider}`)}
                          title={t.providersNames[provider]}
                        />
                      ))}
                    </span>
                  }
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
                  id="pnl"
                  title={motionCopy.blockTitles.pnl}
                  defaultWidth="half"
                >
                  <MiniPnl data={day.pnl} />
                </ScreenBlock>
              )}
            </>
          )}
          {allowed("content") && (
            <ScreenBlock id="content" title={motionCopy.blockTitles.content}>
              <Card title={day.role === "designer" ? system.designQueue : t.content} aside={<Button variant="ghost" onClick={() => go(contentQueueHref)}>{system.all(contentQueue.length)}</Button>}>
                <div className="p3-content-queue">
                  {contentQueue.slice(0, 5).map((row) => (
                    <div
                      className="p3-content-card"
                      key={`${row.provider}:${row.external_id}`}
                    >
                      <ProductThumb photo={row.photo_url} name={row.name} />
                      <div>
                        <strong>{row.name}</strong>
                        <small className="muted">
                          <MarketplaceTag market={row.provider}/>
                        </small>
                        {row.issues.filter(issue => day.role !== "designer" || designIssue(issue.code)).map((issue) => (
                          <p className="small" key={issue.code}>
                            {issue.title}
                          </p>
                        ))}
                      </div>
                      {row.sku_id && (
                        <Button
                          onClick={() =>
                            go(`/factory?sku=${encodeURIComponent(row.sku_id!)}&step=${row.issues.some(issue => designIssue(issue.code)) ? 3 : 2}`)
                          }
                        >
                          {system.openFactory}
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
                {!contentQueue.length && (
                  <p className="muted">{day.role_data_reason || t.noContent}</p>
                )}
              </Card>
            </ScreenBlock>
          )}
<<<<<<< HEAD
          {allowed("tasks") && (
            <ScreenBlock id="tasks" title={motionCopy.blockTitles.tasks}>
              <Card
                title={t.myTasks}
                aside={
                  <Button variant="ghost" onClick={() => go("/tasks")}>
                    {t.tasks} · {day.tasks.total}
                  </Button>
                }
              >
                {day.tasks.items.map((task) => (
                  <TaskRow key={task.id} task={task} select={select} />
                ))}
                {!day.tasks.items.length && (
                  <p className="muted">{t.noTasksHint}</p>
                )}
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="approvals" title={motionCopy.blockTitles.approvals}>
            <Approvals />
          </ScreenBlock>
          {allowed("decisions") && (
            <ScreenBlock
              id="decisions"
              title={motionCopy.blockTitles.decisions}
            >
              <Actions me={me} decisions={day.decisions} />
            </ScreenBlock>
          )}
          {allowed("attention") && (financial || !!day.fulfillment_pending) && (
||||||| d70083f
          {allowed("tasks") && (
            <ScreenBlock id="tasks" title={motionCopy.blockTitles.tasks}>
              <Card
                title={t.myTasks}
                aside={
                  <Button variant="ghost" onClick={() => go("/tasks")}>
                    {t.tasks} · {day.tasks.total}
                  </Button>
                }
              >
                {day.tasks.items.map((task) => (
                  <TaskRow key={task.id} task={task} select={select} />
                ))}
                {!day.tasks.items.length && (
                  <p className="muted">{t.noTasksHint}</p>
                )}
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="approvals" title={motionCopy.blockTitles.approvals}>
            <Approvals />
          </ScreenBlock>
          {allowed("decisions") && (
            <ScreenBlock
              id="decisions"
              title={motionCopy.blockTitles.decisions}
            >
              <Actions me={me} decisions={day.decisions} />
            </ScreenBlock>
          )}
          {allowed("attention") && financial && (
=======
          {allowed("attention") && financial && (
>>>>>>> platform/F6a
            <ScreenBlock
              id="attention"
              title={motionCopy.blockTitles.attention}
            >
              <Attention day={day} go={go} />
            </ScreenBlock>
          )}
        </>
      )}
      <div className="p3-sync muted small" aria-label={t.sync}>
        {t.sync}:{" "}
        {health.data?.marketplaces
          .map(
            (row) =>
              `${t.providersNames[row.provider as keyof typeof t.providersNames] || row.provider} — ${row.last_success_at ? date(row.last_success_at) : row.reason || t.syncMissing}`,
          )
          .join(" · ") || t.syncMissing}
      </div>
    </ScreenLayout>
    </>
  );
}
function Attention({ day, go }: { day: DayData; go: (path: string) => void }) {
  return (
    <Card title={t.attention}>
      <ul className="live-list">
        {!!day.fulfillment_pending && <li><TriangleAlert size={18} aria-hidden="true" /><span className="grow">{ff.pending}</span><Badge>{day.fulfillment_pending}</Badge><Button variant="ghost" onClick={() => go("/supply?tab=fulfillment")}>{ff.open}</Button></li>}
        {day.attention.map((row) => (
          <li key={row.key}>
            <TriangleAlert size={18} aria-hidden="true" />
            <span className="grow">{row.label}</span>
            <Badge>{row.count}</Badge>
            <Button
              variant="ghost"
              aria-label={`${t.openSignals}: ${row.label}`}
              onClick={() => go(`/products?attention=${encodeURIComponent(row.key === "cost" ? "no_cost" : row.key)}`)}
            >
              <ArrowRight size={16} />
            </Button>
          </li>
        ))}
      </ul>
      {!day.attention.length && <p className="muted">{t.noAttention}</p>}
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
      <p className="small muted waterfall-note">{t.pnlNote}</p>
    </Card>
  );
});
