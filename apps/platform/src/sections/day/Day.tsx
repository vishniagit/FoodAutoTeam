import { lazy, Suspense } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import { api } from "../../api/client";
import { p3 as t } from "../../i18n/p3";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, Kpi, Skeleton } from "../../ui/primitives";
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
const Chart = lazy(() => import("./Chart"));
function Amount({
  measure,
  currency = false,
}: {
  measure: Measure | undefined;
  currency?: boolean;
}) {
  const value = number(measure?.value);
  return (
    <span title={measure?.reason || undefined}>
      {value == null
        ? t.noData
        : currency
          ? money(value)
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
  const trend = day && chartSeries(day.revenue_60d, metric);
  const providers = day && chartSeries(day.sales.daily, metric);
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
                      <Amount measure={day.sales.current.revenue} currency />
                    }
                    change={number(day.sales.delta_pct.revenue?.value)}
                    hint={
                      day.sales.current.revenue?.reason ||
                      `${date(day.sales.period.since)} — ${date(day.sales.period.until)}`
                    }
                  />
                )}
                <Kpi
                  label={t.units}
                  value={<Amount measure={day.sales.current.units} />}
                  change={number(day.sales.delta_pct.units?.value)}
                  hint={
                    day.sales.current.units?.reason ||
                    `${date(day.sales.period.since)} — ${date(day.sales.period.until)}`
                  }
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
                    hint={day.sales.current.average_price?.reason || t.period}
                  />
                )}
                <Kpi
                  label={t.returns}
                  value={<Amount measure={day.sales.current.returns} />}
                  change={number(day.sales.delta_pct.returns?.value)}
                  hint={day.sales.current.returns?.reason || t.period}
                />
              </>
            )}
            {allowed("tasks") && (
              <Kpi
                label={t.overdue}
                value={day.task_counts.overdue}
                hint={
                  <button className="text-link" onClick={() => go("/tasks")}>
                    {t.totalTasks}: {day.task_counts.total}
                  </button>
                }
              />
            )}
            {financial && (
              <Kpi
                label={t.profit}
                value={
                  profit?.amount != null
                    ? money(Number(profit.amount))
                    : profit?.draft_amount != null
                      ? money(Number(profit.draft_amount))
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
                      label={financial ? t.revenue60 : t.units}
                      labels={trend.days.map(date)}
                      series={trend.series}
                      unit={financial ? t.rubles : t.units}
                    />
                  </Suspense>
                </Card>
                {financial ? (
                  <Card title={t.movers}>
                    {(["growing", "falling"] as const).map((direction) => (
                      <div key={direction} className="p3-movers">
                        <h3>{t[direction]}</h3>
                        {day.movers[direction].slice(0, 5).map((row) => (
                          <button
                            key={row.id}
                            className="p3-mover"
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
                            <span>
                              {row.name}
                              <small className="muted">{row.code}</small>
                            </span>
                            <strong>
                              <Amount measure={row.delta} currency />
                            </strong>
                          </button>
                        ))}
                      </div>
                    ))}
                    {day.movers.reason && (
                      <p className="muted">{day.movers.reason}</p>
                    )}
                  </Card>
                ) : (
                  <Attention day={day} />
                )}
              </div>
              <div className="dashboard-main">
                <Card title={t.providers}>
                  <Suspense fallback={<Skeleton rows={5} />}>
                    <Chart
                      label={t.providers}
                      labels={providers.days.map(date)}
                      series={providers.series}
                      unit={financial ? t.rubles : t.units}
                    />
                  </Suspense>
                </Card>
                {financial && <MiniPnl month={day.pnl.month} />}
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
          {allowed("decisions") && (
            <Actions me={me} decisions={day.decisions} />
          )}
          {allowed("attention") && financial && <Attention day={day} />}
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
function Attention({ day }: { day: DayData }) {
  return (
    <Card title={t.attention}>
      <ul className="live-list">
        {day.attention.map((row) => (
          <li key={row.key}>
            <span>{row.label}</span>
            <Badge>{row.count}</Badge>
          </li>
        ))}
      </ul>
      {!day.attention.length && <p className="muted">{t.noAttention}</p>}
    </Card>
  );
}
function MiniPnl({ month }: { month: string }) {
  const query = useQuery({
    queryKey: ["platform", "finance", "p3-mini", month],
    queryFn: () =>
      result(api.GET("/v3/pnl", { params: { query: { months: month } } })),
  });
  const data = query.data?.months[0];
  const total = data?.totals.find((row) => row.key === "before_tax");
  const rows = data?.waterfall.filter((row) => row.amount != null) || [];
  const complete = rows.length > 0 && total?.draft_amount != null;
  return (
    <Card
      title={t.pnl}
      className="mini-waterfall"
      aside={
        <Badge tone="warning">
          {t.preliminary} · {month}
        </Badge>
      }
    >
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {data && complete && (
        <Suspense fallback={<Skeleton rows={4} />}>
          <Chart
            label={t.pnl}
            waterfall
            labels={[...rows.map((row) => row.label), t.profit]}
            series={[
              {
                id: "wb",
                label: t.pnl,
                values: [
                  ...rows.map((row) => number(row.amount)),
                  number(total?.draft_amount),
                ],
              },
            ]}
          />
        </Suspense>
      )}
      {data && !complete && <p className="muted">{t.noPnl}</p>}
      {data && (
        <dl className="live-facts">
          {data.totals
            .filter((row) => ["net_revenue", "before_tax"].includes(row.key))
            .map((row) => (
              <div key={row.key}>
                <dt>{row.label}</dt>
                <dd>
                  {row.amount == null
                    ? `${t.known}: ${row.draft_amount == null ? t.noData : money(Number(row.draft_amount))}`
                    : money(Number(row.amount))}
                </dd>
              </div>
            ))}
        </dl>
      )}
    </Card>
  );
}
