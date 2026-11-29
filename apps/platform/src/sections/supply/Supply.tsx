import { calculationValues, useCalculationSettings } from "../settings/calculation-model";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { calculations as parameters } from "../settings/calculation-copy";
import { ParameterLink } from "../settings/ParameterLink";
import type { components as ApiComponents } from "../../api/schema";
import { LossValue, lossHint, lossRequest } from "../products/LostRevenue";
import { ms1 } from "../../i18n/ms1";
import { Info } from "lucide-react";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { attentionOf, type ExplainRequest } from "../../explain/model";
import { snapshotPeriod, kpiAttention } from "../../explain/screen";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { useRegistryTableState } from "../../ui/table-preferences";
import { SavedViews } from "../../ui/SavedViews";
import { a7 } from "../insights/analyses-copy";
import { ForecastSummary } from "./ForecastSummary";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { dailyDemand } from "./model";
import { supplyRowRequest } from "./explain-row";
import OnecMatching from "./OnecMatching";
import Fulfillment from "./Fulfillment";
import { ff } from "./fulfillment-copy";
import PlanBreakdown from "./PlanBreakdown";
import { f1 } from "./f1-copy";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { SectionTabs } from "../../ui/SectionTabs";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useAddressTab, useScreenState, useScreenParams } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { p20 } from "../../i18n/p20";
import { Suspense, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Kpi,
  Select,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import { TableCellList } from "../../ui/TableCellList";
import {
  DateValue,
  Missing,
  State,
  Status,
  Table,
  Value,
  numeric,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import {
  availableTabs,
  filterRows,
  legacyMarketplaceTabs,
  stale,
  toggleSelection,
  urgent,
  type Tab,
} from "./model";
import { load, supplyKey } from "./queries";
import { OrderComposer, ProcurementOrders } from "./ProcurementOrders";
import { ProcurementSuppliers } from "./ProcurementSuppliers";
import ProcurementOperations from "./ProcurementOperations";
import { procurementTabs, type ProcurementTab } from "./procurement-model";
import "./supply.css";
import WarehouseImport, { MatchingTask } from "./WarehouseImport";
import OnecStock from "../settings/OnecStock";
import MarketplaceStock from "./MarketplaceStock";
import { marketplaceGroup, marketplaceGroups, marketplaceProvider, type MarketplaceGroup } from "./marketplace-model";
import { u22 } from "../../i18n/u22";
import { StockReceipt } from "../settings/OnecStatus";
import { p27 } from "../../i18n/p27";
import { charts as chartCopy } from "../../i18n/charts";
import { Skeleton } from "../../ui/primitives";
const Chart = lazy(() => import("../../ui/Chart"));
const providers = [
  { value: "all", label: t.all },
  { value: "wb", label: t.wb },
  { value: "ozon", label: t.ozon },
  { value: "ym", label: t.ym },
];
export default function Supply({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const allowed = availableTabs(me);
  const params = useScreenParams();
  const [focus, setFocus] = useState(params.get("selected") ?? "");
  const extra = me.permissions.includes("procurement.read")
    ? (Object.keys(procurementTabs) as (keyof typeof procurementTabs)[])
    : me.permissions.includes("suppliers.read") &&
        me.permissions.includes("catalog.read")
      ? ["conditions" as const]
      : [];
  const allTabs = [...new Set([...allowed, ...extra])];
  const groupOf = (value: string) => ["orders", "suppliers", "quotes", "shipments", "risks"].includes(value) ? "buying" : [
            "conditions",
            "parameters", "allocations", "quarantine", "issues", "disposals",
            "lots",
          ].includes(value)
        ? "setup" : "daily";
  const legacy = legacyMarketplaceTabs[params.get("tab") ?? ""];
  const [tab, setTab] = useAddressTab(allTabs, legacy ? "marketplace" : allowed[0] ?? "stock");
  const [group, setGroup] = useScreenState<MarketplaceGroup>("group", () =>
    legacy ? legacy.group : marketplaceGroup(params.get("group")),
  );
  const defaultDisplay = displayFilters(useDisplaySettings());
  const [search, setSearch] = useScreenState("search", () => params.get("q") ?? ""),
    [provider, setProvider] = useState<"all" | "wb" | "ozon" | "ym">(() =>
      legacy ? legacy.provider : marketplaceProvider(params.get("provider") ?? defaultDisplay.provider),
    ),
    [selectedDays, setDays] = useState(() => params.get("days") ?? "");
  const wbProductStock = tab === "marketplace" && group === "products" && provider !== "ozon" && provider !== "ym";
  const settings = useCalculationSettings(wbProductStock);
  const configured = calculationValues(settings.data, "wb")["stock.wb_ship_days"];
  const customDays = wbProductStock && typeof configured === "number" ? String(configured) : "28";
  const daysOptions = t.daysOptions.some(option => option.value === customDays) ? [...t.daysOptions] :
    [...t.daysOptions, { value: customDays, label: parameters.horizon(Number(customDays)) }];
  const days = daysOptions.some(option => option.value === selectedDays) ? selectedDays : customDays;
  return (
    <div className="p12-supply stack dashboard-gap">
      {!allowed.includes("replenishment") && (
        <p className="muted">{t.noSupply}</p>
      )}
      <div className="p12-tabs">
        <SectionTabs
          groups={Object.entries(f1.groups).map(([value, label]) => ({
            label,
            values: allTabs.filter((tab) => groupOf(tab) === value),
          }))}
          filters={
            tab !== "fulfillment" && (
              <Toolbar>
                {["suppliers", "replenishment", "stock"].includes(tab) && (
                  <SavedViews
                    key={tab === "suppliers" ? "suppliers" : "supply"}
                    me={me}
                    registry={tab === "suppliers" ? "suppliers" : "supply"}
                    tableIds={
                      tab === "suppliers"
                        ? ["supply.procurement.suppliers"]
                        : ["supply.replenishment", "supply.stock"]
                    }
                    state={{ tab, search, provider, days }}
                    defaults={{
                      tab: tab === "suppliers" ? "suppliers" : "replenishment",
                      search: "",
                      provider: "all",
                      days: "28",
                    }}
                    onChange={(state) => {
                      const nextTab = state.tab as Tab;
                      const nextSearch = String(state.search ?? "");
                      const nextProvider = marketplaceProvider(String(state.provider ?? "all"));
                      const nextDays = String(state.days ?? "28");
                      if (allTabs.includes(nextTab) && nextTab !== tab)
                        setTab(nextTab, { q: nextSearch || null, provider: nextProvider, days: nextDays, selected: null });
                      setSearch(nextSearch);
                      setProvider(nextProvider);
                      setDays(nextDays);
                      setFocus("");
                    }}
                  />
                )}

                <Input
          label={t.search}
          placeholder={t.searchPlaceholder}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setFocus("");
          }}
        />
                {["stock", "turnover", "replenishment", "marketplace"].includes(tab) && (
          <Select
            label={tab === "marketplace" ? u22.supply.marketplace : t.provider}
            value={provider}
            options={providers}
            onChange={(v) => setProvider(v as typeof provider)}
          />
        )}
        {tab === "marketplace" && (
          <Select
            label={u22.supply.groupBy}
            value={group}
            options={marketplaceGroups.map((value) => ({ value, label: u22.supply.groups[value] }))}
            onChange={(v) => setGroup(marketplaceGroup(v))}
          />
        )}
        {tab === "marketplace" && group !== "warehouses" && (
          <Select
            label={t.horizon}
            value={days}
            options={daysOptions}
            onChange={setDays}
          />
        )}
              </Toolbar>
            )
          }
          label={t.supply}
          value={tab}
          onChange={(v) => {
            setTab(v as Tab | ProcurementTab, { selected: null });
            setFocus("");
          }}
          items={allTabs.map((value) => ({
            value,
            label:
              value in procurementTabs
                ? procurementTabs[value as keyof typeof procurementTabs]
                : t.tabs[value as Tab],
            content:
              tab !== value ? undefined : value === "marketplace" ? (
                <MarketplaceStock
                  provider={provider}
                  group={group}
                  days={Number(days)}
                  search={search}
                  select={select}
                />
              ) : value === "fulfillment" ? (
                <Fulfillment me={me} />
              ) : value === "warehouse" ? (
                <Warehouse search={search} select={select} me={me} />
              ) : value === "orders" ? (
                <ProcurementOrders me={me} search={search} select={select} />
              ) : value === "suppliers" ? (
                <ProcurementSuppliers me={me} search={search} />
              ) : value in procurementTabs ? (
                <ProcurementOperations
                  key={value}
                  tab={value as Exclude<ProcurementTab, "orders" | "suppliers">}
                  search={search}
                />
              ) : (
                <SupplyView
                  key={value}
                  tab={value as Tab}
                  me={me}
                  search={search}
                  provider={provider}
                  days={Number(days)}
                  focus={focus}
                  select={select}
                />
              ),
          }))}
        />
      </div>
    </div>
  );
}
function SupplyView({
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
  const params = useScreenParams();
  const registryState = useRegistryTableState(`supply.${tab}`);
  const threshold =
    registryState.state.supplyFilters?.threshold ??
    Number(params.get("threshold") ?? 90);
  const ending =
    registryState.state.supplyFilters?.ending ?? params.get("ending") === "1";
  const setThreshold = (threshold: number) =>
    registryState.save({
      supplyFilters: { ...registryState.state.supplyFilters, threshold },
    });
  const setEnding = (ending: boolean) =>
    registryState.save({
      supplyFilters: { ...registryState.state.supplyFilters, ending },
    });
  const displayPrefs = displayFilters(useDisplaySettings());
  const period = params.get("period") ?? displayPrefs.period ?? "30d";
  const query = useQuery({
    queryKey: [...supplyKey, tab, provider, days, period, threshold],
    queryFn: ({ signal }) => load(tab, provider, days, signal, period, threshold),
    staleTime: 60_000,
    refetchInterval: tab === "replenishment" ? 60_000 : false,
  });
  const sort = registryState.state.supplyFilters?.sort ?? "urgency";
  const setSort = (sort: string) =>
    registryState.save({
      supplyFilters: { ...registryState.state.supplyFilters, sort },
    });
  const [selected, setSelected] = useState<string[]>([]),
    [dialog, setDialog] = useState(false);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const data = query.data?.data ?? {},
    sourceRows = rows(data.sources);
  const allRows = rows(data.items ?? data.products);
  const finance = me.permissions.includes("finance.read");
  const lossSummary = data.lost_revenue as ApiComponents["schemas"]["LostRevenueSummary"] | undefined;
  const lossDays = lossSummary?.period
    ? Math.round((Date.parse(lossSummary.period.until) - Date.parse(lossSummary.period.since)) / 86_400_000) + 1
    : null;
  const lossLabel = finance ? lossDays === 28 || lossDays == null ? ms1.lost28 : parameters.lost(lossDays) : ms1.lostUnits;
  const scope = allRows.filter(
    (r) => provider === "all" || !r.provider || r.provider === provider,
  );
  const stockoutDays = numeric(data.stockout_days) ?? 14;
  const display = tab === "replenishment" && ending ? scope.filter(
            (r) => numeric(r.days_stock) !== null && numeric(r.days_stock)! <= stockoutDays,
          )
        : scope;
  const filtered = filterRows(
    focus ? display.filter((row) => row.id === focus) : display,
    search,
  );
  const marked = useAttentionFilter(filtered, (row) => !!attentionOf(row.attention));
  const visible = tab === "replenishment" ? urgent(marked.rows, sort) : marked.rows;
  const since = record(data.period).since;
  const until = record(data.period).until;
  const asOf = data.as_of ?? data.until ?? data.updated_at;
  const replenishmentDate = record(data.warehouse_freshness).as_of ?? asOf;
  const stockUnits = tab === "stock" ? numeric(data.units) : null;
  const chartRows = tab === "stock" ? scope : visible;
  const canTask =
    tab === "replenishment" &&
    me.permissions.includes("procurement.order.write");
  const columns = useMemo<ColumnDef<Row>[]>(() => {
    const request = (metric: string, row: Row, displayed: unknown, warehouse?: string) => supplyRowRequest(metric, row, {
      view: tab, provider, days, threshold,
      asOf: tab === "replenishment" ? replenishmentDate : asOf,
      period: typeof since === "string" && typeof until === "string" ? { since, until } : undefined,
    }, warehouse, displayed);
    const col = (
      key: string,
      label: string,
      kind: "number" | "money" | "date" | "status" | "text" = "number",
    ): ColumnDef<Row> => ({
      id: key,
      accessorFn: (r) =>
        kind === "number" || kind === "money"
          ? numeric(r[key])
          : text(r[key], ""),
      header: label,
      meta: { numeric: kind === "number" || kind === "money" },
      cell: ({ row: { original: r } }) =>
        kind === "date" ? (
          <DateValue value={r[key]} />
        ) : kind === "status" ? (
          <Status value={r[key]} />
        ) : kind === "text" ? (
          r[key] ? (
            text(r[key])
          ) : (
            <Missing reason={r.reason} />
          )
        ) : (
          <ExplainValue request={
            key === "days_stock" ? request(key, r, r[key])
              : key === "inventory_value" && tab === "turnover" ? request("known_value", r, r[key])
                : key === "available" && tab === "stock" ? request("stock", r, r[key]) : undefined
          } attention={key === "days_stock" || key === "available" && tab === "stock" ? attentionOf(r.attention) : undefined} label={label}>
            <Value value={r[key]} currency={kind === "money"} reason={r.reason ?? r.next_action} />
          </ExplainValue>
        ),
    });
    const product: ColumnDef<Row> = {
      id: "name",
      size: 180,
      minSize: 160,
      accessorFn: (r) => text(r.name ?? r.sku_name),
      header: t.name,
      cell: ({ row: { original: r } }) => (
        <button
          className="p12-product"
          onClick={() =>
            select({
              kind: "product",
              id: text(r.sku_id ?? r.id),
              title: text(r.name ?? r.sku_name),
            })
          }
        >
          <strong title={text(r.name ?? r.sku_name)}>
            {text(r.name ?? r.sku_name)}
          </strong>
          <small>{text(r.code ?? r.sku_code)}</small>
        </button>
      ),
    };
    const market: ColumnDef<Row> = {
      id: "provider",
      accessorKey: "provider",
      header: t.provider,
      cell: ({ row: { original: r } }) =>
        r.provider === "own" ? a7.ownWarehouse : text(providers.find((p) => p.value === r.provider)?.label),
    };
    if (tab === "replenishment")
      return [
        ...(canTask
          ? [
              {
                id: "select",
                size: 48,
                meta: { label: t.choose },
                enableSorting: false,
                header: () => (
                  <Checkbox
                    label={t.chooseAll}
                    checked={
                      visible.length > 0 &&
                      visible.every((r) => selected.includes(text(r.id)))
                    }
                    onChange={(checked) =>
                      setSelected((old) =>
                        toggleSelection(
                          old,
                          visible.map((r) => text(r.id)),
                          checked,
                        ),
                      )
                    }
                  />
                ),
                cell: ({
                  row: { original: r },
                }: {
                  row: { original: Row };
                }) => (
                  <fieldset disabled={r.stock_fresh === false}>
                    <Checkbox
                      label={`${t.choose}: ${text(r.name)}`}
                      checked={selected.includes(text(r.id))}
                      onChange={(checked) =>
                        setSelected((old) =>
                          toggleSelection(old, [text(r.id)], checked),
                        )
                      }
                    />
                  </fieldset>
                ),
              },
            ]
          : []),
        product,
        { ...col("stock", t.tableStock), id: "available", size: 72 },
        {
          id: "lost_revenue",
          header: finance ? ms1.lost : ms1.lostUnits,
          size: 152,
          meta: { numeric: true },
          cell: ({ row: { original: r } }) => <LossValue finance={finance}
            value={r.lost_revenue as ApiComponents["schemas"]["LostRevenue"] | undefined}
            request={lossRequest(lossSummary?.period, { surface: "supply", sku: text(r.id), provider })} />,
        },
        {
          id: "incoming",
          header: t.incoming,
          size: 72,
          meta: { numeric: true },
          accessorFn: (r) => numeric(record(r.pipeline).incoming),
          cell: ({ row: { original: r } }) => (
            <Value value={record(r.pipeline).incoming} reason={r.reason} />
          ),
        },
        ...["wb", "ozon", "ym"].map((p) => ({
          id: p,
          header: `${t[p as "wb" | "ozon" | "ym"]} ⓘ`,
          cell: ({ row: { original: r } }: { row: { original: Row } }) => {
            const channel = rows(r.channels).find((c) => c.provider === p);
            return (
              <span>
                <Value
                  value={channel?.available}
                  reason={
                    channel?.stale
                      ? t.stale
                      : channel?.quantity_complete === false
                        ? t.blocked
                        : t.notLoaded
                  }
                />
              </span>
            );
          },
        })),
        {
          id: "own",
          header: `${t.own} ⓘ`,
          size: 210,
          minSize: 190,
          cell: ({ row: { original: r } }) => (
            <span>
              <Value
                value={
                  record(r.pipeline).warehouse_as_of
                    ? record(record(r.pipeline).own).physical
                    : null
                }
                reason={r.reason}
              />
              {Boolean(record(r.pipeline).warehouse_as_of) && (
                <small>
                  <DateValue value={record(r.pipeline).warehouse_as_of} />
                  <span>
                    {p27.used}: <Value value={record(r.pipeline).own_used} />
                  </span>
                </small>
              )}
              <PlanBreakdown value={r.pipeline} />
            </span>
          ),
        },
        {
          id: "daily",
          size: 80,
          meta: { numeric: true },
          header: t.tableDaily,
          accessorFn: (r) => dailyDemand(r),
          cell: ({ row: { original: r } }) => (
            <Value value={dailyDemand(r)} reason={r.reason}
            />
          ),
        },
        { ...col("days_stock", t.tableDays), size: 80 },
        {
          id: "quantity",
          header: t.tableQuantity,
          size: 96,
          meta: { numeric: true },
          accessorFn: (r) => numeric(quantities[text(r.id)] ?? r.quantity),
          cell: ({ row: { original: r } }) =>
            canTask ? (
              <div className="p12-recommended-quantity">
              <input type="number" min="0" step="1" aria-label={`${t.quantity}: ${text(r.name)}`} disabled={r.stock_fresh === false}
                value={
                  quantities[text(r.id)] ?? (r.quantity == null ? "" : String(r.quantity))
                }
                onChange={(event) =>
                  setQuantities((old) => ({
                    ...old,
                    [text(r.id)]: event.target.value,
                  }))
                }
              />
              {numeric(quantities[text(r.id)] ?? r.quantity) === numeric(r.quantity) &&
                <ExplainValue request={request("quantity", r, r.quantity)} label={t.tableQuantity}><Info size={15} aria-hidden="true" /></ExplainValue>}
              </div>
            ) : (
              <ExplainValue request={request("quantity", r, r.quantity)} label={t.tableQuantity}>
                <Value value={r.quantity} reason={r.reason} />
              </ExplainValue>
            ),
        },
        {
          id: "amount",
          header: t.amount,
          size: 108,
          meta: { numeric: true },
          accessorFn: (r) =>
            quantities[text(r.id)] !== undefined && numeric(quantities[text(r.id)]) !== numeric(r.quantity) ? null : numeric(record(r.funding).amount),
          cell: ({ getValue }) => (
            <Value value={getValue()} currency reason={t.checkCalculation} />
          ),
        },
        { ...col("supplier_name", t.supplier, "text"), size: 100 },
        {
          id: "actions",
          header: t.tableAction,
          size: 100,
          enableSorting: false,
          meta: { actions: true },
          cell: ({ row: { original: r } }) =>
            canTask ? (
              <Button size="compact" disabled={r.stock_fresh === false}
                onClick={() => {
                  setSelected([text(r.id)]);
                  setDialog(true);
                }}
              >
                {t.orderAction}
              </Button>
            ) : (
              <Missing reason={r.reason} />
            ),
        },
        {
          id: "pack",
          header: t.pack,
          meta: { numeric: true },
          accessorFn: (r) =>
            numeric(record(record(r.pipeline).rounding).pack_size),
        },
        {
          id: "reason",
          header: t.status,
          cell: ({ row: { original: r } }) =>
            r.reason ? (
              <span title={text(r.reason)}>
                <Badge tone="warning">{t.needsCheck}</Badge>
              </span>
            ) : (
              <Status value="ok" />
            ),
        },
      ];
    if (tab === "stock")
      return [
        product,
        market,
        col("available", t.available),
        col("daily", t.daily),
        col("days", t.days),
        col("status", t.status, "status"),
        {
          id: "regions",
          header: t.warehouses,
          cell: ({ row: { original: r } }) =>
            <TableCellList items={rows(r.regions).map((c) => (
              <div key={text(c.name)}>
                {text(c.name)} · <ExplainValue request={request("stock", r, c.available, text(c.name))} label={t.available}>
                  <Value value={c.available} />
                </ExplainValue>
              </div>
            ))} />,
        },
        {
          id: "stale",
          header: t.snapshot,
          cell: ({ row: { original: r } }) => (
            <Status value={r.stale ? "stale" : "ok"} />
          ),
        },
      ];
    if (tab === "stuck")
      return [
        product,
        col("units", t.problem),
        col("available", t.available),
        col("kind", t.status, "status"),
        {
          id: "warehouses",
          header: t.warehouses,
          cell: ({ row: { original: r } }) =>
            rows(r.warehouses).map((w, i) => (
              <div key={i}>
                {text(w.name)} · <Status value={w.kind} /> ·{" "}
                <Value value={w.units} />
              </div>
            )),
        },
        ...(me.permissions.includes("finance.read") ? [col("inventory_value", a7.inventory, "money")] : []),
        {
          id: "advice",
          header: t.advice,
          cell: ({ row: { original: r } }) =>
            text(rows(data.kinds).find((k) => k.kind === r.kind)?.advice),
        },
      ];
    if (tab === "turnover")
      return [
        product,
        market,
        col("available", t.stock),
        col("daily", t.daily),
        col("days", t.days),
        col("band", t.band, "status"),
        ...(me.permissions.includes("finance.read") ? [col("inventory_value", a7.inventory, "money")] : []),
      ];
    if (tab === "orders")
      return [
        product,
        col("supplier_name", t.supplier, "text"),
        col("stage", t.stage, "text"),
        col("expected_on", t.expected, "date"),
        col("quantity", t.ordered),
        col("accepted", t.accepted),
        col("outstanding", t.remaining),
        col("total", t.amount, "money"),
        col("next", t.next, "text"),
      ];
    if (tab === "suppliers")
      return [
        col("name", t.supplier, "text"),
        col("country", t.country, "text"),
        col("status", t.status, "status"),
        col("lead_days", t.lead),
        col("moq", t.moq),
        col("pack_size", t.pack),
        col("quality_rating", t.quality),
        col("last_receipt_at", t.accepted, "date"),
      ];
    return [
      product,
      col("lot", t.lot, "text"),
      col("supplier", t.supplier, "text"),
      col("remaining", t.remaining),
      col("expires_on", t.expires, "date"),
      col("days_left", t.left),
      col("state", t.status, "status"),
      col("quarantine_reason", t.reason, "text"),
    ];
  }, [
    tab,
    canTask, visible, selected, select, data.kinds, quantities,
    me.permissions, provider, days, threshold, since, until, asOf, replenishmentDate, finance, lossSummary?.period,
  ]);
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
function Warehouse({
  search,
  select,
  me,
  embedded = false,
}: {
  search: string;
  me: Me;
  select: (item: SearchItem) => void;
  embedded?: boolean;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "warehouse"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/warehouse", { signal })),
    staleTime: 60_000,
  });
  const data = record(query.data?.data),
    warehouses = rows(data.warehouses),
    products = filterRows(rows(data.products).map((row) => ({
      ...row, name: [text(row.name_1c, ""), text(record(row.sku).name, "")].join(" "),
    })), search);
  const marked = useAttentionFilter(products, (row) => !!attentionOf(record(row).attention));
  const stockRequest = (row?: Row, store?: string): ExplainRequest => ({
    source: "supply", metric: "stock", period: snapshotPeriod(record(data.snapshot).as_of),
    filters: { view: "warehouse", ...(row && record(row.sku).id ? { sku: text(record(row.sku).id) } : {}),
      ...(store ? { warehouse: store } : {}) },
  });
  const [matchCode, setMatchCode] = useState<string>();
  const matchingPanel = useRef<HTMLDivElement>(null);
  const canReview = me.permissions.includes("procurement.write");
  const columns: ColumnDef<Row>[] = [
    {
      id: "name",
      header: t.name,
      cell: ({ row: { original: r } }) =>
        record(r.sku).id ? (
          <button
            className="p12-product"
            onClick={() =>
              select({
                kind: "product",
                id: text(record(r.sku).id),
                title: text(record(r.sku).name),
              })
            }
          >
            {text(record(r.sku).name)}
            <small>{text(r.code)}</small>
            {numeric(record(r.sku).stock) !== null && (
              <small>Остаток товара: <Value value={record(r.sku).stock} /></small>
            )}
          </button>
        ) : (
          <span>
            {text(r.name_1c, "") || text(r.code)}
            <small>
              {text(r.code)} · {t.unlinked}
            </small>
          </span>
        ),
    },
    {
      id: "match",
      header: p27.linked,
      cell: ({ row: { original: r } }) => {
        if (record(r.sku).id) return <Badge tone="success">{p27.linked}</Badge>;
        if (embedded) return <Badge tone="warning">{t.unlinked}</Badge>;
        if (canReview) {
          return r.has_decision ? (
            <a className="p27-link" href="/supply?tab=fulfillment">{p27.matchArticle}</a>
          ) : (
            <Button onClick={() => {
              setMatchCode(text(r.code));
              matchingPanel.current?.scrollIntoView({ block: "start" });
              matchingPanel.current?.focus({ preventScroll: true });
            }}>
              {p27.matchArticle}
            </Button>
          );
        }
        return me.permissions.includes("tasks.write")
          ? <MatchingTask code={text(r.code)} />
          : <Badge tone="warning">{t.unlinked}</Badge>;
      },
    },
    {
      id: "total",
      accessorFn: (r) => numeric(r.total),
      header: t.total,
      cell: ({ row: { original: r } }) => (
        <ExplainValue request={record(r.sku).id ? stockRequest(r) : undefined} attention={attentionOf(r.attention)} label={t.total}>
          <Value value={r.total} />
        </ExplainValue>
      ),
    },
    {
      id: "warehouses",
      header: t.warehouses,
      cell: ({ row: { original: r } }) =>
        Object.entries(record(r.warehouses)).map(([name, value]) => (
          <div key={name}>
            {name} · <Value value={value} />
          </div>
        )),
    },
  ];
  const productTable = query.data && <><AttentionFilter {...marked.controls} />{marked.rows.length ? (
    <DataTable
      defaultVisible={(ids) => ids.slice(0, 6)}
      tableId="supply.warehouse"
      caption={p27.byProduct}
      data={marked.rows}
      columns={columns}
      virtual={products.length > 40}
    />
  ) : (
    <EmptyState
      title={t.empty}
      reason={search ? t.noMatches : (query.data.reason ?? t.emptyReason)}
    />
  )}</>;
  if (embedded) {
    return (
      <Card title={p27.title} footer={<a className="p27-link" href="/supply?tab=warehouse">{p27.openWarehouse}</a>}>
        <State query={query} />
        {data.snapshot != null && <div className="p27-body"><StockReceipt value={data.freshness} /></div>}
        {productTable}
      </Card>
    );
  }
  return (
    <ScreenLayout page="supply:warehouse">
      <OnecStock me={me} warehouse />
      <WarehouseImport me={me} data={data} />
      <ScreenBlock id="details" title={blockTitle(t.warehouse, layoutCopy.details)}>
        <Card title={p27.byWarehouse}>
          <State query={query} />
          {query.data && (
            <div className="p27-body">
              {warehouses.length ? (
                <>
                  <StockReceipt value={data.freshness} />
                  <Table label={p27.byWarehouse} headings={[p27.warehouseName, p27.positions, p27.units]}>
                    {warehouses.map((row) => (
                      <tr key={text(row.name)}>
                        <th scope="row">{text(row.name)}</th>
                        <td><Value value={row.articles} /></td>
                        <td><ExplainValue request={stockRequest(undefined, text(row.name))} label={p27.units}><Value value={row.total} /></ExplainValue></td>
                      </tr>
                    ))}
                  </Table>
                </>
              ) : <p className="muted">{p27.noSnapshot}</p>}
            </div>
          )}
        </Card>
        <Card
          title={p27.byProduct}
          footer={me.permissions.includes("procurement.read")
            && <a className="p27-link" href="/supply?tab=fulfillment">{ff.open}</a>}
        >
          {productTable}
        </Card>
      </ScreenBlock>
      {me.permissions.includes("procurement.read") && (
        <div ref={matchingPanel} tabIndex={-1}>
          <OnecMatching me={me} warehouse={data} focusCode={matchCode} onClearFocus={() => setMatchCode(undefined)} />
        </div>
      )}
    </ScreenLayout>
  );
}
