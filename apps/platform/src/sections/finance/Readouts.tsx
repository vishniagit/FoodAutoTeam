import { ExplainValue } from "../../explain/ExplainValue";
import { payoutCopy, payoutTotals, PayoutBankWarning, PayoutReceived, Unreconciled } from "./PayoutStatus";
import { bank } from "../../i18n/bank";
import { attentionOf, monthPeriod } from "../../explain/model";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { AttentionIcon } from "../../ui/Attention";
import { useExplain } from "../../explain/context";
import { a7 } from "../insights/analyses-copy";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { ChannelMargins } from "../sales/A7Analytics";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { DrillLink, useDrillDown, useScreenParams } from "../../experience/Navigation";
import { Suspense, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import {
  Badge,
  Button,
  Card,
  Input,
  Kpi,
  Select,
  Skeleton,
  Toolbar,
} from "../../ui/primitives";
import { date } from "../../lib/format";
import { f2 } from "./f2Copy";
import { unitSync } from "./unit-sync-copy";
import { f } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import { list, monthLabel, number, record, response, text } from "./model";
import { financeKey, NoData, State, Table, Value } from "./shared";
import { ExportButton } from "./InputShared";
const Chart = lazy(() => import("../../ui/Chart"));
export function Structure({ months }: { months: string[] }) {
  const explain = useExplain();
  const request = (month: string, key: string, metric: string) => ({
    source: "cashflow" as const, metric, period: monthPeriod(month), filters: { view: "structure", key },
  });
  const drill = useDrillDown();
  const queries = useQueries({
    queries: months.map((month) => ({
      queryKey: [...financeKey, "structure", month],
      queryFn: () =>
        response(
          api.GET("/v3/finance/structure", {
            params: { query: { period: month } },
          }),
        ),
      staleTime: 60_000,
    })),
  });
  const latest = queries.at(-1)?.data;
  return (
    <ScreenLayout page="finance:structure" className="p6-expense-structure">
      <>
      <Toolbar>
        <ExportButton body={{ kind: "structure", months: months.join(",") }} />
      </Toolbar>
      {queries.map((q, i) => (
        <State key={months[i]} query={q} />
      ))}
      {latest && (
        <>
            <ScreenBlock
              id="details"
              title={blockTitle(f.tabs.structure, layoutCopy.details)}
            >
              <Card
            title={f.tabs.structure}
            aside={
              <Badge tone={latest.frozen ? "success" : "info"}>
                {latest.frozen ? f.closed : monthLabel(months.at(-1)!)}
              </Badge>
            }
          >
            <p>{f.expenseTotal(monthLabel(months.at(-1)!))} <Value value={number(latest.total.revenue) === null || number(latest.total.profit_net) === null ? null : Number(latest.total.revenue) - Number(latest.total.profit_net)} /></p>
            {latest.rows.length ? (
              <>
                <Suspense fallback={<Skeleton rows={4} />}>
                  <Chart
                    type="bar"
                    id="finance.structure"
                    pointIds={latest.rows.map((r) => text(r.key))}
                    onPointClick={(point) => {
                      if (point.pointId && explain) explain(request(months.at(-1)!, point.pointId, "amount"));
                      else if (point.pointId)
                        drill(
                          `/finance?tab=source&month=${months.at(-1)}&structure=${encodeURIComponent(point.pointId)}`,
                        );
                    }}
                    label={f.tabs.structure}
                    unit={f.rubles}
                    values={latest.rows.map((r) => number(r.amount))}
                    labels={latest.rows.map((row) => text(row.key).endsWith("compensation") ? f.expenseCompensation : text(row.label))}
                  />
                </Suspense>
                <Table
                  tableId="finance.readouts.1"
                  columnIds={["article", ...months, "share", "source"]}
                  caption={f.tabs.structure}
                  headings={[
                    f.article,
                    ...months.map(monthLabel),
                    f.share,
                    f.source,
                  ]}
                >
                  {latest.rows.map((row, i) => (
                    <tr key={text(row.key, String(i))}>
                      <th scope="row">
                        <DrillLink
                          href={`/finance?tab=source&month=${months.at(-1)}&structure=${encodeURIComponent(text(row.key))}`}
                          title={text(row.key).endsWith("compensation") ? f.expenseCompensation : text(row.label)}
                        />
                      </th>
                      {queries.map((q, j) => {
                        const r = q.data?.rows.find(
                              (r) => r.key === row.key,
                            );
                            return (
                          <td className="numeric" key={months[j]}>
                            <ExplainValue request={r ? request(months[j], text(r.key), "amount") : undefined} label={text(row.label)}>
                              <Value value={r?.amount} reason={text(r?.source)} />
                            </ExplainValue>
                            {r && r.complete === false && (
                              <small className="p6-cell-status">
                                {f.preliminary}
                              </small>
                            )}
                          </td>
                        );
                      })}
                      <td>
                        <ExplainValue request={request(months.at(-1)!, text(row.key), "share")} label={text(row.label)}>
                          <Value value={row.share} percent />
                        </ExplainValue>
                      </td>
                      <td className="pnl-issue" title={text(row.source)}>
                        {text(row.source)}
                      </td>
                    </tr>
                  ))}
                </Table>
              </>
            ) : (
              <NoData />
            )}
          </Card>
            </ScreenBlock>
            {latest.quality.length > 0 && (
              <ScreenBlock
                id="details-1"
                title={blockTitle(f.needsReview, layoutCopy.details)}
              >
                <Card title={f.needsReview}>
              <ul>
                {latest.quality.map((q, i) => (
                  <li key={i}>
                    {text(q.title, text(q.label, text(q.reason)))}{" "}
                    <DrillLink href="/settings?tab=synchronizations" title="Проверить загрузку данных" />
                  </li>
                ))}
              </ul>
            </Card>
              </ScreenBlock>
            )}
        </>
      )}
    </>
    </ScreenLayout>
  );
}
export function Unit({ month }: { month: string }) {
  const explain = useExplain();
  const unitRequest = (metric: string, offer: unknown) => ({ source: "unit" as const, metric, filters: { offer: text(offer) }, period: monthPeriod(month) });
  const drill = useDrillDown();
  const query = useQuery({
    queryKey: [...financeKey, "unit", month],
    queryFn: () =>
      response(api.GET("/v3/finance/unit", { params: { query: { month } } })),
    staleTime: 60_000,
  });
  const [search, setSearch] = useState("");
  const [provider, setProvider] = useState("all");
  const matched = list(query.data?.sources.items).filter(
    (r) =>
      (provider === "all" || r.provider === provider) &&
      `${text(r.name)} ${text(r.code)}`
        .toLocaleLowerCase("ru")
        .includes(search.toLocaleLowerCase("ru")),
  );
  const { rows, controls } = useAttentionFilter(matched, (row) => !!attentionOf(row.attention));
  const unlinked = record(query.data?.sources.unlinked);
  const comparisons = rows.filter(
    (r) =>
      record(r.file_plan).source_ref || record(r.fulfillment).per_unit != null,
  );
  const unlinkedScope =
    provider === "all"
      ? unlinked
      : record(record(unlinked.by_provider)[provider]);
  return (
    <ScreenLayout page="finance:unit">
      <>
      <ScreenBlock id="channels" title={a7.channels}>
        <ChannelMargins month={month} footer={
          <p className="muted small">{f.channelRevenueBasis}{" "}
            <DrillLink href={`/finance?tab=source&month=${month}`} title={f.profitBreakdown} />
          </p>
        } />
      </ScreenBlock>
        {query.data && list(query.data.scenarios.items).length > 0 && (
          <SavedUnitScenarios month={month} scenarios={list(query.data.scenarios.items)} />
        )}
        {!!unlinkedScope.count && (
          <ScreenBlock
            id="details"
            title={blockTitle(f2.unlinked, layoutCopy.details)}
          >
            <Card title={f2.unlinked}>
          <Value value={unlinkedScope.revenue} />
        </Card>
          </ScreenBlock>
        )}
      <State query={query} />
      {query.data && (
          <ScreenBlock
            id="details-1"
            title={blockTitle(unitSync.planTitle, layoutCopy.details)}
          >
            <Card title={unitSync.planTitle}>
      <Toolbar>
        <ExportButton
          body={{
            kind: "unit",
            months: month,
            q: search,
            provider: provider as "all" | "wb" | "ozon" | "ym",
          }}
        />
        <Input
          label={f.search}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select
          label={f.provider}
          value={provider}
          options={[
            { value: "all", label: f.allProviders },
            ...Object.entries(f.providers).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
          onChange={setProvider}
        />
      </Toolbar>
          {comparisons.length ? (
            <Table
              tableId="finance.readouts.2"
              caption={unitSync.planTitle}
              headings={[
                f.code,
                f.provider,
                unitSync.plan,
                unitSync.actual,
                unitSync.delta,
                unitSync.ff,
              ]}
            >
              {comparisons.map((r, index) => (
                <tr key={text(r.offer_id, String(index))}>
                  <th scope="row">{text(r.code)}</th>
                  <td>
                    {f.providers[r.provider as keyof typeof f.providers] ||
                      text(r.provider)}
                  </td>
                  <td className="numeric">
                    <Value
                      value={record(r.file_plan).profit}
                      reason={text(
                        record(r.file_plan).reason,
                        unitSync.missing,
                      )}
                    />
                  </td>
                  <td className="numeric">
                    <Value
                      value={r.actual_profit_per_unit}
                      reason={unitSync.missing}
                    />
                  </td>
                  <td className="numeric">
                    <Value
                      value={r.actual_minus_plan}
                      reason={unitSync.missing}
                    />
                  </td>
                  <td className="numeric">
                    <ExplainValue request={{ source: "unit_scenarios", metric: "ff", period: monthPeriod(month), filters: { offer: text(r.offer_id) } }}
                      attention={attentionOf(record(r.fulfillment).attention)} label={unitSync.ff}><Value
                      value={record(r.fulfillment).per_unit}
                      reason={text(
                        record(r.fulfillment).reason,
                        unitSync.missing,
                      )}
                    /></ExplainValue>
                    {!!record(r.fulfillment).basis && (
                      <small
                        title={
                          record(r.fulfillment).basis === "ff_norms"
                            ? unitSync.ffFile
                            : unitSync.ffSystem
                        }
                      >
                        {" "}
                        {record(r.fulfillment).basis === "ff_norms"
                          ? unitSync.fileBasis
                          : unitSync.systemBasis}
                      </small>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <NoData reason={unitSync.missing} />
          )}
        </Card>
          </ScreenBlock>
        )}
      {query.data && (
          <ScreenBlock
            id="details-2"
            title={blockTitle(
              `${f.tabs.unit} · ${monthLabel(month)}`,
              layoutCopy.details,
            )}
          >
            <Card title={`${f.tabs.unit} · ${monthLabel(month)}`}>
          <Suspense fallback={<Skeleton rows={5} />}>
            <Chart
              id="finance.unit"
              pointIds={rows.map((_row, index) => String(index))}
              pointAttention={(point) => attentionOf(rows[Number(point.pointId)]?.attention)}
              onPointClick={(point) => {
                const row =
                  point.pointId === undefined
                    ? undefined
                    : rows[Number(point.pointId)];
                if (row && explain) explain(unitRequest("profit", row.offer_id));
                else if (row?.sku_id)
                  drill(
                    `/products/${encodeURIComponent(text(row.sku_id))}?tab=economics&period=${month}&provider=${text(row.provider, provider)}`,
                  );
              }}
              label={chartCopy.unitEconomics}
              type="bar"
              labels={rows.map((r) => text(r.code))}
              values={rows.map((r) => number(r.profit))}
              unit={f.rubles}
              aggregation="none"
              basis={f.missingReason}
            />
          </Suspense>
          <AttentionFilter {...controls} />
          {rows.length ? (
            <Table
              tableId="finance.readouts.3"
              defaultVisible={[0, 1, 2, 3, 4, 6, 9]}
              caption={f.tabs.unit}
              headings={[
                f.code,
                f.name,
                f.provider,
                f.price,
                f.unitCost,
                f.unitExpenses,
                f.profit,
                f.margin,
                f.actualRevenue,
                f.actualProfit,
              ]}
            >
              {rows.map((r, i) => {
                const reason =
                  list(r.actions)
                    .map((a) => text(a.label))
                    .join("; ") || f.missingReason;
                const warning = attentionOf(r.attention);
                return (
                  <tr key={text(r.offer_id, String(i))}>
                    <th scope="row">
                      {warning && <AttentionIcon level={warning.level} />}
                      {r.sku_id ? (
                        <DrillLink
                          href={`/products/${encodeURIComponent(text(r.sku_id))}?tab=economics`}
                          title={text(r.code)}
                          object={{
                            kind: "product",
                            id: text(r.sku_id),
                            title: text(r.name),
                          }}
                        />
                      ) : (
                        text(r.code)
                      )}
                    </th>
                    <td>{text(r.name)}</td>
                    <td>
                          {f.providers[
                            r.provider as keyof typeof f.providers
                          ] ||
                        text(r.account)}
                    </td>
                    {["price", "unit_cost", "expenses", "profit"].map(
                          (key) => (
                      <td className="numeric" key={key}>
                        <ExplainValue request={unitRequest(key, r.offer_id)} attention={key === "profit" ? warning : undefined} label={text(r.code)}>
                          <Value value={r[key]} reason={reason} />
                        </ExplainValue>
                      </td>
                          ),
                        )}
                        <td>
                      <ExplainValue request={unitRequest("margin", r.offer_id)} label={text(r.code)}>
                        <Value value={r.margin} percent reason={reason} />
                      </ExplainValue>
                    </td>
                    <td>
                      <ExplainValue request={unitRequest("actual.revenue", r.offer_id)} label={text(r.code)}><Value value={record(r.actual).revenue} reason={reason} /></ExplainValue>
                    </td>
                    <td>
                      <ExplainValue request={unitRequest("actual.profit", r.offer_id)} label={text(r.code)}><Value value={record(r.actual).profit} reason={reason} /></ExplainValue>
                    </td>
                  </tr>
                );
              })}
            </Table>
          ) : (
            <NoData />
          )}
        </Card>
          </ScreenBlock>
        )}
    </>
    </ScreenLayout>
  );
}
export function Payouts() {
  const query = useQuery({
    queryKey: [...financeKey, "payouts"],
    queryFn: () => response(api.GET("/v3/finance/payouts")),
  });
  const params = useScreenParams();
  const [provider, setProvider] = useState(params.get("provider") ?? "all");
  const [waitingOnly, setWaitingOnly] = useState(false);
  const scope = query.data?.items.filter((row) => provider === "all" || row.provider === provider);
  const { waiting: awaiting, waitingAmount } = payoutTotals(scope ?? []);
  const rows = waitingOnly ? awaiting : scope;
  const mismatches = scope?.filter((row) => row.state === "mismatch" || row.state === "conflict") ?? [];
  const expectedDates = awaiting.map((row) => text(row.expected_on, "")).sort();
  const start = expectedDates[0];
  const end = expectedDates.at(-1);
  const mismatchAmount = mismatches.reduce((total, row) =>
    total + Math.round((number(row.difference) ?? 0) * 100), 0) / 100;
  return (
    <ScreenLayout page="finance:payouts">
      <>
      <Toolbar>
        <Select
          label={f.provider}
          value={provider}
          options={[
            { value: "all", label: f.allProviders },
            ...Object.entries(f.providers).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
          onChange={setProvider}
        />
      </Toolbar>
      <State query={query} />
      {query.data && (
        <>
            <PayoutBankWarning missing={query.data.bank_data_missing} />
            <ScreenBlock id="summary" title={layoutCopy.summary}>
              <div className="kpi-grid">
            <Kpi
              label={payoutCopy.waitingTotal}
              value={<Value value={scope?.length ? waitingAmount : null} reason={query.data.reason ?? f.emptyReason} />}
              hint={start && end ? `Ожидаемые даты с ${date(start)} по ${date(end)} · выплат: ${awaiting.length}` : "Открытых ожиданий нет."}
            />
            <Kpi
              label={f.payoutIssues}
              value={scope?.length ? mismatches.length : f.unknown}
              hint={mismatches.some((row) => row.difference != null)
                ? <>{f.difference}: <Value value={mismatchAmount} /></> : undefined}
            />
          </div>
            <Unreconciled rows={scope ?? []} />
            </ScreenBlock>
            <ScreenBlock
              id="details"
              title={blockTitle(f.tabs.payouts, layoutCopy.details)}
            >
              <Card title={f.tabs.payouts}>
            <div className="row-between">
              <DrillLink href={`/finance?tab=reconciliation${provider === "all" ? "" : `&provider=${provider}`}`} title={f.payoutCheck} />
              <Button variant="ghost" aria-pressed={waitingOnly} onClick={() => setWaitingOnly(!waitingOnly)}>
                {waitingOnly ? f.payoutAll : f.payoutWaitingOnly}
              </Button>
            </div>
            <p className="muted small">{f.payoutDifferenceHelp}</p>
            {rows?.length ? (
              <Table
                tableId="finance.readouts.4"
                caption={f.tabs.payouts}
                headings={[
                  f.provider,
                  f.payoutPeriod,
                  f.payoutBasis,
                  f.expected,
                  f.received,
                  f.difference,
                  f.status,
                ]}
              >
                {rows.map((r, i) => (
                  <tr key={text(r.key, String(i))}>
                    <th scope="row">{text(r.channel)}{typeof r.account_label === "string" && <div className="muted small">{r.account_label}</div>}</th>
                    <td>
                      {r.since ? date(text(r.since)) : f.unknown} —{" "}
                      {r.until ? date(text(r.until)) : f.unknown}
                    </td>
                    <td>
                      {r.basis === "bank_order"
                        ? `${f.bankOrder} ${text(r.bank_order)}`
                        : f.settlement}
                      <div className="muted small">{payoutCopy.expectedOn}: {date(text(r.expected_on))}</div>
                    </td>
                    <td>
                      <Value
                        value={r.amount}
                        reason={text(r.reason, f.missingReason)}
                      />
                    </td>
                    <td>
                      <PayoutReceived row={r} />
                    </td>
                    <td>
                      <Value
                        value={r.state === "waiting" ? null : r.difference}
                        reason={text(r.reason, f.payoutMissing)}
                      />
                    </td>
                    <td>
                      <Badge
                        tone={
                          r.state === "matched"
                            ? "success"
                            : r.state === "conflict"
                              ? "danger"
                              : "warning"
                        }
                      >
                        {text(r.state_name)}
                      </Badge>
                      {list(r.suggestions).some((item) => item.bank_review) && (
                        <div className="small">
                          <DrillLink href={`/finance?tab=reconciliation&provider=${text(r.provider)}`} title={bank.review} />
                        </div>
                      )}
                      {r.state === "waiting" && Number(r.open_amount) > 0 && (
                        <div className="small">{f.waiting} <Value value={r.open_amount} /></div>
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <NoData reason={waitingOnly ? "По выбранным площадкам нет выплат, которые ещё ждём." : query.data.reason || "По выбранной площадке нет выплат. Выберите другую площадку или проверьте загрузку отчётов."} />
            )}
          </Card>
            </ScreenBlock>
            {(provider === "all" || provider === "ym") && !!query.data.market_operations?.length && (
              <ScreenBlock id="market-operations" title={f.marketOperations}>
                <Card title={f.marketOperations}>
                  <Table tableId="finance.payouts.market" caption={f.marketOperations} headings={[f.date, "SKU", f.marketOperationType, f.marketOperationSource, f.status, f.amount]}>
                    {query.data.market_operations.map((row) => <tr key={row.id}>
                      <th scope="row">{date(row.day)}</th>
                      <td>{row.sku || f.unknown}</td>
                      <td>{row.type ?? f.unknown}</td>
                      <td>{row.source ?? f.unknown}</td>
                      <td>{row.status ?? f.unknown}</td>
                      <td className="numeric"><Value value={row.amount} /></td>
                    </tr>)}
                  </Table>
                </Card>
              </ScreenBlock>
            )}
          </>
      )}
    </>
    </ScreenLayout>
  );
}


function SavedUnitScenarios({ month, scenarios }: { month: string; scenarios: ReturnType<typeof list> }) {
  const projected = scenarios.flatMap((revision) => {
    const snapshot = record(revision.snapshot);
    return list(snapshot.items).map((row) => ({
      ...row, revisionId: text(revision.id), scenario: text(record(snapshot.inputs).name),
    }));
  });
  const marked = useAttentionFilter(projected, (row) => !!attentionOf(record(row).attention));
  return (
    <ScreenBlock id="scenarios" title={unitSync.savedScenarios}>
      <Card title={unitSync.savedScenarios}>
        <AttentionFilter {...marked.controls} />
        <Table tableId="finance.unit.scenarios" caption={unitSync.savedScenarios} headings={[unitSync.scenario, f.code, unitSync.scenarioProfit]}>
          {marked.rows.map((row) => (
            <tr key={row.revisionId + text(record(row).offer_id)}>
              <th scope="row">{row.scenario}</th>
              <td>{text(record(row).name)}</td>
              <td className="numeric">
                <ExplainValue request={{ source: "unit_scenarios", metric: "profit", period: monthPeriod(month),
                  filters: { revision: row.revisionId, offer: text(record(row).offer_id) } }}
                  attention={attentionOf(record(row).attention)} label={unitSync.scenarioProfit}>
                  <Value value={record(record(row).totals).profit} />
                </ExplainValue>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </ScreenBlock>
  );
}
