import { Term } from "../../help/Term";
import { date } from "../../lib/format";
import type { ReactNode } from "react";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { ExplainValue } from "../../explain/ExplainValue";
import { fixedPeriod, type ExplainRequest, type Period } from "../../explain/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { lazy, Suspense, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Card, Select, EmptyState, Skeleton } from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { a7, analysisPlain } from "../insights/analyses-copy";
import { sales as t } from "./copy";
import { providerName, type Filters } from "./model";
import Chart from "./Chart";
import { amount } from "../insights/model";
import "../insights/analyses.css";
import PriceAdvice from "../ai/PriceAdvice";
const PriceScatter = lazy(() => import("./PriceScatter"));
function explain(period: Period, view: string, metric: string, provider: string, sku?: string, day?: string): ExplainRequest {
  return { source: "sales_analysis", metric, period, filters: { view, provider, sku, day, provider_total: !sku } };
}
export function Elasticity({ filters }: { filters: Filters }) {
  const query = useQuery({
    queryKey: ["platform", "sales", "elasticity", filters],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/sales/elasticity", { params: { query: filters }, signal }),
      ),
  });
  const [selected, setSelected] = useState("");
  const attention = useAttentionFilter(query.data?.items ?? [], (row) => !!row.attention);
  const rows = attention.rows;
  const item =
    rows.find((r) => `${r.id}:${r.provider}` === selected) ?? rows[0];
  const points = [...(item?.points ?? [])].sort(
    (a, b) => Number(a.price) - Number(b.price),
  );
  return (
    <ScreenLayout page="sales:elasticity" className="stack dashboard-gap">
      <QueryState query={query} />
      {query.data && (
        <>
          <p className="muted">{analysisPlain.elasticity.question}. {query.data.reason ?? a7.elasticityMethod} <Term id="elasticity" /></p>
          <p className="muted">{date(query.data.period.since)} — {date(query.data.period.until)}</p>
          {item && <PriceAdvice key={item.id} sku={item.id} />}
          <Select
            label={t.product}
            value={item ? `${item.id}:${item.provider}` : ""}
            onChange={setSelected}
            options={rows.map((r) => ({
              value: `${r.id}:${r.provider}`,
              label: r.name.endsWith(providerName(r.provider))
                ? r.name
                : `${r.name} · ${providerName(r.provider)}`,
            }))}
          />
          <ScreenBlock
            id="details"
            title={blockTitle(a7.elasticity, layoutCopy.details)}
          >
            <Card title={a7.elasticity}>
            <AttentionFilter {...attention.controls} />
            {rows.length ? (
              <DataTable
                tableId="sales.elasticity"
                caption={a7.elasticity}
                data={rows}
                columns={[
                  {
                    accessorKey: "name",
                    header: t.product,
                    cell: ({ row }) => (
                      <button
                        className="p5-link"
                        onClick={() =>
                          setSelected(
                            `${row.original.id}:${row.original.provider}`,
                          )
                        }
                      >
                        {row.original.name}
                      </button>
                    ),
                  },
                  {
                    accessorKey: "provider",
                    header: t.provider,
                    cell: ({ row }) => providerName(row.original.provider),
                  },
                  {
                    accessorKey: "steps",
                    header: a7.steps,
                    meta: { numeric: true },
                  },
                  {
                    accessorKey: "elasticity",
                    header: a7.elasticity,
                    meta: { numeric: true },
                    cell: ({ row }) => <ExplainValue
                      request={explain(query.data!.period, "elasticity", "elasticity", row.original.provider, row.original.id)}
                      attention={row.original.attention}>{amount(row.original.elasticity)}</ExplainValue>,
                  },
                  { accessorKey: "confidence", header: a7.confidence },
                ]}
              />
            ) : (
              <EmptyState title={a7.unavailable} reason={a7.elasticityNoData} />
            )}
          </Card>
          </ScreenBlock>
          {item && (
            <ScreenBlock
              id="details-1"
              title={blockTitle(
                `${a7.priceUnits} · ${item.name}`,
                layoutCopy.details,
              )}
            >
              <Card title={`${a7.priceUnits} · ${item.name}`}>
              <Suspense fallback={<Skeleton rows={4} />}>
                <PriceScatter points={points} />
              </Suspense>
              <DataTable
                tableId="sales.elasticity.points"
                caption={a7.priceUnits}
                data={points}
                columns={[
                  { accessorKey: "day", header: t.date, cell: ({ row }) => date(row.original.day) },
                  {
                    accessorKey: "price",
                    header: a7.buyerPrice,
                    meta: { numeric: true },
                    cell: ({ row }) => amount(row.original.price, "₽"),
                  },
                  {
                    accessorKey: "units",
                    header: a7.unitsWeek,
                    meta: { numeric: true },
                    cell: ({ row }) => <ExplainValue
                      request={explain(query.data!.period, "elasticity", "elasticity", item.provider, item.id, row.original.day)}
                      attention={row.original.attention}>{amount(row.original.units)}</ExplainValue>,
                  },
                  {
                    accessorKey: "market_change",
                    header: a7.control,
                    meta: { numeric: true },
                    cell: ({ row }) => amount(row.original.market_change, "%"),
                  },
                ]}
              />
            </Card>
            </ScreenBlock>
          )}
        </>
      )}
    </ScreenLayout>
  );
}
export function Seasonality({ filters }: { filters: Filters }) {
  const query = useQuery({
    queryKey: ["platform", "sales", "seasonality", filters],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/sales/seasonality", {
          params: { query: filters },
          signal,
        }),
      ),
  });
  return (<Card title={a7.index}>
      <QueryState query={query} />
      {query.data && (
        <>
          <p className="muted">{query.data.reason}</p>
          <Chart
            id="sales.seasonality"
            label={a7.index}
            type="line"
            aggregation="none"
            labels={query.data.items.map((r) => r.month)}
            values={query.data.items.map((r) =>
              r.index === null ? null : Number(r.index),
            )}
            unit="×"
          />
        </>
      )}
    </Card>);
}
export function Buyouts({ filters }: { filters: Filters }) {
  const query = useQuery({
    queryKey: ["platform", "sales", "buyouts", filters],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/sales/buyouts", { params: { query: filters }, signal }),
      ),
  });
  const attention = useAttentionFilter(query.data?.items ?? [], (row) => !!row.attention);
  const ranked = attention.rows.filter(row => row.buyout != null || row.returns_rate != null).slice(0, 5);
  return (<Card title={a7.buyouts}>
      <QueryState query={query} />
      {query.data && (
        <>
          <p className="muted">{a7.buyoutFormula}</p>
          <AttentionFilter {...attention.controls} />
          <div className="row">
            {query.data.providers.map((p) => (
              <span key={p.provider}>
                {providerName(p.provider)} · {a7.buyout}:{" "}
                <ExplainValue request={explain(query.data!.period, "buyouts", "buyout", p.provider)} attention={p.attention}>
                  {amount(p.buyout, "%")}
                </ExplainValue>
              </span>
            ))}
          </div>
          {ranked.length ? <DataTable
            tableId="sales.buyouts"
            caption={a7.buyouts}
            data={ranked}
            columns={[
              { accessorKey: "name", header: t.product },
              {
                accessorKey: "buyout",
                header: a7.buyout,
                meta: { numeric: true },
                cell: ({ row }) => <ExplainValue request={explain(query.data!.period, "buyouts", "buyout", filters.provider, row.original.id)} attention={row.original.attention}>
                  {amount(row.original.buyout, "%")}
                </ExplainValue>,
              },
              {
                accessorKey: "returns_rate",
                header: a7.returns,
                meta: { numeric: true },
                cell: ({ row }) => <ExplainValue request={explain(query.data!.period, "buyouts", "returns_rate", filters.provider, row.original.id)}>
                  {amount(row.original.returns_rate, "%")}
                </ExplainValue>,
              },
            ]}
          /> : <p className="muted">{a7.noBuyoutByProduct}</p>}
        </>
      )}
    </Card>);
}
export function ChannelMargins({ month, footer }: { month: string; footer: ReactNode }) {
  const params = new URLSearchParams(location.search);
  const incoming = params.get("period");
  const period =
    incoming?.split(":").at(-1)?.slice(0, 7) === month ? incoming : month;
  const provider = (params.get("provider") ?? "all") as Filters["provider"];
  const query = useQuery({
    queryKey: ["platform", "finance", "channels", period, provider],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/finance/channels", {
          params: { query: { period, provider } },
          signal,
        }),
      ),
  });
  const request = (metric: string, provider: string): ExplainRequest | undefined => query.data ? ({
    source: "marketplace_finance", metric, period: fixedPeriod(query.data.period), filters: { provider },
  }) : undefined;
  return (<Card title={a7.channels} footer={footer}>
      <p className="muted">{a7.channelBasis}</p>
      <QueryState query={query} />
      {query.data && (
        <DataTable
          tableId="finance.channel-margins"
          caption={a7.channels}
          data={query.data.items}
          columns={[
            {
              accessorKey: "id",
              header: t.provider,
              cell: ({ row }) => providerName(row.original.id),
            },
            {
              accessorKey: "revenue",
              header: "Выручка без возвратов, ₽",
              meta: { numeric: true },
              cell: ({ row }) => <ExplainValue request={request("revenue", row.original.id)}>{amount(row.original.revenue, "₽")}</ExplainValue>,
            },
            {
              accessorKey: "profit",
              header: a7.contribution,
              meta: { numeric: true },
              cell: ({ row }) => <ExplainValue request={request("profit", row.original.id)}><span title={row.original.profit == null ? "Не хватает начислений или расходов на рекламу для расчёта" : undefined}>{amount(row.original.profit, "₽")}</span></ExplainValue>,
            },
            {
              accessorKey: "margin",
              header: "Маржа до рекламы, %",
              meta: { numeric: true },
              cell: ({ row }) => <ExplainValue request={request("margin", row.original.id)}><span title={row.original.margin == null ? "Не хватает данных о прибыли или выручке" : undefined}>{amount(row.original.margin, "%")}</span></ExplainValue>,
            },
          ]}
        />
      )}
    </Card>);
}
