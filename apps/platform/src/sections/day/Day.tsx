import Approvals from "../tasks/Approvals";
import { t as newProductsCopy } from "../new-products/copy";
import RevenueBasis from "../../ui/RevenueBasis";
import { lazy, Suspense } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ArrowRight, TriangleAlert } from "lucide-react";
import { api } from "../../api/client";
import { charts as chartCopy } from "../../i18n/charts";
import { p3 as t } from "../../i18n/p3";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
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
      {value == null
        ? t.noData
        : currency
          ? compact
            ? new Intl.NumberFormat("ru-RU", {
                style: "currency",
                currency: "RUB",
                notation: "compact",
                maximumFractionDigits: 2,
              }).format(value)
            : money(value)
          : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
              value,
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
  const providers = day && chartSeries(day.sales.daily, metric);
  const labels =
    day?.sales.daily
      .filter((p) => p.provider === "wb")
      .map((p) => date(p.day)) ?? [];
  const daily = (key: string) =>
    day?.revenue_60d_total
      ?.slice(-30)
      .map((p) => number(p.metrics[key]?.value));
  const period = day
    ? `${date(day.sales.period.since).slice(0, 5)}–${date(day.sales.period.until).slice(0, 5)}`
    : "";
  const profit = day?.pnl.totals.find((row) => row.key === "before_tax");
  return (
    <div className="stack dashboard-gap p3-day">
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
          <section className="day-hero">
            <div>
              <span className="eyebrow">
                <CalendarDays size={16} />
                {date(day.generated_at)}
              </span>
              <h2>
                {t[day.role as "head" | "marketplace_manager" | "designer"] ||
                  t.head}
              </h2>
              <p>{t.dayHint}</p>
            </div>
            <Button onClick={() => go("/tasks")}>{t.myTasks}</Button>
          </section>
          <div className="kpi-grid">
            {allowed("sales") && (
              <>
                {financial && (
                  <Kpi
                    label={t.revenue}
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
                        <RevenueBasis basis="operational" />{" "}
                        {day.sales.current.revenue?.reason || period}
                      </>
                    }
                  />
                )}
                <Kpi
                  label={t.units}
                  value={<Amount measure={day.sales.current.units} />}
                  change={number(day.sales.delta_pct.units?.value)}
                  values={daily("units")}
                  trendLabels={labels}
                  unit={t.units}
                  hint={day.sales.current.units?.reason || period}
                />
                {financial && (
                  <Kpi
                    label={t.average}
                    value={
                      <Amount
                        measure={day.sales.current.average_price}
                        currency
                      />
                    }
                    change={number(day.sales.delta_pct.average_price?.value)}
                    hint={day.sales.current.average_price?.reason || period}
                  />
                )}
                {allowed("tasks") && (
                  <Kpi
                    label={t.overdue}
                    value={day.task_counts.overdue}
                    hint={
                      <button
                        className="text-link"
                        onClick={() => go("/tasks")}
                      >
                        {t.totalTasks}: {day.task_counts.total}
                      </button>
                    }
                  />
                )}
                <Kpi
                  label={t.returns}
                  value={<Amount measure={day.sales.current.returns} />}
                  change={number(day.sales.delta_pct.returns?.value)}
                  hint={day.sales.current.returns?.reason || period}
                />
              </>
            )}
            {financial && (
              <Kpi
                label={t.profit}
                value={
                  profit?.amount != null
                    ? new Intl.NumberFormat("ru-RU", {
                        style: "currency",
                        currency: "RUB",
                        notation: "compact",
                        maximumFractionDigits: 2,
                      }).format(Number(profit.amount))
                    : profit?.draft_amount != null
                      ? new Intl.NumberFormat("ru-RU", {
                          style: "currency",
                          currency: "RUB",
                          notation: "compact",
                          maximumFractionDigits: 2,
                        }).format(Number(profit.draft_amount))
                      : t.noData
                }
                hint={
                  profit?.preliminary
                    ? `${t.preliminary} · ${t.known} · ${day.pnl.month}`
                    : day.pnl.reason || day.pnl.month
                }
              />
            )}
            {allowed("content") && (
              <Kpi
                label={t.content}
                value={
                  day.role_data_reason ? t.noData : day.content_queue.length
                }
                hint={day.role_data_reason || t.content}
              />
            )}
            {allowed("tasks") && !allowed("sales") && (
              <Kpi
                label={t.overdue}
                value={day.task_counts.overdue}
                hint={t.totalTasks + ": " + day.task_counts.total}
              />
            )}
            {allowed("reviews") && (
              <Kpi
                label={t.reviews}
                value={day.unanswered_reviews ?? t.noData}
                hint={day.reviews_reason || t.reviews}
              />
            )}
          </div>
          {allowed("sales") && trend && providers && (
            <>
              <div className="dashboard-main">
                <Card title={financial ? t.revenue60 : t.units}>
                  <Suspense fallback={<Skeleton rows={5} />}>
                    <Chart
                      id="home.trend"
                      label={financial ? t.revenue60 : t.units}
                      labels={trend.map((p) => date(p.day))}
                      values={trend.map((p) => {
                        const value = number(p.metrics[metric]?.value);
                        return value === null
                          ? null
                          : value / (financial ? 1000 : 1);
                      })}
                      unit={financial ? t.thousand : chartCopy.units}
                    />
                  </Suspense>
                </Card>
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
                              <small>{t.eightWeeks}</small>
                            </div>
                            <Sparkline
                              id={`home.mover.${row.id}`}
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
              </div>
              <div className="dashboard-main">
                <Card title={t.providers}>
                  <Suspense fallback={<Skeleton rows={5} />}>
                    <Chart
                      id="home.providers"
                      label={t.providers}
                      values={providers.series[0].values}
                      labels={providers.days.map(date)}
                      series={providers.series.map((s) => ({
                        ...s,
                        values: s.values.map((v) =>
                          v === null ? null : v / (financial ? 1000 : 1),
                        ),
                      }))}
                      unit={financial ? t.thousand : chartCopy.units}
                    />
                  </Suspense>
                </Card>
                {financial && <MiniPnl data={day.pnl} />}
              </div>
            </>
          )}
          {allowed("content") && (
            <Card title={t.content}>
              <div className="p3-content-queue">
                {day.content_queue.map((row) => (
                  <div
                    className="p3-content-card"
                    key={`${row.provider}:${row.external_id}`}
                  >
                    <ProductThumb photo={row.photo_url} name={row.name} />
                    <div>
                      <strong>{row.name}</strong>
                      <small className="muted">
                        {t.providersNames[
                          row.provider as keyof typeof t.providersNames
                        ] || row.provider}{" "}
                        · {row.external_id}
                      </small>
                      {row.issues.map((issue) => (
                        <p className="small" key={issue.code}>
                          {issue.title}
                        </p>
                      ))}
                    </div>
                    {row.sku_id && (
                      <Button
                        onClick={() =>
                          select({
                            kind: "product",
                            id: row.sku_id!,
                            title: row.name,
                          })
                        }
                      >
                        {t.related}
                      </Button>
                    )}
                  </div>
                ))}
              </div>
              {!day.content_queue.length && (
                <p className="muted">{day.role_data_reason || t.noContent}</p>
              )}
            </Card>
          )}
          {allowed("tasks") && (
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
          )}
          <Approvals/>
          {allowed("decisions") && (
            <Actions me={me} decisions={day.decisions} />
          )}
          {allowed("attention") && financial && <Attention day={day} go={go} />}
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
    </div>
  );
}
function Attention({ day, go }: { day: DayData; go: (path: string) => void }) {
  return (
    <Card title={t.attention}>
      <ul className="live-list">
        {day.attention.map((row) => (
          <li key={row.key}>
            <TriangleAlert size={18} aria-hidden="true" />
            <span className="grow">{row.label}</span>
            <Badge>{row.count}</Badge>
            <Button
              variant="ghost"
              aria-label={`${t.openSignals}: ${row.label}`}
              onClick={() => go("/products?attention=true")}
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
function MiniPnl({ data }: { data: DayData["pnl"] }) {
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
            partial={rows.some((row) => !row.complete)}
            reason={data.reason ?? undefined}
            label={t.pnl}
            type="waterfall"
            labels={[...t.pnlGroups]}
            axisLabels={[...t.pnlGroups]}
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
}
