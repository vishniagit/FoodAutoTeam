import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { SectionPurpose } from "../../experience/SectionPurpose";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { FinanceFreshness } from "../finance/FinanceFreshness";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { BlockMenu } from "../../ui/BlockMenu";
import { SwitchOffCandidates } from "../products/SwitchOffCandidates";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense, useState } from "react";
import { TableRows } from "../../ui/TableRows";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Lightbulb } from "lucide-react";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Button,
  Card,
  Kpi,
  PageHeader,
  Select,
  Skeleton,
  Badge,
  EmptyState,
} from "../../ui/primitives";

import { Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import PeriodPicker from "../../ui/PeriodPicker";
import { DrillLink, useScreenState } from "../../experience/Navigation";
import { date } from "../../lib/format";
import { t } from "./copy";
import {
  amount,
  defaults,
  factorWidths,
  queryParams,
  type Filters,
  type Item,
  type TaskContext,
} from "./model";
import { useInsights } from "./queries";
import SearchSeo from "./SearchSeo";
import { adSearchCopy } from "../ads-search/copy";
import Analyses from "./Analyses";
import Anomalies from "../ai/Anomalies";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { ai } from "../ai/copy";
import "./insights.css";
const Chart = lazy(() => import("../../ui/LiveChart"));

function Factors({ item, unit }: { item: Item; unit: string }) {
  return (
    <div className="insight-factors">
      <div className="insight-bar" aria-hidden="true">
        {factorWidths(item).map((f) => (
          <span
            key={f.key}
            className={`insight-segment insight-${f.key} ${Number(f.value) < 0 ? "negative" : ""}`}
            style={{ flexGrow: f.width }}
          />
        ))}
      </div>
      <div className="insight-factor-labels">
        {item.factors.map((f) => (
          <span key={f.key} title={f.reason || f.formula}>
            {f.label} <b>{amount(f.value, unit, true)}</b>
          </span>
        ))}
      </div>
    </div>
  );
}
function SignalChips({ item }: { item: Item }) {
  const selected = [...item.signals]
    .sort((a, b) => Number(b.strength) - Number(a.strength))
    .filter((s) => Object.values(s.values ?? {}).some((v) => v != null))
    .slice(0, 2);
  return (
    <div className="insight-chips">
      {selected.map((s) => (
        <Badge key={s.key}>
          <AttentionLabel signal={s.attention} compact />
          {s.label}
          {s.key === "ads"
            ? ` · ${amount(s.values?.drr_delta, "п.п.", true)}`
            : s.key === "reviews"
              ? ` · ${amount(s.values?.low_delta, "", true)}`
              : s.key === "returns"
                ? ` · ${amount(s.values?.before, "%")} → ${amount(s.values?.now, "%")}`
                : s.key === "traffic"
                  ? ` · ${amount(s.values?.clicks_before)} → ${amount(s.values?.clicks_now)} ${t.clicks}`
                  : s.key === "funnel"
                    ? ` · ${amount(s.values?.to_cart_before, "%")} → ${amount(s.values?.to_cart_now, "%")}`
                    : s.key === "market_price"
                      ? ` · ${amount(s.values?.relative_pct, "%", true)}`
                      : ""}
        </Badge>
      ))}
    </div>
  );
}
function Actions({
  item,
  go,
  create,
  canCreate,
}: {
  item: Item;
  go: (path: string) => void;
  create: (context: TaskContext) => void;
  canCreate: boolean;
}) {
  return (
    <div className="insight-actions">
      {item.actions
        .filter((a) => a.kind !== "task" || canCreate)
        .map((a) => (
          <Button
            key={a.kind}
            onClick={() =>
              a.kind === "task"
                ? create({ sku_id: item.id, title: t.taskTitle(item.name) })
                : go(a.href)
            }
          >
            {a.text}
          </Button>
        ))}
    </div>
  );
}
function ChangeCard({
  item,
  unit,
  open,
  go,
  create,
  canCreate,
}: {
  item: Item;
  unit: string;
  open: () => void;
  go: (path: string) => void;
  create: (context: TaskContext) => void;
  canCreate: boolean;
}) {
  return (
    <BlockMenu title={item.name} evidence={responseEvidence(item)}>
      <article className="insight-product" data-insight={item.id}>
      <button className="insight-product-open" onClick={open}
          title={t.detail}
        >
          {item.photo_url ? (
          <img src={item.photo_url} alt="" loading="lazy" />
        ) : (
          <span className="insight-photo">
            <Lightbulb size={20} />
          </span>
        )}
        <span className="insight-name">
          <strong title={item.name}>{item.name}</strong>
          <small>{item.code}</small>
        </span>
        <span className="insight-amount">
          <strong>{amount(item.delta, unit, true)} <AttentionLabel signal={item.attention} compact /></strong>
          <small>{amount(item.delta_pct, "%", true)}</small>
        </span>
      </button>
      {!item.complete && <Badge tone="warning">{t.partial}</Badge>}
      <Factors item={item} unit={unit} />
      <SignalChips item={item} />
      <Actions item={item} go={go} create={create} canCreate={canCreate} />
      </article>
    </BlockMenu>
  );
}
function Metrics({ items, title,
  tableId,
}: { items: Item[]; title: string; tableId: string;
}) {
  return (
    <Card title={title} blockMenu={{ evidence: responseEvidence(items) }}>
      <div className="insight-table-wrap" tabIndex={0} role="region"
        aria-label={title}
      >
        <TableRows tableId={tableId} caption={title}
          headings={
            <>
              <tr>
              <th>{t.category}</th>
              <th>{t.metric}</th>
              <th>{t.before}</th>
              <th>{t.current}</th>
              <th>{t.delta}</th>
              <th>{t.percent}</th>
            </tr>
            </>
          }
        >
          {items.flatMap((item) => {
              const entries = Object.entries(item.metrics).filter(([key]) =>
                [
                  "revenue_operational",
                  "units",
                  "margin",
                  "returns",
                  "mp_costs",
                  "stock",
                  "rating",
                ].includes(key),
              );
              return entries.map(([key, m], index) => (
                <tr key={`${item.id}-${key}`}>
                  {index === 0 && (
                    <th scope="rowgroup" rowSpan={entries.length}>
                      {item.name}
                    </th>
                  )}
                  <th scope="row">{t.metrics[key] || key}</th>
                  {[m.previous, m.current, m.delta, m.delta_pct].map((v, i) => (
                    <td key={i} className="numeric" data-sort-value={m.reason ? undefined : (v ?? undefined)}
                    title={m.reason || undefined}
                  >
                    {m.reason
                        ? t.noData
                        : amount(v, i === 3 ? "%" : m.unit, i >= 2)}
                    </td>
                  ))}
                </tr>
              ));
            })}
          </TableRows>
      </div>
    </Card>
  );
}
function Explain({ sku, filters }: { sku: string; filters: Filters }) {
  const availability = useAIAvailability("change_explain", t.explain);
  const client = useQueryClient();
  const [job, setJob] = useState<string>();
  const estimate = useQuery({
    queryKey: ["platform", "insights", "estimate"],
    queryFn: () => result(api.GET("/v3/insights/explain/estimate")),
  });
  const history = useQuery({
    queryKey: ["platform", "insights", "explanations", sku, filters],
    queryFn: () =>
      result(
        api.GET("/v3/insights/explain/history/{sku_id}", {
          params: { path: { sku_id: sku }, query: queryParams(filters) },
        }),
      ),
  });
  const status = useQuery({
    queryKey: ["platform", "insights", "explanation", job],
    enabled: !!job,
    queryFn: () =>
      result(
        api.GET("/v3/insights/explain/{job_id}", {
          params: { path: { job_id: job! } },
        }),
      ),
    refetchInterval: (q) =>
      ["queued", "running"].includes(q.state.data?.status ?? "") ? 2000 : false,
  });
  const ask = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/insights/explain", {
          body: {
            sku_id: sku,
            since: filters.period.split(":")[0],
            until: filters.period.split(":")[1],
            compare: filters.compare,
            provider: filters.provider,
            category: filters.category || null,
            request_key: crypto.randomUUID(),
          },
        }),
      ),
    onSuccess: (response) => {
      setJob(response.id);
      void client.invalidateQueries({
        queryKey: ["platform", "insights", "explanations", sku],
      });
    },
  });
  const latest = status.data ?? history.data?.items[0];
  const output = latest?.result as
    | {
        summary?: string;
        factors?: { key: string; text: string }[];
        actions?: { kind: string; text: string }[];
      }
    | undefined;
  return (
    <Card title={t.ai}>
      <div className="stack">
        <p className="muted">
          {t.estimate}: {amount(estimate.data?.estimated_cost, t.budgetUnit)}
        </p>
        <AIAvailabilityNotice availability={availability} />
        {availability.available && estimate.data?.reason && <p>{estimate.data.reason}</p>}
        <Button
          onClick={() => ask.mutate()}
          busy={ask.isPending || ["queued", "running"].includes(latest?.status ?? "")}
          disabled={
            !availability.available || !estimate.data?.ready ||
            ask.isPending ||
            ["queued", "running"].includes(latest?.status ?? "")
          }
        >
          {t.explain}
        </Button>
        {ask.isPending && <AiProgress phase="starting" />}
        {ask.isError && (
          <AiProgress phase="error" error={t.failed} onRetry={availability.available ? () => ask.mutate() : undefined} />
        )}
        {latest && (
          <>
            {["queued", "running", "failed"].includes(latest.status) ? (
              <AiProgress
                phase={aiPhase(latest.status)}
                since={latest.created_at}
                expected={u22.ai.typical}
                error={latest.error}
                onRetry={availability.available ? () => ask.mutate() : undefined}
              />
            ) : (
              <p>
                {t.aiStatus[latest.status] || latest.status} ·{" "}
                {date(latest.finished_at || latest.created_at)}
              </p>
            )}
            {output?.summary && <p>{output.summary}</p>}
            {output?.factors?.map((f) => (
              <p key={f.key}>{f.text}</p>
            ))}
            {output?.actions?.map((a, i) => (
              <p key={i}>{a.text}</p>
            ))}
          </>
        )}
      </div>
    </Card>
  );
}
function Detail({
  sku,
  filters,
  me,
  go,
  create,
  close,
}: {
  sku: string;
  filters: Filters;
  me: Me;
  go: (path: string) => void;
  create: (context: TaskContext) => void;
  close: () => void;
}) {
  const query = useInsights(filters, sku);
  const view = query.data,
    item = view?.sku;
  return (
    <Inspector
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
      title={item?.name || t.detail}
    >
      <QueryState query={query} />
      {view && item && (
        <div className="stack insights-detail">
          <p>
            {date(view.period.since)} — {date(view.period.until)} ·{" "}
            {date(view.previous_period.since)} —{" "}
            {date(view.previous_period.until)}
          </p>
          <strong>{amount(item.delta, view.unit, true)}</strong>
          <Factors item={item} unit={view.unit} />
          {item.notes.map((n, i) => (
            <p className="muted" key={i}>
              {n}
            </p>
          ))}
          <Suspense fallback={<Skeleton rows={4} />}>
            {view.monetary && (
              <Chart
                id="insights-sku-revenue"
                label={t.dailyRevenue}
                values={(view.daily ?? []).map((p) =>
                  p.revenue == null ? null : Number(p.revenue),
                )}
                previousValues={(view.previous_daily ?? []).map((p) =>
                  p.revenue == null ? null : Number(p.revenue),
                )}
                labels={(view.daily ?? []).map((p) => date(p.day))}
                dates={(view.daily ?? []).map((p) => p.day)}
                period={[view.period.since, view.period.until]}
                previousPeriod={[
                  view.previous_period.since,
                  view.previous_period.until,
                ]}
                comparison={filters.compare}
                unit="₽"
              />
            )}
            <Chart
              id="insights-sku-units"
              label={t.dailyUnits}
              values={(view.daily ?? []).map((p) =>
                p.units == null ? null : Number(p.units),
              )}
              previousValues={(view.previous_daily ?? []).map((p) =>
                p.units == null ? null : Number(p.units),
              )}
              labels={(view.daily ?? []).map((p) => date(p.day))}
              dates={(view.daily ?? []).map((p) => p.day)}
              period={[view.period.since, view.period.until]}
              previousPeriod={[
                view.previous_period.since,
                view.previous_period.until,
              ]}
              comparison={filters.compare}
              unit="шт"
            />
            <Chart
              id="insights-sku-stock"
              aggregation="last"
              label={t.dailyStock}
              values={(view.daily ?? []).map((p) =>
                p.stock == null ? null : Number(p.stock),
              )}
              labels={(view.daily ?? []).map((p) => date(p.day))}
              unit="шт"
              reason={
                item.factors.find((f) => f.key === "availability")?.reason ||
                undefined
              }
            />
          </Suspense>
          <Card title={t.factors}>
            <TableRows tableId="insights.factors" caption={t.factors}
              headings={
                <>
                  <tr>
                  <th>{t.factor}</th>
                  <th>{t.contribution}</th>
                </tr>
                </>
              }
            >
              {item.factors.map((f) => (
                  <tr key={f.key}>
                    <th title={f.formula}>
                      {f.label}
                      <small className="insight-formula">{f.formula}</small>
                    </th>
                    <td className="numeric"
                    data-sort-value={
                      f.reason ? undefined : (f.value ?? undefined)
                    }
                    title={f.reason || undefined}
                  >
                    {amount(f.value, view.unit, true)}
                    </td>
                  </tr>
                ))}
              </TableRows>
          </Card>
          <Card title={t.signals}>
            {item.signals.map((s) => (
              <div className="insight-signal" key={s.key}>
                <h3>{s.label}</h3>
                {s.reason && <p className="muted">{s.reason}</p>}
                <dl>
                  {Object.entries(s.values ?? {}).map(([key, value]) => (
                    <div key={key}>
                      <dt>{t.signalValues[key] || key}</dt>
                      <dd><ExplainValue attention={s.attention} request={{
                        source: "work_queue", metric: key, period: view.period, compare: filters.compare,
                        filters: { view: "insight_signal", sku, signal: s.key, provider: filters.provider, category: filters.category || undefined },
                      }}>{amount(value)}</ExplainValue></dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </Card>
          <Explain
            sku={sku}
            filters={{
              ...filters,
              period: `${view.period.since}:${view.period.until}`,
            }}
          />
          <Actions
            item={item}
            go={go}
            create={create}
            canCreate={me.permissions.includes("tasks.write")}
          />
        </div>
      )}
    </Inspector>
  );
}
export default function Insights({
  me,
  go,
  create,
}: {
  me: Me;
  go: (path: string) => void;
  create: (context: TaskContext) => void;
}) {
  const display = displayFilters(useDisplaySettings());
  const [filters, setFilters] = useScreenState<Filters>(
    "filters",
    (params) => ({
      ...defaults,
      ...(display.period ? { period: display.period } : {}),
      ...(display.provider ? { provider: display.provider } : {}),
      ...(display.compare === "previous_period" || display.compare === "previous_year" ? { compare: display.compare } : {}),
      ...(params.get("period") ? { period: params.get("period")! } : {}),
      ...(["all", "wb", "ozon", "ym"].includes(params.get("provider") ?? "") ? { provider: params.get("provider") as Filters["provider"] }
        : {}),
    }),
  );
  const [tab, setTab] = useScreenState("tab", (params) => params.get("tab") === "seo" && me.permissions.includes("sales.read") ? "seo" : params.get("tab") === "anomalies" ? "anomalies" : ["analyses", "proposals"].includes(params.get("tab") ?? "") ? "analyses" : "changes",
  );
  const [sku, setSku] = useState<string | undefined>(
    () => new URLSearchParams(location.search).get("sku") || undefined,
  );
  const query = useInsights(filters, undefined, tab === "changes");
  const view = query.data;
  const set = (patch: Partial<Filters>) => setFilters({ ...filters, ...patch });
  const marked = useAttentionFilter([...(view?.top_growth ?? []), ...(view?.top_decline ?? [])], (item) => !!item.attention);
  const visible = new Set(marked.rows.map((row) => row.id));
  const kpis = [
    "revenue_operational",
    "units",
    "margin",
    "returns",
    "mp_costs",
    "stock",
    "rating",
  ].filter((key) => view?.totals.metrics[key]);
  return (
    <BlockMenu kind="table">
      <ScreenLayout
        page={`insights:${tab}`}
        className="stack insights-screen"
        data-testid="insights"
      >
        <PageHeader title={t.title} subtitle={tab === "seo" ? adSearchCopy.seo : t.subtitle}
          action={<SectionPurpose purpose="report" />} />
        {tab === "changes" && <ScreenBlock id="signals" title={layoutCopy.signals}>
          <SwitchOffCandidates me={me} />
        </ScreenBlock>}
        <Tabs
        value={tab}
        onChange={setTab}
        items={[
          { value: "changes", label: t.overview },
          { value: "analyses", label: t.proposals },
          { value: "anomalies", label: ai.anomalies },
          ...(me.permissions.includes("sales.read") ? [{value: "seo", label: adSearchCopy.seo}] : []),
        ]}
      />
      {tab === "seo" ? <SearchSeo period={filters.period} setPeriod={period => set({ period })} /> : tab === "anomalies" ? (
          <ScreenBlock id="signals-1" title={layoutCopy.signals}>
            <Anomalies me={me} go={go} />
          </ScreenBlock>
        ) : tab === "analyses" ? (
        <Analyses filters={filters} set={set} />
        ) : (
        <>
          <div className="insight-filters">
            <PeriodPicker
              label={t.period}
              mode="period"
              value={filters.period}
              onChange={(period) => set({ period })}
            />
            <Select
              label={t.compare}
              value={filters.compare}
              onChange={(value) =>
                set({ compare: value as Filters["compare"] })
              }
              options={[
                { value: "previous_period", label: t.previous },
                { value: "previous_year", label: t.year },
              ]}
            />
            <Select
              label={t.provider}
              value={filters.provider}
              onChange={(value) =>
                set({ provider: value as Filters["provider"] })
              }
              options={[
                { value: "all", label: t.all },
                { value: "wb", label: "WB" },
                { value: "ozon", label: "Ozon" },
                { value: "ym", label: "Яндекс Маркет" },
              ]}
            />
            <Select
              label={t.category}
              value={filters.category || "all"}
              onChange={(value) =>
                set({ category: value === "all" ? "" : value })
              }
              options={[
                { value: "all", label: t.categories },
                ...(view?.by_category ?? []).map((c) => ({
                  value: c.id,
                  label: c.name,
                })),
              ]}
            />
          </div>
          <QueryState query={query} />
          {query.isPending && (
            <p role="status" className="muted">
              {t.loadingReason}
            </p>
          )}
          {view && (
            <>
              <FinanceFreshness scope="changes" kinds={["sales", "prices"]} providers={filters.provider === "all" ? undefined : [filters.provider]} />
              <AttentionFilter {...marked.controls} />
              {!view.monetary && <p className="muted">{t.noMoney}</p>}
                <ScreenBlock id="summary" title={layoutCopy.summary}>
                  <div className="insight-kpis">
                {kpis.map((key) => {
                  const m = view.totals.metrics[key];
                  return (
                    <Kpi
                      key={key}
                      label={t.metrics[key]}
                      evidence={{ reason: m.reason }}
                      value={
                        <span title={m.reason || undefined}>
                          {m.reason ? t.noData : amount(m.current, m.unit)}
                        </span>
                      }
                      change={
                        m.reason || m.delta_pct == null
                          ? null
                          : Number(m.delta_pct)
                      }
                      hint={
                        (m.reason ? <>{t.metricMissing(key)}{" "}
                          <DrillLink href="/settings?tab=synchronizations" title={t.checkSync} />
                        </> : undefined) ||
                        `${t.delta}: ${amount(m.delta, m.unit, true)}`
                      }
                    />
                  );
                })}
              </div>
                  {view.monetary && <Card><p className="muted small">{t.revenueBasis}{" "}
                    <DrillLink href={`/finance?tab=source&month=${view.period.until.slice(0, 7)}`} title={t.compareProfit} />
                  </p></Card>}
                </ScreenBlock>
                <p className="muted">
                {view.monetary ? t.threshold : t.thresholdUnits}
              </p>
              <div className="insight-columns">
                {(
                  [
                    [t.growth, view.top_growth.filter((item) => visible.has(item.id))],
                    [t.decline, view.top_decline.filter((item) => visible.has(item.id))],
                  ] as [string, Item[]][]
                ).map(([title, items], index) => (
                    <ScreenBlock
                      id={`details-${String(title).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
                      key={title}
                      title={blockTitle(
                        <span className="insight-heading">
                          {index === 0 ? (
                            <ArrowUpRight size={18} />
                          ) : (
                            <ArrowDownRight size={18} />
                          )}{" "}
                          {title}
                        </span>,
                        layoutCopy.details,
                      )}
                    >
                      <Card
                    key={title}
                    title={
                      <span className="insight-heading">
                        {index === 0 ? (
                          <ArrowUpRight size={18} />
                        ) : (
                          <ArrowDownRight size={18} />
                        )}{" "}
                        {title}
                      </span>
                    }
                  >
                    {items.length ? (
                      items.map((item) => (
                        <ChangeCard
                          key={item.id}
                          item={item}
                          unit={view.unit}
                          open={() => setSku(item.id)}
                          go={go}
                          create={create}
                          canCreate={me.permissions.includes("tasks.write")}
                        />
                      ))
                    ) : (
                      <EmptyState title={t.empty} reason={t.emptyReason} />
                    )}
                  </Card>
                    </ScreenBlock>
                  ))}
              </div>
                <ScreenBlock
                  id="registry"
                  title={blockTitle(t.byProvider, layoutCopy.registry)}
                >
                  <Metrics tableId="insights.by-provider" items={view.by_provider} title={t.byProvider} />
                </ScreenBlock>
                <ScreenBlock
                  id="registry-1"
                  title={blockTitle(t.byCategory, layoutCopy.registry)}
                >
                  <Metrics tableId="insights.by-category" items={view.by_category} title={t.byCategory} />
                </ScreenBlock>
                {view.notes.map((n) => (
                <p key={n} className="muted">
                  {n}
                </p>
              ))}
            </>
          )}
        </>
      )}
      {sku && (
        <Detail
          key={`${sku}-${JSON.stringify(filters)}`}
          sku={sku}
          filters={filters}
          me={me}
          go={go}
          create={create}
          close={() => setSku(undefined)}
        />
      )}
      </ScreenLayout>
    </BlockMenu>
  );
}
export function InsightsHome({
  me,
  go,
}: {
  me: Me;
  go: (path: string) => void;
}) {
  const query = useInsights(
    defaults,
    undefined,
    me.permissions.includes("reports.read"),
  );
  if (!me.permissions.includes("reports.read")) return null;
  return (
    <Card
      title={t.changes}
      footer={<DrillLink href="/insights" title={t.openAll} />}
    >
      <div className="insight-columns insight-home">
        {[query.data?.top_growth ?? [], query.data?.top_decline ?? []].map(
          (items, index) => (
            <div key={index}>
              <h3>{index === 0 ? t.growth : t.decline}</h3>
              {items.slice(0, 3).map((item) => (
                <button
                  className="insight-home-row"
                  key={item.id}
                  onClick={() =>
                    go(`/insights?sku=${encodeURIComponent(item.id)}`)
                  }
                >
                  <span title={item.name}>{item.name}</span>
                  <strong>{amount(item.delta, query.data?.unit, true)}</strong>
                  {!item.complete && <small>{t.partial}</small>}
                </button>
              ))}
              {!items.length && (
                <p className="muted">{query.isPending ? t.loading : t.empty}</p>
              )}
            </div>
          ),
        )}
      </div>
    </Card>
  );
}
