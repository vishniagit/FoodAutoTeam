import { calculations as parameters } from "../settings/calculation-copy";
import { ParameterLink } from "../settings/ParameterLink";
import { LossValue, lossHint, lossRequest } from "../products/LostRevenue";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { attentionOf } from "../../explain/model";
import { snapshotPeriod, kpiAttention } from "../../explain/screen";
import { layoutCopy } from "../../experience/layout-copy";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { a7 } from "../insights/analyses-copy";
import { ForecastSummary } from "./ForecastSummary";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { p23 as motionCopy } from "../../i18n/p23";
import { p20 } from "../../i18n/p20";
import { Suspense } from "react";
import { type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import { Badge, Button, Card, EmptyState, Kpi, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import { DateValue, State, Value, numeric, record, text } from "../../ui/Operations";
import { stale, type Tab } from "./model";
import { OrderComposer } from "./ProcurementOrders";
import { StockReceipt } from "../settings/OnecStatus";
import { p27 } from "../../i18n/p27";
import { charts as chartCopy } from "../../i18n/charts";
import { Skeleton } from "../../ui/primitives";
import { Chart } from "./Supply";
import { useSupplyView } from "./useSupplyView";
import { Warehouse } from "./Warehouse";

export function SupplyView({
  tab,
  me,
  search,
  provider,
  days,
  select,
  focus,
}: {
  tab: Tab;
  me: Me;
  search: string;
  provider: "all" | "wb" | "ozon" | "ym";
  days: number;
  select: (item: SearchItem) => void;
  focus: string;
}) {
  const {
    threshold,
    ending,
    setThreshold,
    setEnding,
    period,
    query,
    sort,
    setSort,
    selected,
    setSelected,
    dialog,
    setDialog,
    quantities,
    setQuantities,
    data,
    sourceRows,
    allRows,
    finance,
    lossSummary,
    lossLabel,
    stockoutDays,
    marked,
    visible,
    since,
    until,
    asOf,
    stockUnits,
    chartRows,
    canTask,
    columns,
  } = useSupplyView({ tab, me, search, provider, days, select, focus });
  return (
    <ScreenLayout
      page={`supply-${tab}`}
      evidence={responseEvidence(query.data)}
      data-p12-tab={tab}
      className="stack dashboard-gap"
    >
      <State query={query} />
      {query.data && (
        <>
          <div className="row-between p12-wrap">
            <div className="row p12-wrap">
              <span className="muted">
                {t.sourceDate}:{" "}
                <DateValue
                  value={
                    data.as_of ?? data.until ?? data.today ?? data.updated_at
                  }
                />
              </span>
              {Boolean(data.updated_at) && stale(data.updated_at, 2) && (
                <Badge tone="serious">{t.stale}</Badge>
              )}
            </div>
            <Button
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              {t.refresh}
            </Button>
          </div>
          {sourceRows.length > 0 && (
            <div className="p12-sources">
              {sourceRows.map((source, i) => (
                <span key={i}>
                  {text(source.name)} · <DateValue value={source.updated_at} />
                  {(stale(source.updated_at, 2) || source.error === true) && (
                    <Badge tone={source.error === true ? "danger" : "serious"}>{t.stale}</Badge>
                  )}
                </span>
              ))}
            </div>
          )}
          {["replenishment", "stock", "turnover"].includes(tab) && <SourceFreshness kinds={["stock", "fulfillment"]} />}
          <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
            <div className="kpi-grid" data-count={lossSummary ? 4 : 3}>
              <Kpi
                hint={t.sourceDate}
                label={t.count}
                value={<Value value={allRows.length} />}
              />
              <Kpi
                hint={t.snapshot}
                label={tab === "replenishment" ? t.needsCheck : t.stock}
                attention={tab === "stock" ? kpiAttention(data.attention) : undefined}
                explain={tab === "stock" && asOf && stockUnits !== null ? {
                  source: "supply",
                  metric: "stock",
                  period: snapshotPeriod(asOf),
                  filters: { view: "stock", provider, displayed: String(stockUnits) },
                } : undefined}
                value={
                  <Value
                    reason={query.data.reason}
                    value={
                      tab === "replenishment"
                        ? allRows.filter((r) => r.quantity == null || r.reason)
                            .length
                        : (data.units ??
                          record(data.totals).stock ??
                          record(data.summary).ok)
                    }
                  />
                }
              />
              {lossSummary && <Kpi label={lossLabel} hint={<>{lossHint(lossSummary.total, finance)}{" "}
                <ParameterLink parameter="products.lost_days" label={lossLabel} /></>}
                explain={finance && lossSummary.total.amount.value != null
                  ? lossRequest(lossSummary.period, { surface: "supply", provider }) : undefined}
                attention={kpiAttention(lossSummary.total.attention)}
                value={<LossValue value={lossSummary.total} finance={finance} marked={false} />} />}
              <Kpi
                label={t.selected}
                value={<Value value={selected.length} />}
              />
            </div>
          </ScreenBlock>
          {tab === "replenishment" && (
            <>
              {record(data.warehouse_freshness).stock_fresh === false && (
                <p role="alert">
                  {p27.stalePlan}{" "}
                  <a className="p27-link" href="/settings/onec">
                    {p27.update}
                  </a>
                </p>
              )}
              {record(data.warehouse_freshness).status === "warning" && (
                <p role="status">
                  {text(record(data.warehouse_freshness).reason)}
                </p>
              )}
              <StockReceipt value={data.warehouse_freshness} />
              <Toolbar>
                <Select
                  label={t.sort}
                  value={sort}
                  onChange={setSort}
                  options={[
                    { value: "urgency", label: t.urgency },
                    { value: "name", label: t.byName },
                  ]}
                />
                {canTask && (
                  <Button
                    variant="primary"
                    disabled={
                      !selected.length ||
                      allRows.some(
                        (r) =>
                          selected.includes(text(r.id)) &&
                          r.stock_fresh === false,
                      )
                    }
                    onClick={() => setDialog(true)}
                  >
                    {p20.copy178}
                    {selected.length}
                  </Button>
                )}
                <span className="muted">{t.maxSelection}</span>
              </Toolbar>
            </>
          )}
          {tab === "replenishment" && (
            <>
              <Button aria-pressed={ending} onClick={() => setEnding(!ending)}>
                {a7.ending(stockoutDays)}
              </Button>
              <p className="muted">{a7.endingHint} <ParameterLink parameter="supply.stockout_days" label={a7.ending(stockoutDays)} /></p>
              {me.permissions.includes("sales.read") && me.permissions.includes("catalog.read") && (
                <ScreenBlock id="forecast" title={layoutCopy.forecast}>
                  <ForecastSummary period={period} provider={provider} />
                </ScreenBlock>
              )}
            </>
          )}
          {tab === "turnover" && (
            <>
              <Select
                label={a7.threshold} value={String(threshold)}
                onChange={(v) => setThreshold(Number(v))}
                options={[60, 90, 120, 180].map((n) => ({
                  value: String(n),
                  label: String(n),
                }))}
              />
              <p className="muted">{text(data.reason)}</p>
              {me.permissions.includes("finance.read") && (
                <Kpi label={a7.frozen} value={<Value value={data.frozen_value} currency />}
                  hint={text(data.reason)}
                  attention={kpiAttention(data.attention)}
                  explain={typeof since === "string" && typeof until === "string" ? {
                    source: "supply", metric: "frozen_value", period: { since, until },
                    filters: { view: "turnover", provider, threshold },
                  } : undefined}
                />
              )}
            </>
          )}
          {tab === "stuck" && <p className="muted">
            {numeric(data.price_days) != null ? parameters.window(numeric(data.price_days)!) : t.valueHint}{" "}
            <ParameterLink parameter="stock.stuck_price_days" label={t.valueHint} />
          </p>}
          {data.has_more === true && <p role="status">{t.partialList}</p>}
          {["stock", "turnover"].includes(tab) && (
            <ScreenBlock id="chart" title={chartCopy.stock}>
              <Card title={chartCopy.stock}>
              <Suspense fallback={<Skeleton rows={5} />}>
                <Chart
                  id={`supply.${tab}`}
                  type="bar"
                  label={chartCopy.stock}
                  labels={chartRows.map((r, i) =>
                    text(r.name ?? r.sku_name ?? r.code, String(i + 1)),
                  )}
                  values={chartRows.map((r) =>
                    numeric(r.available ?? r.stock ?? r.quantity),
                  )}
                  unit={chartCopy.units}
                  basis={chartCopy.stockBasis}
                  pointAttention={(point) => attentionOf(chartRows[Number(point.pointId)]?.attention)}
                  partial={data.has_more === true || tab === "stock" && chartRows.some((row) => row.quantity_complete === false)}
                />
              </Suspense>
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="registry" title={t.tabs[tab]}>
            <Card title={t.tabs[tab]}>
              <AttentionFilter {...marked.controls} />
              {visible.length ? (
                <DataTable tableId={`supply.${tab}`} defaultWrap={2}
                  defaultVisible={
                    tab === "replenishment" ? [
                          "select",
                          "name",
                          "available",
                          "lost_revenue",
                          "incoming",
                          "daily",
                          "days_stock",
                          "quantity",
                          "amount",
                          "supplier_name",
                          "actions",
                        ]
                      : undefined
                  }
                  caption={t.tabs[tab]}
                  data={visible}
                  columns={columns}
                  virtual={visible.length > 40}
                />
              ) : (
                <EmptyState
                  title={t.empty}
                  reason={
                    search ? t.noMatches : (query.data.reason ?? t.emptyReason)
                  }
                />
              )}
            </Card>
          </ScreenBlock>
          {tab === "stock" && (
            <ScreenBlock
              id="warehouse"
              title={motionCopy.blockTitles.warehouse}
            >
              <Warehouse search={search} select={select} me={me} embedded />
            </ScreenBlock>
          )}
        </>
      )}
      <Dialog
        open={dialog}
        onOpenChange={setDialog}
        title={p20.copy179}
        description={p20.copy180}
      >
        {dialog && (
          <OrderComposer
            selected={allRows
              .filter((r) => selected.includes(text(r.id)))
              .map((r) => ({
                ...r,
                quantity: quantities[text(r.id)] ?? r.quantity,
              }))}
            done={() => {
              setDialog(false);
              setSelected([]);
              setQuantities({});
            }}
          />
        )}
      </Dialog>
    </ScreenLayout>
  );
}
