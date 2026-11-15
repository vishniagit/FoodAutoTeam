import { FieldHelp } from "../../help/Help";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { DrillLink, useDrillDown } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { useChartGuidance } from "../../ui/use-chart-guidance";
import RevenueBasis from "../../ui/RevenueBasis";
import { PrintArea } from "../reports/ExportPrint";
import { Fragment, lazy, Suspense, useState } from "react";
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
} from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
<<<<<<< HEAD
import { date, money as formatMoney } from "../../lib/format";
import { f2 } from "./f2Copy";
||||||| d70083f
import { date } from "../../lib/format";
=======
import { date, money } from "../../lib/format";
>>>>>>> platform/F6a
import { f } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import {
  canEditMonth,
  exactAmount,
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
export default function Pnl({
  months,
  fresh,
  close,
}: {
  months: string[];
  fresh: boolean;
  close: () => void;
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
  const drill = useDrillDown();
  const [editing, setEditing] = useState<Edit | null>(null);
  const [inspect, setInspect] = useState<Edit | null>(null);
  const data = query.data;
  const latest = data?.months.find((month) => month.month === months.at(-1));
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
<<<<<<< HEAD
          <ScreenLayout page="finance">
            <div className="row-between">
              <Badge tone={latest.status === "closed" ? "success" : "warning"}>
                {latest.status === "closed" ? f.closed : f.onReview}
              </Badge>
              <span className="small muted">
                {data.refreshing
                  ? f.refreshing
                  : data.computed_at
                    ? `${f.computed}: ${date(data.computed_at)}`
                    : ""}
              </span>
              <Button onClick={close}>{f.close}</Button>
            </div>
            <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
              <div className="kpi-grid">
                {net && (
||||||| 241cff4
          <PrintButton />
          <div className="row-between">
            <Badge tone={latest.status === "closed" ? "success" : "warning"}>
              {latest.status === "closed" ? f.closed : f.onReview}
            </Badge>
            <span className="small muted">
              {data.refreshing
                ? f.refreshing
                : data.computed_at
                  ? `${f.computed}: ${date(data.computed_at)}`
                  : ""}
            </span>
            <Button onClick={close}>{f.close}</Button>
          </div>
          <div className="kpi-grid">
            {net && (
              <Kpi
                label={net.label}
                value={<Value value={totalValue(net)} />}
                hint={
                  <>
                    <RevenueBasis basis="accrual" /> {totalHint(net)}
                  </>
                }
                change={number(
                  data.deviations.find(
                    (d) => d.month === latest.month && d.code === net.key,
                  )?.percent,
                )}
              />
            )}
            {cogs && (
              <Kpi
                label={f.cost}
                value={
                  <Value value={cogs.amount} reason={cogs.issues[0]?.title} />
                }
                hint={rowState(cogs).label}
              />
            )}
            {["gross_profit", "contribution", "before_tax"].map((key) => {
              const t = latest.totals.find((t) => t.key === key);
              return (
                t && (
=======
          <PrintButton />
          {latest.status === "draft" && (latest.excluded?.length ?? 0) > 0 && (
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
              {latest.status === "closed" ? f.closed : f.onReview}
            </Badge>
            <span className="small muted">
              {data.refreshing
                ? f.refreshing
                : data.computed_at
                  ? `${f.computed}: ${date(data.computed_at)}`
                  : ""}
            </span>
            <Button onClick={close}>{f.close}</Button>
          </div>
          <div className="kpi-grid">
            {net && (
              <Kpi
                label={net.label}
                value={<Value value={totalValue(net)} />}
                hint={
                  <>
                    <RevenueBasis basis="accrual" /> {totalHint(net)}
                  </>
                }
                change={number(
                  data.deviations.find(
                    (d) => d.month === latest.month && d.code === net.key,
                  )?.percent,
                )}
              />
            )}
            {cogs && (
              <Kpi
                label={f.cost}
                value={
                  <Value value={cogs.amount} reason={cogs.issues[0]?.title} />
                }
                hint={rowState(cogs).label}
              />
            )}
            {["gross_profit", "contribution", "before_tax"].map((key) => {
              const t = latest.totals.find((t) => t.key === key);
              return (
                t && (
>>>>>>> platform/F2
                  <Kpi
                    label={net.label}
                    value={<Value value={totalValue(net)} />}
                    hint={
                      <>
                        <RevenueBasis basis="accrual" /> {totalHint(net)}
                      </>
                    }
                    change={number(
                      data.deviations.find(
                        (d) => d.month === latest.month && d.code === net.key,
                      )?.percent,
                    )}
                  />
                )}
                {cogs && (
                  <Kpi
                    label={f.cost}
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
                        value={<Value value={totalValue(t)} />}
                        hint={totalHint(t)}
                        change={number(
                          data.deviations.find(
                            (d) => d.month === latest.month && d.code === key,
                          )?.percent,
                        )}
                      />
                    )
                  );
                })}
                <Kpi
                  label={f.confirmedRows}
                  value={`${latest.rows.filter((r) => r.complete).length} / ${latest.rows.length}`}
                  hint={<Button variant="ghost" onClick={close}>{f.filled(latest.rows.filter(r=>r.complete).length, latest.rows.length)}</Button>}
                />
              </div>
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
<<<<<<< HEAD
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
                      onPointClick={(point) => {
                        if (point.pointId)
                          drill(
                            `/finance?tab=source&month=${latest.month}&group=${encodeURIComponent(point.pointId)}`,
                          );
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
                  <span className="small muted">
                    {f.rowCount(latest.rows.length)}
                  </span>
                }
              >
                <Table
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
                  {latest.rows.map((row) => (
                    <Fragment key={row.code}>
                      <tr>
                        <th scope="row">
                          <Button
                            variant="ghost"
                            onClick={() => setInspect({ month: latest, row })}
                          >
                            <span className="p6-line-label" title={row.label}>{row.label}</span>
                          </Button>
                        </th>
                        {data.months.flatMap((month, i) => {
                          const r = month.rows.find((r) => r.code === row.code);
                          const d = data.row_deviations?.find(
                            (d) =>
                              d.month === month.month && d.code === row.code,
                          );
                          return [
                            <td key={month.month} className="numeric">
                              {r && canEditMonth(month) && !r.parent_code ? (
                                <Button
                                  variant="ghost"
                                  aria-label={`${f.edit}: ${number(r.amount) === null ? f.unknown : money(number(r.amount))} · ${r.label} · ${monthLabel(month.month)}`}
                                  onClick={() => setEditing({ month, row: r })}
                                >
                                  <Value
                                    value={r.amount}
                                    reason={r.issues[0]?.title}
                                  />
                                </Button>
                              ) : (
||||||| 241cff4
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
                  label={f.flow}
                  type="waterfall"
                  values={waterfall.map((w) =>
                    number(w.amount) === null
                      ? null
                      : number(w.amount)! / 1_000_000,
                  )}
                  labels={waterfall.map((w) => w.label)}
                  unit={f.million}
                />
              </Suspense>
            ) : (
              <NoData />
            )}
            <p className="small muted waterfall-note">{f.flowNote}</p>
          </Card>
          <Card
            title={f.report}
            aside={
              <span className="small muted">
                {f.rowCount(latest.rows.length)}
              </span>
            }
          >
            <Table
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
              {latest.rows.map((row) => (
                <Fragment key={row.code}>
                  <tr>
                    <th scope="row">
                      <Button
                        variant="ghost"
                        onClick={() => setInspect({ month: latest, row })}
                      >
                        {row.label}
                      </Button>
                    </th>
                    {data.months.flatMap((month, i) => {
                      const r = month.rows.find((r) => r.code === row.code);
                      const d = data.row_deviations?.find(
                        (d) => d.month === month.month && d.code === row.code,
                      );
                      return [
                        <td key={month.month} className="numeric">
                          {r && canEditMonth(month) && !r.parent_code ? (
                            <Button
                              variant="ghost"
                              aria-label={`${f.edit}: ${r.label} · ${monthLabel(month.month)}`}
                              onClick={() => setEditing({ month, row: r })}
                            >
                              <Value
                                value={r.amount}
                                reason={r.issues[0]?.title}
                              />
                            </Button>
                          ) : (
                            <Value
                              value={r?.amount}
                              reason={r?.issues[0]?.title}
                            />
                          )}
                          {r && (
                            <small className="p6-cell-status">
                              {rowState(r).label}
                            </small>
                          )}
                        </td>,
                        ...(i
                          ? [
                              <td
                                key={`${month.month}-delta`}
                                className="numeric"
                              >
=======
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
                  label={f.flow}
                  type="waterfall"
                  values={waterfall.map((w) =>
                    number(w.amount) === null
                      ? null
                      : number(w.amount)! / 1_000_000,
                  )}
                  labels={waterfall.map((w) => w.label)}
                  unit={f.million}
                />
              </Suspense>
            ) : (
              <NoData />
            )}
            <p className="small muted waterfall-note">{f.flowNote}</p>
          </Card>
          <Card
            title={f.report}
            aside={
              <span className="small muted">
                {f.rowCount(latest.rows.length)}
              </span>
            }
          >
            <Table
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
              {latest.rows.map((row) => (
                <Fragment key={row.code}>
                  <tr>
                    <th scope="row">
                      <Button
                        variant="ghost"
                        onClick={() => setInspect({ month: latest, row })}
                      >
                        {row.label}
                      </Button>
                    </th>
                    {data.months.flatMap((month, i) => {
                      const r = month.rows.find((r) => r.code === row.code);
                      const d = data.row_deviations?.find(
                        (d) => d.month === month.month && d.code === row.code,
                      );
                      return [
                        <td key={month.month} className="numeric">
                          {r && canEditMonth(month) && !r.parent_code ? (
                            <Button
                              variant="ghost"
                              aria-label={`${f.edit}: ${r.label} · ${monthLabel(month.month)} · ${r.amount == null ? f.unknown : formatMoney(Number(r.amount))}`}
                              onClick={() => setEditing({ month, row: r })}
                            >
                              <Value
                                value={r.amount}
                                reason={r.issues[0]?.title}
                              />
                            </Button>
                          ) : (
                            <Value
                              value={r?.amount}
                              reason={r?.issues[0]?.title}
                            />
                          )}
                          {r && (
                            <small className="p6-cell-status">
                              {rowState(r).label}
                            </small>
                          )}
                        </td>,
                        ...(i
                          ? [
                              <td
                                key={`${month.month}-delta`}
                                className="numeric"
                              >
>>>>>>> platform/F2
                                <Value
                                  value={r?.amount}
                                  reason={r?.issues[0]?.title}
                                />
                              )}
                              {r && (
                                <small className="p6-cell-status">
                                  {rowState(r).label}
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
                              row.issues.map((i) => i.title).join("; ") ||
                              text(record(row.auto).source)
                            }
                          >
                            {row.issues[0]?.title ||
                              text(record(row.auto).source)}
                          </span>
                        </td>
                      </tr>
                      {editing?.row.code === row.code && (
                        <tr>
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
                <Table
                  caption={f.totals}
                  headings={[
                    f.article,
                    ...data.months.flatMap((m, i) => [
                      monthLabel(m.month),
                      ...(i ? [f.deviation] : []),
                    ]),
                  ]}
                >
                  {latest.totals.map((total) => (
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
                            <Value value={totalValue(t)} />
                            {t && (
                              <small className="p6-cell-status">
                                {totalHint(t)}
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
      </form>
    </Card>
  );
}
