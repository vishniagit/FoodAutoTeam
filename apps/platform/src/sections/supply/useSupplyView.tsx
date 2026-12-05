import { displayFilters, useDisplaySettings } from "../settings/display-model";
import type { components as ApiComponents } from "../../api/schema";
import { LossValue, lossRequest } from "../products/LostRevenue";
import { terms } from "../../i18n/terms";
import { FieldHelp } from "../../help/FieldHelp";
import { supplyUx as ux } from "./ux-copy";
import { Info } from "lucide-react";
import { ExplainValue } from "../../explain/ExplainValue";
import { useAttentionFilter } from "../../explain/AttentionFilter";
import { attentionOf } from "../../explain/model";
import { useRegistryTableState } from "../../ui/table-preferences";
import { a7 } from "../insights/analyses-copy";
import { dailyDemand, excludedAccountLabels, lotStatus, orderQuantity } from "./model";
import { supplyRowRequest } from "./explain-row";
import PlanBreakdown from "./PlanBreakdown";
import { DrillLink, useScreenParams } from "../../experience/Navigation";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import { Badge, Button, Checkbox, Tooltip } from "../../ui/primitives";
import { TableCellList } from "../../ui/TableCellList";
import { DateValue, Missing, Status, Value, numeric, record, rows, text, type Row } from "../../ui/Operations";
import { filterRows, toggleSelection, urgent, type Tab } from "./model";
import { load, supplyKey } from "./queries";
import { p27 } from "../../i18n/p27";
import { providers } from "./Supply";

export const orderReason = (row: Row, override?: string) => row.stock_fresh === false ? ux.refreshStock
    : orderQuantity(row, override) === null ? ux.enterQuantity : undefined;

const cardLabel = (card: Row) => [
  card.card, providers.find((p) => p.value === card.provider)?.label, card.account,
].filter(Boolean).join(" · ");

