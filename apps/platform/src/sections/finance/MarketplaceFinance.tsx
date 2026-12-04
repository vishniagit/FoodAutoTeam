import { useAddressTab } from "../../experience/Navigation";
import { ExplainValue } from "../../explain/ExplainValue";
import type { ExplainRequest } from "../../explain/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { ExportButton } from "../../ui/WorkbookExport";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Toolbar, Badge, Kpi } from "../../ui/primitives";
import { monthLabel, response, list, record, text } from "./model";
import { State, NoData, Value } from "./shared";
import { a } from "./advanced-copy";
import WbReportImport from "./WbReportImport";
import { key, NativeSelect, Rows, exportWorkbook } from "./advanced-shared";
export default function MarketplaceFinance({
  month,
  me,
}: {
  month: string;
  me: { permissions: string[] };
}) {
  const [provider, setProvider] = useAddressTab(["wb", "ozon"], "wb", "provider");
  const [kind, setKind] = useState<"fees" | "products" | "reports" | "operations">(
      "fees",
    ),
    [q, setQ] = useState(""),
    [category, setCategory] = useState(""),
    [report, setReport] = useState(""),
    [account, setAccount] = useState(""),
    [offset, setOffset] = useState(0);
  const since = `${month}-01`,
    until = new Date(
      Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)), 0),
    )
      .toISOString()
      .slice(0, 10);
  const request = (metric: string, article?: string, sku?: string): ExplainRequest => ({
    source: "marketplace_finance", metric, period: { since, until },
    filters: { view: "fees", provider, q, category, article, sku },
  });
  const fees = useQuery({
    queryKey: key("fees", month, provider, q, category),
    enabled: kind === "fees",
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/fees", {
          params: { query: { month, provider, q, category } },
        }),
      ),
  });
  const wb = useQuery({
    queryKey: key("wb", month, report, account),
    enabled: kind !== "fees",
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/wb", {
          params: {
            query: {
              since,
              until,
              report: report || undefined,
              account_id: account || undefined,
            },
          },
        }),
      ),
  });
  const operations = useQuery({
    queryKey: key("wb-operations", month, report, account, q, category, offset),
    enabled: kind === "operations",
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/wb/operations", {
          params: {
            query: {
              since,
              until,
              report: report || undefined,
              account_id: account || undefined,
              q,
              category: category as "" | "commission",
              offset,
              limit: 50,
            },
          },
        }),
      ),
  });
  const query =
      kind === "fees" ? fees : kind === "operations" ? operations : wb,
    data = record(query.data),
    wbData = record(wb.data);
  const rows =
    kind === "fees" || kind === "operations"
      ? list(data.items)
      : list(data[kind])
          .map((r) => ({ ...r, ...record(r.total) }))
          .filter((r) =>
            `${text(r.code, "")} ${text(r.name, "")} ${text(r.id, "")} ${text(r.account, "")}`
              .toLowerCase()
              .includes(q.toLowerCase()),
          );
  return (
    <ScreenLayout page="finance:marketplace">
      <>
      <h2>{a.tabs.marketplace}</h2>
      <Toolbar>
        <NativeSelect
          label={a.provider}
          value={provider}
          onChange={(v) => {
            setProvider(v as typeof provider);
            setKind("fees");
            setReport("");
            setAccount("");
          }}
          options={[
            { value: "wb", label: "WB" },
            { value: "ozon", label: "Ozon" },
          ]}
        />
        <NativeSelect
          label={a.view}
          value={kind}
          onChange={(v) => {
            setKind(v as typeof kind);
            setOffset(0);
          }}
          options={[
            { value: "fees", label: a.fees },
            ...(provider === "wb"
              ? [
                  { value: "products", label: a.products },
                  { value: "reports", label: a.reports },
                  { value: "operations", label: a.operations },
                ]
              : []),
          ]}
        />
        <Input
          label={a.search}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
          }}
        />
        {(kind === "fees" || kind === "operations") && (
          <NativeSelect
            label={a.category}
            value={category}
            onChange={(v) => {
              setCategory(v);
              setOffset(0);
            }}
            options={[
              { value: "", label: a.all },
              ...list(record(fees.data).categories).map((c) => ({
                value: text(c.value),
                label: text(c.label),
              })),
            ]}
          />
        )}
        <ExportButton
          disabled={query.isPending}
          label={a.export}
          run={() =>
            exportWorkbook({
              month,
              provider,
              kind,
              q,
              category,
              report: report || null,
              account_id: account || null,
            })
          }
        />
      </Toolbar>
      {kind !== "fees" && (
        <Toolbar>
          <NativeSelect
            label={a.headings.account}
            value={account}
            onChange={(v) => {
              setAccount(v);
              setReport("");
              setOffset(0);
            }}
            options={[
              { value: "", label: a.all },
              ...list(wbData.accounts).map((c) => ({
                value: text(c.id),
                label: text(c.label),
              })),
            ]}
          />
          <NativeSelect
            label={a.reports}
            value={report}
            onChange={(v) => {
              setReport(v);
              setOffset(0);
            }}
            options={[
              { value: "", label: a.all },
              ...list(wbData.reports).map((r) => ({
                value: text(r.key),
                label: `${text(r.id)} · ${text(r.account)}`,
              })),
            ]}
          />
        </Toolbar>
      )}
      {provider === "wb" &&
        kind !== "fees" &&
        me.permissions.includes("finance.write") && (
          <WbReportImport accounts={list(wbData.accounts)} month={month} />
        )}
      <State query={query} />
      {query.data && (
        <>
          {kind === "fees" ? (
            <>
              <p className="muted">{a.pnlScope}</p>
                <ScreenBlock id="summary" title={layoutCopy.summary}>
                  {/* F21 (V20 №15): shared KPI tiles; amounts that do not fit go one per line. */}
                  <div className="kpi-grid" data-count={3}>
                {[
                  [category ? a.total : a.marketplaceTotal, data.total, "total"],
                  ["Удержания площадки без рекламы и компенсаций", data.marketplace_costs, "marketplace_costs"],
                  [a.pnl, data.pnl_channel_amount, "pnl_channel_amount"],
                  [a.difference, data.difference, "difference"],
                ].map(([label, value, metric]) => (
                  <Kpi
                    key={text(label)}
                    label={text(label)}
                    explain={request(text(metric))}
                    value={<Value value={value} reason={`Нет подтверждённых удержаний P&L за ${monthLabel(month)}. Проверьте отчёт площадки и P&L.`} />}
                  />
                ))}
              </div>
                </ScreenBlock>
                {!data.complete && (
                <Badge tone="warning">
                    {text(data.reason, a.preliminary)}
                  </Badge>
                )}
                <ScreenBlock id="totals" title={a.fullTotal}>
                  <Rows tableId={`finance.marketplace.${kind}`}
                rows={list(data.lines)}
                columns={["label", "amount"]}
                render={(row, column) => column === "amount" ? <ExplainValue request={request("amount", text(row.code))} label={text(row.label)}><Value value={row.amount} /></ExplainValue> : undefined}
                caption={a.fullTotal}
              />
                </ScreenBlock>
              </>
          ) : (
            !wbData.ready && (
              <NoData
                reason={
                  list(wbData.quality).length
                    ? text(wbData.quality)
                    : a.emptyReason
                }
              />
            )
          )}
            <ScreenBlock id="registry" title={a.tabs.marketplace}>
              {rows.length ? (
            <Rows tableId={`finance.marketplace.${kind}.rows`}
              rows={rows}
              render={(row, column) => kind === "fees" && column === "amount" ? <ExplainValue request={request("amount", text(row.kind), text(row.id))} label={text(row.name)}><Value value={row.amount} /></ExplainValue> : undefined}
              columns={
                kind === "fees"
                  ? ["code", "name", "label", "amount"]
                  : kind === "reports"
                    ? [
                        "id",
                        "account",
                        "since",
                        "until",
                        "revenue",
                        "deductions",
                        "payout",
                      ]
                    : kind === "operations"
                      ? [
                          "day",
                          "code",
                          "name",
                          "operation",
                          "revenue",
                          "payout",
                        ]
                      : ["code", "name", "revenue", "deductions", "payout"]
              }
              caption={a.tabs.marketplace}
            />
          ) : (
            <NoData />
          )}
            </ScreenBlock>
            {kind === "operations" && (
            <div className="toolbar">
              <Button disabled={!offset} onClick={() => setOffset(offset - 50)}
                >
                  {a.back}
              </Button>
              <Button
                disabled={!data.has_more}
                onClick={() => setOffset(offset + 50)}
              >
                {a.more}
              </Button>
            </div>
          )}
        </>
      )}
    </>
    </ScreenLayout>
  );
}
