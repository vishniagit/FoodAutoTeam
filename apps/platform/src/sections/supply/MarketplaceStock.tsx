import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { ExplainValue } from "../../explain/ExplainValue";
import { attentionOf, type ExplainRequest } from "../../explain/model";
import { snapshotPeriod } from "../../explain/screen";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { Suspense, useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import { result, type SearchItem } from "../../shell/model";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Badge, Card, EmptyState, Kpi, Skeleton } from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { DateValue, State, Value, numeric, record, rows, text, type Row } from "../../ui/Operations";
import { p12 as t } from "../../i18n/p12";
import { charts as chartCopy } from "../../i18n/charts";
import { terms } from "../../i18n/terms";
import { supplyUx as ux } from "./ux-copy";
import { u22 } from "../../i18n/u22";
import { filterRows } from "./model";
import {
  marketplaceRows,
  regionRowsU22,
  warehouseRows,
  type MarketplaceGroup,
  type MarketplaceProvider,
} from "./marketplace-model";
const Chart = lazy(() => import("../../ui/Chart"));

/** U22: «Остатки на площадках» — the former «WB по складам» and «Ozon по регионам» in one tab. */
export default function MarketplaceStock({
  provider,
  group,
  days,
  search,
  select,
}: {
  provider: MarketplaceProvider;
  group: MarketplaceGroup;
  days: number;
  search: string;
  select: (item: SearchItem) => void;
}) {
  const c = u22.supply;
  const regionsDays = [14, 28, 42].includes(days) ? days : 28;
  const wantWb = group === "products" && ["all", "wb"].includes(provider);
  const wantOzon = (group === "products" && ["all", "ozon"].includes(provider)) || (group === "regions" && ["all", "ozon"].includes(provider));
  const wantStock = group === "warehouses" || (group === "products" && ["all", "ym"].includes(provider));
  const [wb, ozon, stock] = useQueries({
    queries: [
      {
        queryKey: ["platform", "supply", "wb", days],
        enabled: wantWb,
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          result(api.GET("/v3/supply/wb", { params: { query: { days } }, signal })),
        staleTime: 60_000,
      },
      {
        queryKey: ["platform", "supply", "regions", "all", regionsDays, "30d", 90],
        enabled: wantOzon,
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          result(api.GET("/v3/supply/ozon-regions", { params: { query: { days: regionsDays } }, signal })),
        staleTime: 60_000,
      },
      {
        queryKey: ["platform", "supply", "stock", group === "warehouses" ? provider : "ym"],
        enabled: wantStock,
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          result(
            api.GET("/v3/supply/stock", {
              params: { query: { provider: group === "warehouses" ? provider : "ym" } },
              signal,
            }),
          ),
        staleTime: 60_000,
      },
    ],
  });
  const wbData = record(wb.data?.data),
    ozonData = record(ozon.data?.data),
    stockData = record(stock.data?.data);
  const all = useMemo(
    () =>
      group === "products"
        ? marketplaceRows({
            wb: wantWb ? rows(wbData.items) : [],
            ozon: wantOzon ? rows(ozonData.items) : [],
            ym: wantStock ? rows(stockData.products).filter((r) => r.provider === "ym") : [],
          })
        : group === "regions"
          ? regionRowsU22(rows(ozonData.items))
          : warehouseRows(rows(stockData.products)),
    [group, wantWb, wantOzon, wantStock, wbData.items, ozonData.items, stockData.products],
  );
  const scoped = filterRows(all, search);
  const pending = [wantWb && wb, wantOzon && ozon, wantStock && stock].filter(Boolean) as (typeof wb)[];
  const loading = pending.find((q) => q.isPending || q.error);
  const filtered = useAttentionFilter(scoped, (row) => !!attentionOf(row.attention));
  const visible = filtered.rows;
  const request = (key: string, row: Row): ExplainRequest | undefined => {
    if (!["stock", "ship", "available"].includes(key) || !row.sku_id) return;
    const market = text(row.provider);
    const view = group === "warehouses" || market === "ym" ? "stock" : market === "ozon" ? "ozon" : "wb";
    if (key === "ship" && view === "stock") return;
    return { source: "supply", metric: key === "ship" ? "ship" : "stock",
      period: snapshotPeriod(wbData.until ?? ozonData.until),
      filters: { view, provider: market, sku: text(row.sku_id), days,
        ...(row.cluster || row.warehouse ? { warehouse: text(row.cluster ?? row.warehouse) } : {}),
        ...(row.external_sku || row.nm_id ? { offer: text(row.external_sku ?? row.nm_id) } : {}) } };
  };
  const product: ColumnDef<Row> = {
    id: "name",
    size: 200,
    header: t.name,
    accessorFn: (r) => text(r.name),
    cell: ({ row: { original: r } }) => (
      <button
        className="p12-product"
        onClick={() => select({ kind: "product", id: text(r.sku_id ?? r.id), title: text(r.name) })}
      >
        <strong title={text(r.name)}>{text(r.name)}</strong>
        <small>{text(r.code)}</small>
      </button>
    ),
  };
  const num = (key: string, label: string, reason?: string): ColumnDef<Row> => ({
    id: key,
    header: label,
    meta: { numeric: true },
    accessorFn: (r) => numeric(r[key]),
    cell: ({ row: { original: r } }) => (
      <ExplainValue request={request(key, r)} label={label}
        attention={key === "stock" || key === "available" ? attentionOf(r.attention) : undefined}>
        <Value value={r[key]} reason={r[`${key}_reason`] ?? reason ?? r.reason} />
      </ExplainValue>
    ),
  });
  const market: ColumnDef<Row> = {
    id: "provider",
    header: c.marketplace,
    accessorFn: (r) => text(r.provider),
    cell: ({ row: { original: r } }) => c.providers[text(r.provider) as keyof typeof c.providers] ?? text(r.provider),
  };
  const columns: ColumnDef<Row>[] =
    group === "products"
      ? [
          product,
          market,
          num("stock", c.stock),
          num("incoming", terms.marketplaceTransit.label, c.incomingReason),
          num("to_buyers", t.toBuyers, c.wbOnly),
          num("returning", t.returning, c.wbOnly),
          num("sold_mp", c.soldMp, c.wbOnly),
          num("sold_own", t.soldOwn, c.wbOnly),
          num("daily", t.daily),
          num("days", terms.stockDays.label),
          num("ship", t.ship, c.shipReason),
          {
            id: "deficit",
            header: c.deficit,
            accessorFn: (r) => text(r.deficit, ""),
            cell: ({ row: { original: r } }) =>
              r.deficit ? <span title={text(r.deficit)}>{text(r.deficit)}</span> : <span className="muted">{text(r.status_label, "—")}</span>,
          },
        ]
      : group === "regions"
        ? [
            product,
            { id: "cluster", header: t.cluster, accessorFn: (r) => text(r.cluster) },
            num("available", t.available),
            num("incoming", terms.marketplaceTransit.label),
            num("share", c.share),
            num("daily", t.daily),
            num("days", terms.stockDays.label),
            num("ship", t.ship),
            {
              id: "deficit",
              header: c.deficit,
              accessorFn: (r) => (r.deficit ? 1 : 0),
              cell: ({ row: { original: r } }) =>
                r.deficit ? <Badge tone="danger">{c.deficitYes}</Badge> : <span className="muted">{c.deficitNo}</span>,
            },
          ]
        : [
            product,
            market,
            { id: "warehouse", header: t.warehouseName, accessorFn: (r) => text(r.warehouse) },
            num("available", t.available),
            num("daily", t.daily),
            num("days", terms.stockDays.label),
            {
              id: "status",
              header: t.status,
              accessorFn: (r) => text(r.status_label, ""),
              cell: ({ row: { original: r } }) => <span>{text(r.status_label, "—")}</span>,
            },
          ];
  const summary =
    group === "regions"
      ? rows(ozonData.clusters).map((r) => ({ name: text(r.name), value: numeric(r.units), products: numeric(r.products), deficit: null as number | null }))
      : group === "warehouses"
        ? rows(stockData.clusters).map((r) => ({
            name: `${c.providers[text(r.provider) as keyof typeof c.providers] ?? text(r.provider)} · ${text(r.name)}`,
            value: numeric(r.available),
            products: numeric(r.products),
            deficit: numeric(r.deficit),
          }))
        : provider !== "all"
          ? [...all]
              .sort((a, b) => (numeric(b.stock) ?? 0) - (numeric(a.stock) ?? 0))
              .slice(0, 15)
              .map((r) => ({ name: text(r.name), value: numeric(r.stock), products: 1, deficit: r.deficit ? 1 : 0 }))
          : (["wb", "ozon", "ym"] as const)
            .map((p) => {
              const part = all.filter((r) => r.provider === p);
              return {
                name: c.providers[p],
                value: part.length ? part.reduce((n, r) => n + (numeric(r.stock) ?? 0), 0) : null,
                products: part.length || null,
                deficit: part.length ? part.filter((r) => r.deficit).length : null,
              };
            })
            .filter((r) => r.products);
  const knownStock = visible.map(r => numeric(r.stock ?? r.available)).filter(n => n !== null);
  const knownShip = visible.map(r => numeric(r.ship)).filter(n => n !== null);
  const totalStock = knownStock.length ? knownStock.reduce((sum, n) => sum + n, 0) : null;
  const totalShip = knownShip.length ? knownShip.reduce((sum, n) => sum + n, 0) : null;
  const note =
    group === "regions" && provider !== "ozon" && provider !== "all"
      ? c.regionsOnlyOzon
      : group === "regions"
        ? c.regionsNote
        : group === "warehouses"
          ? c.warehousesNote
          : c.productsNote;
  const updated = text(wbData.updated_at ?? ozonData.updated_at ?? rows(stockData.sources)[0]?.updated_at, "");
  return (
    <ScreenLayout page="supply-marketplace" data-p12-tab="marketplace" className="stack dashboard-gap">
      <p className="muted u22-supply-note">
        {note} {group === "warehouses" ? ux.inCount : t.offerUnits}.
        {updated && (
          <>
            {" "}
            {t.sourceDate}: <DateValue value={updated} />
          </>
        )}
      </p>
      {loading ? (
        <State query={loading} />
      ) : group === "regions" && provider !== "ozon" && provider !== "all" ? (
        <EmptyState title={c.noRegionsTitle} reason={c.regionsOnlyOzon} />
      ) : (
        <>
          <SourceFreshness kinds={["stock"]} providers={provider === "all" ? [] : [provider]} />
          <ScreenBlock id="summary" title={c.summary}>
            <div className="kpi-grid">
              <Kpi label={c.rows[group]} value={<Value value={visible.length} />} hint={c.groups[group]} />
              <Kpi label={group === "warehouses" ? terms.marketplaceStock.label : ux.cardStock} value={<Value value={totalStock} />} hint={group === "warehouses" ? ux.inCount : t.offerUnits} />
              <Kpi
                label={group === "warehouses" ? c.deficitPlaces : ux.deliveryQuantity}
                value={
                  <Value
                    value={
                      group === "warehouses"
                        ? summary.reduce((n, r) => n + (r.deficit ?? 0), 0)
                        : totalShip
                    }
                  />
                }
                hint={group === "warehouses" ? c.deficitHint : ux.replenishFor(group === "regions" ? regionsDays : days)}
              />
            </div>
          </ScreenBlock>
          {summary.length > 0 && (
            <ScreenBlock id="chart" title={group === "products" && provider !== "all" ? c.topProducts : c.byGroup[group]}>
              <Card title={group === "products" && provider !== "all" ? c.topProducts : c.byGroup[group]}>
                <Suspense fallback={<Skeleton rows={4} />}>
                  <Chart
                    id={`supply.marketplace.${group}`}
                    type="bar"
                    aggregation="none"
                    label={group === "products" && provider !== "all" ? c.topProducts : c.byGroup[group]}
                    labels={summary.map((r) => r.name)}
                    values={summary.map((r) => r.value)}
                    pointAttention={(point) => attentionOf(visible.find((row) => row.name === point.label)?.attention)}
                    unit={chartCopy.units}
                    basis={group === "warehouses" ? terms.marketplaceStock.help : t.offerUnits}
                  />
                </Suspense>
              </Card>
            </ScreenBlock>
          )}
          <ScreenBlock id="registry" title={c.tab}>
            <Card title={`${c.tab} · ${c.groups[group]}`}>
              <AttentionFilter {...filtered.controls} />
              {visible.length ? (
                <DataTable
                  tableId={`supply.marketplace.${group}`}
                  defaultWrap={2}
                  caption={`${c.tab} · ${c.groups[group]}`}
                  data={visible}
                  columns={columns}
                  virtual={visible.length > 40}
                />
              ) : (
                <EmptyState title={t.empty} reason={search ? t.noMatches : c.empty} />
              )}
            </Card>
          </ScreenBlock>
        </>
      )}
    </ScreenLayout>
  );
}
