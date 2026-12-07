import { DrillLink } from "../../experience/Navigation";
import { useExplain } from "../../explain/context";
import Chart from "../sales/Chart";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { attentionOf } from "../../explain/model";
import { ExplainValue } from "../../explain/ExplainValue";
import { monthPeriod, type ExplainRequest } from "../../explain/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card, Input, Select, Toolbar } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f2 } from "./f2Copy";
import { f } from "./copy";
import { inputCopy as t } from "./inputCopy";
import { payoutCopy } from "./PayoutStatus";
import {
  exactAmount,
  list,
  number,
  record,
  monthLabel,
  response,
  text,
  type Data,
} from "./model";
import {
  Failure,
  financeKey,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
import { ExportButton } from "./InputShared";
export default function Calendar({ months, me }: { months: string[]; me: Me }) {
  const range = { since: monthPeriod(months[0]).since, until: monthPeriod(months.at(-1)!).until };
  const showExplain = useExplain();
  const forecast = (account: unknown, metric: "funding_gap" | "net", day?: string): ExplainRequest => ({
    source: "cash_forecast", metric, period: range, filters: { account: text(account) },
    path: day ? [{ dimension: "account", key: text(account) }, { dimension: "day", key: day }] : [],
  });
  const cash = (metric: string, account: unknown, month?: unknown): ExplainRequest => ({
    source: "cashflow", metric, period: range, filters: { view: "dds", account: text(account) },
    path: month ? [{ dimension: "month", key: text(month) }] : [],
  });
  const [edit, setEdit] = useState<Data | null>(null);
  const [id, setId] = useState("");
  const [month, setMonth] = useState(months.at(-1)!);
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const query = useQuery({
    queryKey: [...financeKey, "calendar", months],
    queryFn: () =>
      response(
        api.GET("/v3/finance/calendar", {
          params: { query: { months: months.join(",") } },
        }),
      ),
  });
  const marked = useAttentionFilter(list(query.data?.cashflow), (row) => !!attentionOf(row.attention));
  const forecastSummary = record(query.data?.forecast);
  const marketplacePayouts = list(forecastSummary.payouts);
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => response(api.GET("/v3/finance/dictionary")),
  });
  const save = useWrite(
    () =>
      response(
        api.PUT("/v3/finance/plans/{identity}", {
          params: { path: { identity: id } },
          body: {
            version: Number(edit?.version || 0),
            month,
            category_code: category,
            amount: exactAmount(amount)!,
          },
        }),
      ),
    () => setEdit(null),
  );
  const label = (kind: unknown) =>
    t.kinds[kind as keyof typeof t.kinds] || text(kind);
  const open = (row: Data) => {
    setEdit(row);
    setId(text(row.id, crypto.randomUUID()));
    setMonth(text(row.month, months.at(-1)!));
    setCategory(text(row.category_code, ""));
    setAmount(text(row.amount, ""));
  };
  return (
    <ScreenLayout page="finance:calendar">
      <>
      <Toolbar>
        {me.permissions.includes("finance.write") && (
          <Button variant="primary" onClick={() => open({})}>
            {t.newPlan}
          </Button>
        )}
        <ExportButton body={{ kind: "calendar", months: months.join(",") }} />
      </Toolbar>
      <State query={query} />
      {query.data && (
        <>
            <ScreenBlock
              id="details"
              title={blockTitle(f2.cashflow, layoutCopy.details)}
            >
              <Card title={f2.cashflow}>
            <p className="muted">{f2.forecastHint(date(text(forecastSummary.as_of)), date(text(forecastSummary.until)))}</p>
            <p>{payoutCopy.forecastNet}: <Value value={forecastSummary.net} /></p>
            {marketplacePayouts.length > 0 && (
              <section className="stack">
                <h3>{payoutCopy.forecast} · <Value value={forecastSummary.marketplace_total} /></h3>
                <p className="muted">{payoutCopy.forecastBasis}</p>
                <ul>
                  {marketplacePayouts.map((row) => (
                    <li key={text(row.id)}>{date(text(row.day))} · {text(row.channel)} ·{" "}
                      {text(row.account_name, payoutCopy.noAccount)} · <Value value={row.amount} />
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <AttentionFilter {...marked.controls} />
            {marked.rows.length === 0 && <NoData reason="Нет данных по счетам за период. Проверьте подключение банковской выписки в «Расходах → Импорт и источники»." />}
            {marked.rows.map((account) => {
              const projection = record(account.forecast);
              const pending = list(projection.daily);
              const gapDate = (number(projection.opening_cash) ?? 0) < 0
                ? text(forecastSummary.as_of, range.until) : text(pending.find((row) => (number(row.balance) ?? 0) < 0)?.day, "");
              const noIncome = account.movement_coverage_complete === true && list(account.months).every((item) => number(item.income) === 0);

              const balances = new Map(pending.map((row) => [text(row.day), Number(row.balance)]));
              const days = [...balances.keys()];
              return <section key={text(account.code)}>
                <h3>{text(account.name)}</h3>
                <p>
                  {f2.balanceOn(date(range.since))}: <ExplainValue request={cash("opening", account.code)}><Value value={account.opening} /></ExplainValue> ·{" "}
                      {f2.balanceOn(date(range.until))}: <ExplainValue request={cash("closing", account.code)}><Value value={account.closing} /></ExplainValue>
                </p>
                {!account.movement_coverage_complete && (
                  <p className="muted">{f2.missingBalance}</p>
                )}
                <Table tableId="finance.calendar.1"
                  caption={text(account.name)}
                  headings={[f.month, f2.income, f2.payments, f2.transfers]}
                >
                  {list(account.months).map((item) => (
                    <tr key={text(item.period)}>
                      <th>{monthLabel(text(item.period).slice(0, 7))}</th>
                      {["income", "payments", "transfers"].map((key) => (
                        <td key={key}>
                          <ExplainValue request={cash(key, account.code, item.period)}><Value value={item[key]} /></ExplainValue>
                        </td>
                      ))}
                    </tr>
                  ))}
                </Table>
                {noIncome && <p className="muted small">{f2.noIncome}{" "}
                  <DrillLink href="/finance?tab=payouts" title={f.payoutBack} />
                </p>}
                <p>
                  {f2.forecast}:{" "}
                  {account.forecast
                    ? <>{gapDate && `${f2.gapOn(date(gapDate))} `}<ExplainValue request={forecast(account.code, "funding_gap")} attention={attentionOf(account.attention)} label={f2.forecast}>
                        <Value value={record(account.forecast).funding_gap} />
                      </ExplainValue></>
                    : f2.missingBalance}
                </p>
                {gapDate && <p className="muted small">{f2.gapAction}{" "}
                  <DrillLink href="/finance?tab=expenses" title="Открыть журнал расходов и поступлений" />
                </p>}
                {days.length > 0 && (
                  <Chart id={`finance.cash-forecast.${text(account.code)}`} label={f2.forecast}
                    labels={days.map(date)} pointIds={days} values={days.map((day) => balances.get(day) ?? null)} unit="₽"
                    pointAttention={(point) => {
                      const warning = attentionOf(account.attention);
                      const balance = balances.get(point.pointId ?? "");
                      return warning && balance !== undefined && -balance > Number(warning.threshold)
                        ? { ...warning, actual: String(-balance) } : undefined;
                    }}
                    onPointClick={(point) => showExplain?.(forecast(account.code, "net", point.pointId))}
                  />
                )}
              </section>;
            })}
          </Card>
            </ScreenBlock>
            <ScreenBlock
              id="details-1"
              title={blockTitle(t.calendar, layoutCopy.details)}
            >
              <Card title={t.calendar} className="p6-payment-calendar">
            <p className="muted">{t.planHint}</p>
            {list(query.data.matrix).length ? (
              <Table tableId="finance.calendar.2"
                caption={t.calendar}
                headings={[f.month, f.name, t.plan, t.actual]}
              >
                {list(query.data.matrix).map((r, i) => (
                  <tr key={i}>
                    <td>{monthLabel(text(r.month))}</td>
                    <td>{label(r.kind)}</td>
                    <td>
                      <Value value={r.plan} />
                    </td>
                    <td>
                      <Value value={r.actual} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <NoData />
            )}
          </Card>
            </ScreenBlock>
            <ScreenBlock
              id="details-2"
              title={blockTitle(t.plan, layoutCopy.details)}
            >
              <Card title={t.plan}>
            {list(query.data.items).length === 0 && <NoData />}
            {list(query.data.items).map((r) => (
              <div key={text(r.id)} className="row-between">
                <span>
                  {monthLabel(text(r.month))} · {text(r.category)} ·{" "}
                  <Value value={r.amount} />
                </span>
                {me.permissions.includes("finance.write") && (
                  <Button onClick={() => open(r)}>{f.edit}</Button>
                )}
              </div>
            ))}
          </Card>
            </ScreenBlock>
            <ScreenBlock
              id="details-3"
              title={blockTitle(t.weeks, layoutCopy.details)}
            >
              <Card title={t.weeks}>
            {list(query.data.weeks).length ? (
              list(query.data.weeks).map((w) => (
                <div key={text(w.since)}>
                  <strong>
                    {t.week} {date(text(w.since))}
                  </strong>
                  <Table tableId="finance.calendar.3"
                    caption={t.weeks}
                    headings={[
                      f.date,
                      f.counterparty,
                      f.category,
                      f.direction,
                      f.amount,
                      f.status,
                    ]}
                  >
                    {list(w.items).map((r) => (
                      <tr key={text(r.id)}>
                        <td>{date(text(r.paid_on))}</td>
                        <td>{text(r.counterparty)}</td>
                        <td>{text(r.category)}</td>
                        <td>{f.directions[r.direction as "in" | "out"]}</td>
                        <td>
                          <Value value={r.amount} />
                        </td>
                        <td>{r.planned ? t.plan : t.actual}</td>
                      </tr>
                    ))}
                  </Table>
                </div>
              ))
            ) : (
              <NoData />
            )}
          </Card>
            </ScreenBlock>
          </>
      )}
      <Dialog
        open={!!edit}
        onOpenChange={(v) => {
          if (!v) setEdit(null);
        }}
        title={t.plan}
        description={t.planHint}
      >
        <div className="p6-editor">
          <PeriodPicker
            mode="month"
            label={f.month}
            value={month}
            onChange={setMonth}
          />
          <Select
            label={f.category}
            value={category}
            onChange={setCategory}
            options={(dictionary.data?.categories || [])
              .filter((c) => c.direction !== "in")
              .map((c) => ({ value: c.code, label: c.name }))}
          />
          <Input
            label={f.amount}
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            inputMode="decimal"
          />
          <Failure error={save.error} />
          <Button
            disabled={
              save.isPending ||
              !category ||
              !month ||
              exactAmount(amount) === null ||
              Number(exactAmount(amount)) < 0
            }
            onClick={() => save.mutate(undefined)}
          >
            {f.save}
          </Button>
        </div>
      </Dialog>
    </>
    </ScreenLayout>
  );
}
