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
import { remainingInLots, stale, type Tab } from "./model";
import { OrderComposer } from "./ProcurementOrders";
import { StockReceipt } from "../settings/OnecStatus";
import { p27 } from "../../i18n/p27";
import { charts as chartCopy } from "../../i18n/charts";
import { Skeleton } from "../../ui/primitives";
import { Chart } from "./Supply";
import { orderReason, useSupplyView } from "./useSupplyView";
import { Warehouse } from "./Warehouse";
import { useQuery } from "@tanstack/react-query";
import { warehouseQuery } from "./queries";
import { terms } from "../../i18n/terms";
import { supplyUx as ux } from "./ux-copy";
import { DataWarning } from "../../ui/DataWarning";
import { FieldHelp } from "../../help/FieldHelp";
import { Tooltip } from "../../ui/primitives";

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
  const ownStock = useQuery({ ...warehouseQuery, enabled: tab === "stock" && provider === "all" });
  const selectedRows = allRows.filter(row => selected.includes(text(row.id)));
  const selectionProblem = selectedRows.length === 0 ? ux.chooseRows
    : selectedRows.map(row => orderReason(row, quantities[text(row.id)])).find(Boolean);
  const stockLabel = tab === "lots" ? terms.batchRemaining.label
    : tab === "turnover" && provider === "all" ? terms.totalStock.label
    : tab === "stuck" ? ux.stuckQuantity : terms.marketplaceStock.label;
  const stockBasis = tab === "turnover" && provider === "all" ? terms.totalStock.help : terms.marketplaceStock.help;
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
                {ux.stockDate}{" "}
                <DateValue
                  value={
                    data.as_of ?? data.until ?? data.today ?? data.updated_at
                  }
                />
              </span>
            </div>
            <Button
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              {t.refresh}
            </Button>
          </div>
          {(Boolean(data.updated_at) && stale(data.updated_at, 2) || sourceRows.some(source =>
            source.error === true || stale(source.updated_at, 2))) && (
            <Card>
              <DataWarning title={ux.needsRefresh} impact={ux.refreshImpact}
                action={<a href="/settings?tab=synchronizations">{ux.refreshAction}</a>} />
            </Card>
          )}
          {tab === "turnover" && data.stock_complete === false &&
            <p className="muted">{ux.stockPartial}</p>}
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
            <div className="kpi-grid" data-count={2 + Number(Boolean(lossSummary)) + Number(Boolean(selected.length)) + Number(ownStock.isEnabled)}>
              <Kpi
                hint={t.sourceDate}
                label={t.count}
                value={<Value value={allRows.length} />}
              />
              <Kpi
                hint={tab === "lots" ? terms.batchRemaining.help : tab === "replenishment" ? t.blocked
                  : tab === "stuck" ? undefined : stockBasis}
                label={tab === "replenishment" ? t.needsCheck : stockLabel}
                attention={tab === "stock" ? kpiAttention(data.attention) : undefined}
                explain={tab === "stock" && asOf && stockUnits !== null ? {
                  source: "supply",
                  metric: "stock",
                  period: snapshotPeriod(asOf),
                  filters: { view: "stock", provider, displayed: String(stockUnits) },
                } : undefined}
                value={
                  <Value
                    reason={tab === "lots" ? ux.noLotQuantity : query.data.reason}
                    value={
                      tab === "replenishment"
                        ? allRows.filter((r) => r.quantity == null || r.reason)
                            .length
                        : tab === "lots" ? remainingInLots(allRows) : data.units
                    }
                  />
                }
              />
              {ownStock.isEnabled && <Kpi
                label={terms.fulfillmentStock.label} hint={terms.fulfillmentStock.help}
                value={<Value value={record(record(ownStock.data?.data).snapshot).total} reason={p27.noWarehouseData} />}
              />}
              {lossSummary && <Kpi label={lossLabel} hint={<>{lossHint(lossSummary.total, finance)}{" "}
                <ParameterLink parameter="products.lost_days" label={lossLabel} /></>}
                explain={finance && lossSummary.total.amount.value != null
                  ? lossRequest(lossSummary.period, { surface: "supply", provider }) : undefined}
                attention={kpiAttention(lossSummary.total.attention)}
                value={<LossValue value={lossSummary.total} finance={finance} marked={false} />} />}
              {selected.length > 0 && <Kpi
                label={t.selected}
                value={<Value value={selected.length} />}
              />}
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
                  <Tooltip text={selectionProblem ?? t.orderAction}>
                    <span role={selectionProblem ? "group" : undefined} tabIndex={selectionProblem ? 0 : undefined} aria-label={selectionProblem}>
                      <Button variant="primary" disabled={Boolean(selectionProblem)}
                        onClick={() => setDialog(true)}>
                        {p20.copy178}{selected.length}
                      </Button>
                    </span>
                  </Tooltip>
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
              <FieldHelp title={t.tableDays} text={ux.coverHelp} inline={t.tableDays} />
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
                data.frozen_value == null ? (
                  <Card title={ux.frozen}>
                    <DataWarning title={ux.noFrozenEstimate} impact={ux.frozenMissing}
                      action={<a href="/finance?tab=costs">{ux.financeCosts}</a>} />
                  </Card>
                ) : (
                  <Kpi label={ux.frozen} value={<Value value={data.frozen_value} currency />}
                    attention={kpiAttention(data.attention)}
                    explain={typeof since === "string" && typeof until === "string" ? {
                      source: "supply", metric: "frozen_value", period: { since, until },
                      filters: { view: "turnover", provider, threshold },
                    } : undefined}
                  />
                )
              )}
            </>
          )}
          {tab === "stuck" && <p className="muted">
            {numeric(data.price_days) != null ? ux.stuckHint(numeric(data.price_days)!) : t.valueHint}{" "}
            <ParameterLink parameter="stock.stuck_price_days" label={t.valueHint} />
          </p>}
          {data.has_more === true && <p role="status">{t.partialList}</p>}
          {["stock", "turnover"].includes(tab) && (
            <ScreenBlock id="chart" title={stockLabel}>
              <Card title={stockLabel}>
              <Suspense fallback={<Skeleton rows={5} />}>
                <Chart
                  id={`supply.${tab}`}
                  type="bar"
                  aggregation="none"
                  label={stockLabel}
                  labels={chartRows.map((r, i) =>
                    text(r.name ?? r.sku_name ?? r.code, String(i + 1)),
                  )}
                  values={chartRows.map((r) =>
                    numeric(r.available ?? r.stock ?? r.quantity),
                  )}
                  unit={chartCopy.units}
                  basis={stockBasis}
                  pointAttention={(point) => attentionOf(chartRows[Number(point.pointId)]?.attention)}
                  partial={data.has_more === true || data.stock_complete === false || chartRows.some(row => row.quantity_complete === false)}
                />
              </Suspense>
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="registry" title={t.tabs[tab]}>
            <Card title={t.tabs[tab]}>
              <AttentionFilter {...marked.controls} />
              {visible.length ? (
                <DataTable tableId={`supply.${tab}`} defaultWrap={2} wide={tab === "replenishment"}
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
            selected={selectedRows.map((r) => ({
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
