import { AttentionTable } from "../../explain/AttentionFilter";
import { ExplainValue } from "../../explain/ExplainValue";
import { fixedPeriod, type ExplainRequest } from "../../explain/model";
import { AttentionIcon } from "../../ui/Attention";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Input,
  Button,
  Card,
  EmptyState,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Data, response as result } from "../tables/shared";
import { ExportButton, PrintArea, PrintButton } from "../reports/ExportPrint";
import { DateValue } from "../../ui/Operations";
import { FieldHelp } from "../../help/FieldHelp";
import { date } from "../../lib/format";
import { money, number } from "./p17-model";
import { periodLabel } from "../../ui/PeriodPicker";
import { providerName, type Filters } from "./model";
import type { components } from "../../api/schema";
import { p17 as t } from "./p17-copy";
import MarketplaceSummary from "./MarketplaceSummary";
type Breakdown = NonNullable<components["schemas"]["SalesExport"]["breakdown"]>;
type Sort = components["schemas"]["SalesExport"]["sort"];

export default function MarketplaceReport({
  filters,
  me,
}: {
  filters: Filters;
  me: Me;
}) {
  const [breakdown, setBreakdown] = useState<Breakdown>("sku"),
    [q, setQ] = useState(""),
    [sort, setSort] = useState<Sort>("source"),
    [jobId, setJobId] = useState("");
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [
      "platform",
      "sales",
      "marketplaces",
      filters.period,
      filters.provider,
      breakdown,
      q,
      sort,
      filters.compare,
    ],
    queryFn: () =>
      result(
        api.GET("/v3/sales/marketplaces", {
          params: { query: { ...filters, breakdown, q, sort } },
        }),
      ),
    staleTime: 60_000,
  });
  // H18: the summary and charts always read the SKU breakdown of the whole period
  // (the same request as the table with default settings, so it is fetched once).
  const summary = useQuery({
    queryKey: [
      "platform",
      "sales",
      "marketplaces",
      filters.period,
      filters.provider,
      "sku",
      "",
      "source",
      filters.compare,
    ],
    queryFn: () =>
      result(
        api.GET("/v3/sales/marketplaces", {
          params: {
            query: { ...filters, breakdown: "sku", q: "", sort: "source" },
          },
        }),
      ),
    staleTime: 60_000,
  });
  const job = useQuery({
    queryKey: ["platform", "sales", "marketplace-job", jobId],
    queryFn: async () => {
      const data = await result(
        api.GET("/v3/sales/marketplaces/jobs/{job_id}", {
          params: { path: { job_id: jobId } },
        }),
      );
      if (!["queued", "running"].includes(data.status))
        void client.invalidateQueries({
          queryKey: ["platform", "sales", "marketplaces"],
        });
      return data;
    },
    enabled: !!jobId,
    refetchInterval: (q) =>
      !q.state.error &&
      (!q.state.data || ["queued", "running"].includes(q.state.data.status))
        ? 3000
        : false,
  });
  const sync = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/sales/marketplaces/sync", {
          body: {
            since: query.data!.period.since,
            until: query.data!.period.until,
            provider: filters.provider,
          },
        }),
      ),
    onSuccess: (data) => setJobId(data.id),
  });
  const request = (metric: string, provider: string, key?: string): ExplainRequest | undefined => query.data ? ({
    source: "sales_summary", metric, period: fixedPeriod(query.data.period),
    compare: filters.compare === "none" ? null : filters.compare,
    filters: { view: "marketplace", provider, rounded: true, ...(key ? { [breakdown]: key } : {}) },
  }) : undefined;
  const busy =
    sync.isPending ||
    (!!jobId && (!job.data || ["queued", "running"].includes(job.data.status)));
  return (
    <ScreenLayout page="sales:marketplaces" className="stack p17-marketplace">
      <Toolbar>
        <Input
          label={t.search}
          type="search"
          maxLength={120}
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <Select
          label={t.sort}
          value={sort}
          onChange={(value) => setSort(value as Sort)}
          options={[...t.sorts]}
        />
        <Select
          label={t.breakdown}
          value={breakdown}
          onChange={(v) => setBreakdown(v as Breakdown)}
          options={[...t.breakdowns]}
        />
        <ExportButton
          disabled={!query.data}
          run={() =>
            result(
              api.POST("/v3/sales/export", {
                body: { ...filters, tab: "marketplaces", breakdown, q, sort },
              }),
            )
          }
        />
        <PrintButton disabled={!query.data} />
        {me.permissions.includes("marketplace_reports.sync") && (
          <span className="field-with-help">
            <Button disabled={!query.data || busy} onClick={() => sync.mutate()}>
              {t.sync}
            </Button>
            <FieldHelp title={t.sync} text={t.syncHelp} />
          </span>
        )}
      </Toolbar>
      {jobId && (
        <p role="status">
          {t.queued}{" "}
          {job.data && (t.statuses[job.data.status] ?? job.data.status)} ·{" "}
          {job.data?.progress}
        </p>
      )}
      {(sync.error || job.error) && (
        <p role="alert">{(sync.error || job.error)?.message}</p>
      )}
      <QueryState query={query} />
      {query.data && (
        <PrintArea
          title={t.report}
          period={periodLabel(filters.period)}
          calculatedAt={query.data.calculated_at}
        >
          <p className="muted small">{t.operational}</p>
          {summary.data && (
            <MarketplaceSummary
              report={summary.data}
              compare={filters.compare ?? "none"}
            />
          )}
          {query.data.sources.map((source) => (
            <ScreenBlock
              id={`details-${String(source.provider).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
              key={source.provider}
              title={blockTitle(
                `${t.details} · ${providerName(source.provider)}`,
                layoutCopy.details,
              )}
            >
              <Card
              key={source.provider}
              title={`${t.details} · ${providerName(source.provider)}`}
              aside={
                <Badge tone={source.complete ? "success" : "warning"}>
                  {source.complete ? t.complete : t.partial}
                </Badge>
              }
            >
              {source.updated_at && (
                <p className="muted small">
                  {t.updated}:{" "}
                  <DateValue value={source.updated_at} time zone="Europe/Moscow" />
                </p>
              )}
              {source.reason && <p role="status">{source.reason}</p>}
              {source.next_retry_at && (
                  <p>
                    <DateValue value={source.next_retry_at} time zone="Europe/Moscow" />
                  </p>
                )}
              {source.rows.length ? (
                <AttentionTable rows={source.rows} marked={(row) => !!row.attention}>{(visible) => (
                <Data tableId={`sales.marketplace.${source.provider}`}
                  caption={providerName(source.provider)}
                  headings={[
                    t.name,
                    t.sku,
                    t.salesUnits,
                    t.returnUnits,
                    t.returnsShare,
                    t.salesAmount,
                    t.returnAmount,
                    t.net,
                  ]}
                >
                  {visible.map((row) => (
                    <tr key={row.key}>
                      <th scope="row">
                        {row.attention && <AttentionIcon level={row.attention.level} />}
                        {row.product_id ? (
                          <a href={`/products/${row.product_id}`}>
                              {row.name}
                            </a>
                          ) : breakdown === "day" ? (
                          date(row.key)
                        ) : (
                          row.name
                        )}
                      </th>
                      <td>
                        {breakdown === "sku" ? (
                          // H18: SKU over article — two short lines instead of one wide one.
                          <span className="mp-codes" title={`${row.key} / ${row.article}`}>
                            <span>{row.key}</span>
                            {row.article && <span>{row.article}</span>}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="numeric">
                          <ExplainValue request={request("sales_quantity", source.provider, row.key)}>{number(row.sales_quantity)}</ExplainValue>
                        </td>
                        <td className="numeric">
                          <ExplainValue request={request("returns_quantity", source.provider, row.key)}>{number(row.returns_quantity)}</ExplainValue>
                        </td>
                        <td
                        className="numeric"
                        title={
                          row.returns_share == null ? t.noShare : undefined
                        }
                      >
                        <ExplainValue request={request("returns_share", source.provider, row.key)} attention={row.attention}>{number(row.returns_share)}</ExplainValue>
                      </td>
                      <td className="numeric"><ExplainValue request={request("sales_amount", source.provider, row.key)}>{money(row.sales_amount)}</ExplainValue></td>
                      <td className="numeric"><ExplainValue request={request("returns_amount", source.provider, row.key)}>{money(row.returns_amount)}</ExplainValue></td>
                      <td className="numeric"><ExplainValue request={request("net_amount", source.provider, row.key)}>{money(row.net_amount)}</ExplainValue></td>
                    </tr>
                  ))}
                  {source.totals && (
                    <tr>
                      <th scope="row" colSpan={2}>
                        {t.total}
                      </th>
                      {[
                        "sales_quantity",
                        "returns_quantity",
                        "returns_share",
                        "sales_amount",
                        "returns_amount",
                        "net_amount",
                      ].map((key) => (
                        <td className="numeric" key={key}
                            data-metric={`${source.provider}:${key}`}
                          >
                            <ExplainValue request={request(key, source.provider)}>
                              {key === "returns_share" ? number(source.returns_share)
                                : key.endsWith("amount") ? money(source.totals![key]) : number(source.totals![key])}
                            </ExplainValue>
                        </td>
                      ))}
                    </tr>
                  )}
                </Data>
                )}</AttentionTable>
              ) : (
                <EmptyState
                  reason={q ? t.noMatch : (source.reason ?? t.noRows)}
                />
              )}
              <p className="muted small">{source.notes}</p>
            </Card>
            </ScreenBlock>
          ))}
        </PrintArea>
      )}
    </ScreenLayout>
  );
}
