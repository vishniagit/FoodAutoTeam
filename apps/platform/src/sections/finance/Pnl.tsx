import { explainCopy } from "../../explain/copy";
import { useExplain } from "../../explain/context";
import { attentionTitle } from "../../ui/Attention";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { Pencil } from "lucide-react";
import { ExplainValue } from "../../explain/ExplainValue";
import { monthPeriod, type ExplainRequest } from "../../explain/model";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { FormSection } from "../../ui/primitives";
import { FieldHelp } from "../../help/FieldHelp";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { useChartGuidance } from "../../ui/use-chart-guidance";
import { formatPct } from "../../lib/format";
import PnlArticles from "./PnlArticles";
import { ProfitBridge } from "./ProfitBridge";
import { useBlockProjection } from "../../experience/block-context";
import { pnlRows } from "./n8-model";
import { n8 } from "./n8-copy";
import { PrintArea } from "../reports/ExportPrint";
import { Fragment, Suspense, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Kpi,
  Select,
  Skeleton,
  Tooltip,
} from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { money } from "../../lib/format";
import { f2 } from "./f2Copy";
import { f } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import {
  canEditMonth,
  exactAmount,
  comparisonMonth,
  monthLabel,
  number,
  record,
  response,
  rowState,
  text,
  totalHint,
  totalValue,
  type PnlMonth,
  type PnlRow,
} from "./model";
import {
  Failure,
  financeKey,
  History,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
const Chart = lazy(() => import("../../ui/Chart"));
type Edit = { month: PnlMonth; row: PnlRow };
function explainPnl(month: string, metric: string, compare = false): ExplainRequest {
  return { source: "pnl", metric, period: monthPeriod(month), compare: compare ? "previous_period" : null };
}

export default function Pnl({
  months,
  fresh,
  close,
  writable = true,
}: {
  months: string[];
  fresh: boolean;
  close: () => void;
  writable?: boolean;
}) {
  const query = useQuery({
    queryKey: [...financeKey, "pnl", fresh, ...months],
    queryFn: () =>
      response(
        api.GET("/v3/pnl", {
          params: { query: { months: months.join(","), fresh } },
        }),
      ),
    staleTime: 60_000,
  });
  const projection = useBlockProjection();
  const drill = useDrillDown();
  const explain = useExplain();
  const [editing, setEditing] = useState<Edit | null>(null);
  const [inspect, setInspect] = useState<Edit | null>(null);
  const data = query.data;
  const rows = data ? pnlRows(data.months) : [];
  const latest = data?.months.find((month) => month.month === months.at(-1));
  const filteredRows = useAttentionFilter(rows,
    (row) => !!data?.months.some((month) => month.rows.some((line) => line.code === row.code && line.attention)));
  const filteredTotals = useAttentionFilter(latest?.totals ?? [],
    (row) => !!data?.months.some((month) => month.totals.some((line) => line.key === row.key && line.attention)));
  const guidance = useChartGuidance(
    latest
      ? [
          latest.month + "-01",
          new Date(
            Date.UTC(
              Number(latest.month.slice(0, 4)),
              Number(latest.month.slice(5)),
              0,
            ),
          )
            .toISOString()
            .slice(0, 10),
        ]
      : undefined,
    "before_tax",
  );
  const comparison = (code: string) => {
    const delta = data?.deviations.find((item) => item.month === latest?.month && item.code === code);
    const value = number(delta?.percent);
    return delta && value !== null
      ? `${value > 0 ? "+" : ""}${formatPct(value)} к ${comparisonMonth(delta.previous_month)}${delta.previous_month.slice(0, 4) === delta.month.slice(0, 4) ? "" : ` ${delta.previous_month.slice(0, 4)}`}`
      : undefined;
  };
  const net = latest?.totals.find((t) => t.key === "net_revenue");
  const cogs = latest?.rows.find((r) => r.code === "cogs");
  const waterfall = latest?.waterfall_groups ?? [];
  return (
    <div className="stack dashboard-gap">
      <State query={query} />
      {latest && data && (
        <PrintArea
          title={f.title}
          period={months.map(monthLabel).join("; ")}
          calculatedAt={data.computed_at ?? query.dataUpdatedAt}
        >
          {!projection && (
            <ProfitBridge
              current={latest}
              previous={data.months.find(item => item.month === months.at(-2))}
            />
          )}
          <ScreenLayout page="finance" evidence={responseEvidence(latest, latest?.month)}>
            {latest.status === "draft" &&
              (latest.excluded?.length ?? 0) > 0 && (
                <details className="p6-excluded">
                  <summary>
                    {f2.excluded} · {latest.excluded?.length}
                  </summary>
                  <p className="muted">{f2.excludedHint}</p>
                  {latest.excluded?.map((item) => (
                    <p key={text(item.code)}>
                      {text(item.label)}: <Value value={item.amount} />
                    </p>
                  ))}
                </details>
              )}
            {!!latest.hidden_unresolved_count && (
              <p role="status">{f2.hidden(latest.hidden_unresolved_count)}</p>
            )}
            <div className="row-between">
              <Badge tone={latest.status === "closed" ? "success" : "warning"}>
                {latest.status === "closed" ? `${monthLabel(latest.month)} · закрыт` : f.onReview}
              </Badge>
              {latest.status !== "closed" && <Button onClick={close}>{f.close}</Button>}
            </div>
            {latest.status === "closed" && (
              <p className="muted small">
                Правки закрытого месяца заблокированы. Руководитель может открыть его заново.
                {" "}<DrillLink href={`/finance?tab=close&month=${latest.month}`} title={f.tabs.close} />
              </p>
            )}
            <PnlArticles
              month={latest}
              writable={writable && latest.can_write}
            />
            <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
              <div className="kpi-grid">
                {net && (
                  <Kpi
                    label={f.netRevenue}
                    evidence={responseEvidence(net)}
                    explain={explainPnl(latest.month, net.key, data.months.length > 1)}
                    attention={net.attention ? { level: net.attention.level, label: explainCopy[net.attention.level], title: attentionTitle(net.attention) } : undefined}
                    value={<Value value={totalValue(net)} />}
                    hintTitle={totalHint(net)}
                    hint={<>{totalHint(net)}{comparison(net.key) && <><br />{comparison(net.key)}</>}</>}
                  />
                )}
                {cogs && (
                  <Kpi
                    label={f.cost}
                    evidence={responseEvidence(cogs)}
                    explain={explainPnl(latest.month, cogs.code, data.months.length > 1)}
                    attention={cogs.attention ? { level: cogs.attention.level, label: explainCopy[cogs.attention.level], title: attentionTitle(cogs.attention) } : undefined}
                    value={
                      <Value
                        value={cogs.amount}
                        reason={cogs.issues[0]?.title}
                      />
                    }
                    hint={rowState(cogs).label}
                  />
                )}
                {["gross_profit", "contribution", "before_tax"].map((key) => {
                  const t = latest.totals.find((t) => t.key === key);
                  return (
                    t && (
                      <Kpi
                        key={key}
                        label={t.label}
                        evidence={responseEvidence(t)}
                    explain={explainPnl(latest.month, t.key, data.months.length > 1)}
                    attention={t.attention ? { level: t.attention.level, label: explainCopy[t.attention.level], title: attentionTitle(t.attention) } : undefined}
                        value={<Value value={totalValue(t)} />}
                        hint={
                          <>
                            {totalHint(t)}{comparison(t.key) && <><br />{comparison(t.key)}</>}
                            {" "}<FieldHelp title={t.label} text={f.profitFormulas[key as keyof typeof f.profitFormulas]} />
                          </>
                        }
                      />
                    )
                  );
                })}
              </div>
              <p className="small muted">
                {f.checkedArticles(latest.rows.filter((row) => row.complete).length, latest.rows.length)}
              </p>
            </ScreenBlock>
            <ScreenBlock id="trend" title={motionCopy.blockTitles.trend}>
              <Card
                title={f.flow}
                aside={
                  <Badge
                    tone={
                      latest.totals.find((t) => t.key === "before_tax")
                        ?.complete
                        ? "success"
                        : "warning"
                    }
                  >
                    {latest.totals.find((t) => t.key === "before_tax")?.complete
                      ? f.confirmed
                      : f.preliminary}
                  </Badge>
                }
              >
                {waterfall.some((w) => w.amount !== null) ? (
                  <Suspense fallback={<Skeleton rows={4} />}>
                    <Chart
                      id="finance.pnl"
                      partial={waterfall.some((w) => !w.complete)}
                      guidance={
                        guidance.data
                          ? {
                              ...guidance.data,
                              plans: guidance.data.plans.map((p) => ({
                                ...p,
                                forecast:
                                  p.month ===
                                  new Intl.DateTimeFormat("sv-SE", {
                                    timeZone: "Europe/Moscow",
                                    year: "numeric",
                                    month: "2-digit",
                                  }).format(new Date())
                                    ? (latest.totals.find(
                                        (t) => t.key === "before_tax",
                                      )?.forecast ?? p.forecast)
                                    : p.forecast,
                              })),
                            }
                          : undefined
                      }
                      pointIds={waterfall.map((w) => w.code)}
                      pointAttention={(point) => latest.totals.find((total) => total.key === point.pointId)?.attention ??
                        latest.rows.find((row) => row.code === point.pointId)?.attention}
                      onPointClick={(point) => {
                        if (!point.pointId) return;
                        if (explain) explain({
                          ...explainPnl(latest.month, "before_tax", data.months.length > 1),
                          filters: { stage: point.pointId },
                        });
                        else drill(`/finance?tab=source&month=${latest.month}&group=${encodeURIComponent(point.pointId)}`);
                      }}
                      label={f.flow}
                      type="waterfall"
                      values={waterfall.map((w) =>
                        number(w.amount) === null
                          ? null
                          : number(w.amount)! / 1_000_000,
                      )}
                      labels={waterfall.map(
                        (w) =>
                          chartCopy.waterfallSteps[
                            w.code as keyof typeof chartCopy.waterfallSteps
                          ] ?? w.label,
                      )}
                      unit={f.million}
                    />
                  </Suspense>
                ) : (
                  <NoData />
                )}
                <p className="small muted waterfall-note">{f.flowNote}</p>
              </Card>
            </ScreenBlock>
            <ScreenBlock id="registry" title={motionCopy.blockTitles.registry}>
              <Card
                title={f.report}
                aside={
                  <span className="small muted">{f.rowCount(rows.length)}</span>
                }
              >
                <AttentionFilter {...filteredRows.controls} />
                <Table
                  // H18: months are columns — a genuinely wide table, the article column stays.
                  wide
                  tableId="finance.pnl.1"
                  columnIds={[
                    "article",
                    ...data.months.flatMap((month, i) => [
                      month.month,
                      ...(i ? [month.month + ":delta"] : []),
                    ]),
                    "status",
                    "source",
                  ]}
                  caption={f.report}
                  headings={[
                    f.article,
                    ...data.months.flatMap((m, i) => [
                      monthLabel(m.month),
                      ...(i ? [f.deviation] : []),
                    ]),
                    f.status,
                    f.source,
                  ]}
                >
                  {filteredRows.rows.map((row) => (
                    <Fragment key={row.code}>
                      <tr key={row.code}>
                        <th
                          scope="row"
                          className={row.custom ? "n8-custom-label" : undefined}
                        >
                          <Button
                            variant="ghost"
                            onClick={() => setInspect({ month: latest, row })}
                          >
                            <span className="p6-line-label" title={row.label}>
                              {row.label}
                            </span>
                          </Button>
                          {row.custom && (
                            <small className="n8-line-note">
                              {row.custom.effect === "additional"
                                ? n8.additional
                                : n8.detail}
                            </small>
                          )}
                        </th>
                        {data.months.flatMap((month, i) => {
                          const r = month.rows.find((r) => r.code === row.code);
                          const d = data.row_deviations?.find(
                            (d) =>
                              d.month === month.month && d.code === row.code,
                          );
                          return [
                            <td
                              key={month.month}
                              className={
                                r?.custom || r?.breakdown
                                  ? "numeric n8-pnl-cell"
                                  : "numeric"
                              }
                            >
                              <span className="p6-amount-actions">
                              <ExplainValue request={r ? explainPnl(month.month, r.code, i > 0) : undefined} attention={r?.attention} label={r?.label}>
                                <Value value={r?.amount} reason={r?.issues[0]?.title} />
                              </ExplainValue>
                              {r &&
                              writable &&
                              canEditMonth(month) &&
                              !r.parent_code ? (
                                <Button
                                  variant="ghost"
                                  aria-label={`${f.edit}: ${number(r.amount) === null ? f.unknown : money(number(r.amount))} · ${r.label} · ${monthLabel(month.month)}`}
                                  onClick={() => setEditing({ month, row: r })}
                                >
                                  <Pencil size={14} aria-hidden="true" />
                                </Button>
                              ) : null}
                              </span>
                              {r && (
                                <small className="p6-cell-status">
                                  {rowState(r).label}
                                </small>
                              )}
                              {r?.breakdown && (
                                <small className="n8-line-note">
                                  {n8.remainder}:{" "}
                                  <Value value={r.breakdown.remainder} />
                                  {typeof r.breakdown.warning === "string" &&
                                    r.breakdown.warning && (
                                      <span
                                        className="n8-line-note"
                                        role="status"
                                      >
                                        {r.breakdown.warning}
                                      </span>
                                    )}
                                </small>
                              )}
                              {r?.custom && (
                                <small className="n8-line-note">
                                  {r.custom.effect === "additional"
                                    ? n8.additional
                                    : n8.detail}{" "}
                                  ·{" "}
                                  {r.custom.verified
                                    ? n8.checked
                                    : n8.unchecked}
                                </small>
                              )}
                            </td>,
                            ...(i
                              ? [
                                  <td
                                    key={`${month.month}-delta`}
                                    className="numeric"
                                  >
                                    <Value
                                      value={d?.amount}
                                      reason={d?.reason ?? undefined}
                                    />
                                    {d && !d.complete && d.amount !== null && (
                                      <small className="p6-cell-status">
                                        {f.preliminary}
                                      </small>
                                    )}
                                  </td>,
                                ]
                              : []),
                          ];
                        })}
                        <td>
                          <Badge tone={rowState(row).tone}>
                            {rowState(row).label}
                          </Badge>
                        </td>
                        <td>
                          <span
                            className="pnl-issue"
                            title={
                              (row.custom
                                ? text(row.custom.source_note, "")
                                : "") ||
                              row.issues.map((i) => i.title).join("; ") ||
                              text(record(row.auto).source)
                            }
                          >
                            {(row.custom
                              ? text(row.custom.source_note, "")
                              : "") ||
                              row.issues[0]?.title ||
                              text(record(row.auto).source)}
                          </span>
                        </td>
                      </tr>
                      {editing?.row.code === row.code && (
                        <tr key={`${row.code}:edit`}>
                          <td colSpan={3 + data.months.length * 2 - 1}>
                            <Manual
                              key={`${editing.month.month}:${editing.row.code}:${editing.month.version}`}
                              edit={editing}
                              done={() => setEditing(null)}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </Table>
              </Card>
            </ScreenBlock>
            <ScreenBlock id="totals" title={motionCopy.blockTitles.totals}>
              <Card title={f.totals}>
                <AttentionFilter {...filteredTotals.controls} />
                <Table
                  tableId="finance.pnl.2"
                  scrollOnPhone
                  columnIds={[
                    "article",
                    ...data.months.flatMap((month, i) => [
                      month.month,
                      ...(i ? [month.month + ":delta"] : []),
                    ]),
                  ]}
                  caption={f.totals}
                  headings={[
                    f.article,
                    ...data.months.flatMap((m, i) => [
                      monthLabel(m.month),
                      ...(i ? [f.deviation] : []),
                    ]),
                  ]}
                >
                  {filteredTotals.rows.map((total) => (
                    <tr key={total.key}>
                      <th scope="row" title={total.formula}>
                        {total.label}
                      </th>
                      {data.months.flatMap((month, i) => {
                        const t = month.totals.find((t) => t.key === total.key);
                        const d = data.deviations.find(
                          (d) =>
                            d.month === month.month && d.code === total.key,
                        );
                        return [
                          <td
                            key={month.month}
                            className="numeric"
                            data-total={`${month.month}:${total.key}`}
                          >
                            <ExplainValue request={t ? explainPnl(month.month, t.key, i > 0) : undefined} attention={t?.attention} label={t?.label}>
                              <Value value={totalValue(t)} />
                            </ExplainValue>
                            {t && (
                              <small className="p6-cell-status">
                                <Tooltip text={totalHint(t)} tapLabel={t.complete ? f.confirmed : f.preliminary} />
                              </small>
                            )}
                          </td>,
                          ...(i
                            ? [
                                <td
                                  key={`${month.month}-delta`}
                                  className="numeric"
                                >
                                  <Value
                                    value={d?.amount}
                                    reason={d?.reason ?? undefined}
                                  />
                                  {d && !d.complete && d.amount !== null && (
                                    <small className="p6-cell-status">
                                      {f.preliminary}
                                    </small>
                                  )}
                                </td>,
                              ]
                            : []),
                        ];
                      })}
                    </tr>
                  ))}
                </Table>
              </Card>
            </ScreenBlock>
            {!latest.payroll_access && (
              <p className="small muted">{f.payrollHint}</p>
            )}
          </ScreenLayout>
        </PrintArea>
      )}
      <Inspector
        open={!!inspect}
        onOpenChange={(open) => !open && setInspect(null)}
        title={`${f.history}${inspect ? ` · ${inspect.row.label}` : ""}`}
      >
        {inspect && (
          <>
            <p>
              {monthLabel(inspect.month.month)}
              <FieldHelp
                title={f.article}
                text={motionCopy.pnlHelp}
                example={motionCopy.pnlExample}
              />
            </p>
            <DrillLink
              href={`/finance?tab=source&month=${inspect.month.month}&source=${encodeURIComponent(inspect.row.code)}`}
              title={motionCopy.open}
            />
            <p>
              {inspect.row.issues.map((i) => i.title).join("; ") ||
                text(record(inspect.row.auto).source)}
            </p>
            <History items={inspect.month.history} code={inspect.row.code} />
          </>
        )}
      </Inspector>
    </div>
  );
}
function Manual({
  edit: { month, row },
  done,
}: {
  edit: Edit;
  done: () => void;
}) {
  const [amount, setAmount] = useState(
    text(record(row.manual).amount, text(row.amount, "")),
  );
  const [comment, setComment] = useState(
    text(record(row.manual).source_note, ""),
  );
  const [verified, setVerified] = useState(false);
  const [mode, setMode] = useState<"auto" | "replace" | "add">(
    record(row.manual).mode === "add" ? "add" : "replace",
  );
  const mutation = useWrite(
    () =>
      response(
        api.PUT("/v3/pnl/{month}/manual/{code}", {
          params: { path: { month: month.month, code: row.code } },
          body: {
            code: row.code,
            version: month.version,
            source_hash: month.source_hash,
            mode,
            amount: mode === "auto" ? null : exactAmount(amount),
            source_note: comment.trim(),
            verified: mode === "auto" ? false : verified,
            source_proof:
              typeof row.auto.basis_hash === "string"
                ? row.auto.basis_hash
                : null,
          },
        }),
      ),
    done,
  );
  return (
    <Card title={`${f.manual} · ${row.label}`}>
      <form
        className="p6-editor"
        aria-label={f.manual}
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate(undefined);
        }}
      >
        <FormSection>
          <p className="muted">{monthLabel(month.month)}</p>
          <Select
            label={f.mode}
            value={mode}
            options={Object.entries(f.modes).map(([value, label]) => ({
              value,
              label,
            }))}
            onChange={(v) => setMode(v as typeof mode)}
          />
          {mode !== "auto" && (
            <Input
              label={f.amount}
              inputMode="decimal"
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          )}
          <Input
            label={f.comment}
            hint={f.required}
            required
            minLength={3}
            maxLength={1000}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <label className="p6-check">
            <Checkbox
              label={f.verified}
              checked={verified}
              onChange={setVerified}
            />
            {f.verified}
          </label>
          <Failure error={mutation.error} />
          <div className="row-between">
            <Button type="button" onClick={done} disabled={mutation.isPending}>
              {f.cancel}
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={
                mutation.isPending ||
                comment.trim().length < 3 ||
                (mode !== "auto" && exactAmount(amount) === null)
              }
            >
              {f.save}
            </Button>
          </div>
        </FormSection>
      </form>
    </Card>
  );
}