export function useSupplyView({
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
  const lossLabel = lossDays === null ? ux.lostTitle(finance) : ux.lost(lossDays, finance);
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
  const chartRows = scope;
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
        <>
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
          {tab === "replenishment" && rows(r.shipment_shortages).map((card, index) => (
            <small key={index} className="p12-quantity-note">
              <DrillLink href="/supply?tab=shipments" title={`${ux.shipmentNeeded}: ${cardLabel(card)}`} />
            </small>
          ))}
        </>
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
        {
          ...col("stock", ux.planningStock), id: "available", size: 128,
          cell: ({ row: { original: r } }) => {
            const excluded = excludedAccountLabels(r.excluded_accounts);
            return (
              <>
                <FieldHelp title={ux.planningStock} text={ux.planningStockHint} inline={<Value value={r.stock} reason={r.reason} />} />
                {excluded.length > 1 ? (
                  <small className="p12-quantity-note">
                    <Tooltip text={ux.excluding(excluded.join(", "))} tapLabel={ux.excluding(ux.accountCount(excluded.length))} />
                  </small>
                ) : excluded.length === 1 ? (
                  <small className="p12-quantity-note">{ux.excluding(excluded[0])}</small>
                ) : typeof r.note === "string" && !Array.isArray(r.excluded_accounts) && (
                  <small className="p12-quantity-note">{r.note}</small>
                )}
              </>
            );
          },
        },
        {
          id: "lost_revenue",
          header: lossLabel,
          size: 152,
          meta: { numeric: true },
          cell: ({ row: { original: r } }) => <LossValue finance={finance} label={lossLabel}
            zeroHint={numeric(r.stock) === 0 ? ux.historicalLoss : undefined}
            value={r.lost_revenue as ApiComponents["schemas"]["LostRevenue"] | undefined}
            request={lossRequest(lossSummary?.period, { surface: "supply", sku: text(r.id), provider })} />,
        },
        {
          id: "incoming",
          header: ux.incomingOrders,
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
          header: terms.fulfillmentStock.label,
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
        {
          ...col("days_stock", t.tableDays),
          size: 100,
          cell: ({ row: { original: r } }) => {
            const cover = record(r.cover);
            const stock = numeric(r.stock);
            const sold = numeric(r.units_30);
            const period = numeric(r.cover_period_days);
            const result = numeric(r.days_stock);
            const limiting = [cover.stock, cover.sold, cover.period_days, cover.days].map(numeric);
            const [cardStock, cardSold, cardPeriod, cardDays] = limiting;
            const cardFormula = cardStock !== null && cardSold !== null && cardPeriod !== null && cardDays !== null
              ? ux.coverFormula(`${ux.limitingCover} · ${cardLabel(cover)}`, cardStock, cardSold, cardPeriod, cardDays)
              : "";
            return result !== null && stock !== null && sold !== null && period !== null ? (
              <FieldHelp title={t.tableDays} text={`${ux.coverFormula(ux.totalCover, stock, sold, period, result)} ${cardFormula} ${ux.coverHelp}`}
                inline={<Value value={result} />} />
            ) : <Missing reason={r.reason ?? ux.noCover} />;
          },
        },
        {
          id: "quantity",
          header: t.tableQuantity,
          size: 170,
          minSize: 136,
          meta: { numeric: true },
          accessorFn: (r) => numeric(quantities[text(r.id)] ?? r.quantity),
          cell: ({ row: { original: r } }) => {
            const quantity = numeric(r.quantity);
            const missing = (Array.isArray(r.missing_parameters) ? r.missing_parameters : []).flatMap((key) =>
              typeof key === "string" && key in ux.parameterNames ? [ux.parameterNames[key as keyof typeof ux.parameterNames]] : []);
            const note = quantity === null && missing.length > 0
              ? <>{ux.missingPurchaseParameters} {missing.join(", ")}. <DrillLink href="/supply?tab=parameters" title={ux.purchaseParameters} /></>
              : quantity === null ? ux.notCalculated(
              !r.supplier_id ? ux.noSupplier : text(r.reason, t.blocked),
            ) : quantity === 0 ? ux.noOrder : null;
            return (
              <>
                {canTask ? (
                  <div className="p12-recommended-quantity">
                    <input type="number" min="0" max="10000000" step="1"
                      aria-label={`${t.quantity}: ${text(r.name)}`} disabled={r.stock_fresh === false}
                      value={quantities[text(r.id)] ?? (quantity == null ? "" : String(quantity))}
                      onChange={(event) => {
                        const value = event.target.value;
                        setQuantities((old) => ({ ...old, [text(r.id)]: value }));
                      }}
                    />
                    {quantity !== null && numeric(quantities[text(r.id)] ?? quantity) === quantity &&
                      <ExplainValue request={request("quantity", r, r.quantity)} label={t.tableQuantity}><Info size={15} aria-hidden="true" /></ExplainValue>}
                  </div>
                ) : quantity !== null && quantity !== 0 && (
                  <ExplainValue request={request("quantity", r, r.quantity)} label={t.tableQuantity}><Value value={quantity} /></ExplainValue>
                )}
                {note && <small className="p12-quantity-note">{note}</small>}
              </>
            );
          },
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
          cell: ({ row: { original: r } }) => {
            const reason = orderReason(r, quantities[text(r.id)]);
            return canTask ? (
              <Tooltip text={reason ?? t.orderAction}>
                <span role={reason ? "group" : undefined} tabIndex={reason ? 0 : undefined} aria-label={reason}>
                  <Button size="compact" disabled={Boolean(reason)}
                    onClick={() => {
                      setSelected([text(r.id)]);
                      setDialog(true);
                    }}>
                    {t.orderAction}
                  </Button>
                </span>
              </Tooltip>
            ) : <Missing reason={r.reason} />;
          },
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
        col("available", terms.marketplaceStock.label),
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
        col("units", ux.stuckQuantity),
        col("available", ux.sellableQuantity),
        col("kind", t.status, "status"),
        {
          id: "warehouses",
          header: t.warehouses,
          cell: ({ row: { original: r } }) =>
            rows(r.warehouses).map((w, i) => (
              <div key={i}>
                {text(w.name).replace(/РФЦ/g, terms.rfc.expansion)} · <Status value={w.kind} /> ·{" "}
                <Value value={w.units} /> {ux.units}
              </div>
            )),
        },
        ...(me.permissions.includes("finance.read") ? [{
          ...col("value", ux.salesCost, "money"),
          cell: ({ row: { original: r } }: { row: { original: Row } }) =>
            <Value value={r.value} currency reason={ux.noSalesCost} />,
        }] : []),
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
        col("available", ux.bySource),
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
      col("remaining", terms.batchRemaining.label),
      col("expires_on", t.expires, "date"),
      col("days_left", t.left),
      {
        ...col("state", t.status, "status"),
        cell: ({ row: { original: r } }) => <Badge tone={["soon", "quarantine", "expired"].includes(text(r.state)) ? "warning" : "neutral"}>
          {lotStatus(r)}
        </Badge>,
      },
      col("quarantine_reason", t.reason, "text"),
    ];
  }, [
    tab,
    canTask, visible, selected, select, data.kinds, quantities,
    me.permissions, provider, days, threshold, since, until, asOf, replenishmentDate, finance, lossLabel, lossSummary?.period,
  ]);
  return {
    tab,
    me,
    search,
    provider,
    select,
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
  };
}
