import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionTable } from "../../explain/AttentionFilter";
import { attentionOf, monthPeriod, type ExplainRequest } from "../../explain/model";
import { effectiveRoles } from "../../shell/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FieldHelp } from "../../help/FieldHelp";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Badge, Select } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, exactAmount, monthLabel, type Data } from "./model";
import { State, Value, Failure, useWrite, Table } from "./shared";
import { f2 } from "./f2Copy";
import { a } from "./advanced-copy";
import { key, Note, writeAllowed } from "./advanced-shared";
const planFormat = new Intl.NumberFormat("ru-RU");
function planAmount(input: string) {
  const clean = exactAmount(input.trim().replace(/₽$/, "").replace("−", "-"));
  if (clean === null) return null;
  const [whole, fraction = ""] = clean.split(".");
  return {
    value: `${whole}.${fraction.padEnd(2, "0")}`,
    label: `${whole.startsWith("-") ? "−" : ""}${planFormat.format(BigInt(whole.replace("-", "")))},${fraction.padEnd(2, "0")}\u00a0₽`,
  };
}
function budgetRequest(month: string, metric: string, measure: string): ExplainRequest {
  return { source: "budget", metric, period: monthPeriod(month), filters: { measure }, compare: "previous_period" };
}

export default function BudgetPlan({ month, me }: { month: string; me: Me }) {
  const [mode, setMode] = useState<"month" | "quarter" | "ytd">("month");
  const query = useQuery({
    queryKey: key("plan-fact", month, mode),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/plan-fact/{month}", {
          params: { path: { month }, query: { mode } },
        }),
      ),
  });
  return (
    <ScreenLayout page="finance:budget">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <h2>{a.tabs.budget}</h2>
      <p className="muted">{a.planHint}</p>
      <Select
        label="Шаг плана"
        value={mode}
        onChange={(v) => setMode(v as typeof mode)}
        options={[...f2.modes]}
      />
      <State query={query} />
      {query.data && mode === "month" && (
        <Editor
              key={
                month + ":" + text(record(record(query.data).budget).version)
              }
              month={month}
          me={me}
          data={record(query.data)}
        />
      )}
      {query.data && mode !== "month" && (
        <PeriodTotals data={record(query.data)} />
      )}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
function PeriodTotals({ data }: { data: Data }) {
  const totals = record(record(data.total).totals);
  const period = { since: monthPeriod(text(data.since)).since, until: monthPeriod(text(data.until)).until };
  const request = (metric: string, measure: string): ExplainRequest => ({
    source: "budget", metric, period, filters: { measure },
  });
  return (
    <Table tableId="finance.budget-plan.1" caption={a.tabs.budget} headings={[a.article, a.plan, a.fact]}
    >
      {list(data.stages)
        .filter((r) =>
          ["net_revenue", "ebitda", "net_profit"].includes(text(r.key)),
        )
        .map((r) => (
          <tr key={text(r.key)}>
            <th>
              {text(r.label)}{" "}
              {!record(totals[text(r.key)]).complete && (
                <Badge tone="warning">{a.preliminary}</Badge>
              )}
            </th>
            <td>
              <ExplainValue request={request(text(r.key), "plan")} label={text(r.label)}>
                <Value value={record(totals[text(r.key)]).plan} />
              </ExplainValue>
            </td>
            <td>
              <ExplainValue request={request(text(r.key), "actual")} label={text(r.label)}>
              <Value
                value={
                  record(totals[text(r.key)]).amount ??
                  (record(totals[text(r.key)]).known_count
                    ? record(totals[text(r.key)]).draft_amount
                    : null)
                }
              />
              </ExplainValue>
            </td>
          </tr>
        ))}
    </Table>
  );
}
function Editor({ month, me, data }: { month: string; me: Me; data: Data }) {
  const budget = record(data.budget),
    approved = record(budget.approved),
    rows = list(data.rows);
  const [values, setValues] = useState<Record<string, string>>(() =>
      Object.fromEntries(
        Object.entries(record(budget.lines)).map(([k, v]) => [k, text(v, "")]),
      ),
    ),
    [reason, setReason] = useState(""),
    [editing, setEditing] = useState<string>();
  const original = record(budget.lines);
  const invalid = Object.values(values).some((amount) => amount.trim() && planAmount(amount) === null);
  const dirty = Object.entries(values).some(([code, value]) => {
    const saved = text(original[code], "");
    return value.trim() !== "" && saved !== ""
      ? planAmount(value)?.value !== planAmount(saved)?.value : value.trim() !== saved;
  });
  const approveReason = !budget.version || dirty ? "Сначала сохраните план."
    : reason.trim().length < 3 ? "Укажите причину утверждения плана." : undefined;
  const save = useWrite((kind: "save" | "approve") =>
    kind === "save"
      ? response(
          api.PUT("/v3/finance/advanced/budget/{month}/plan", {
            params: { path: { month } },
            body: {
              budget_version: number(budget.version) ?? 0,
              lines: Object.entries(values)
                .filter(([, v]) => v.trim() !== "")
                .map(([code, amount]) => ({
                  code,
                  amount: planAmount(amount)!.value,
                })),
            },
          }),
        )
      : response(
          api.POST("/v3/finance/advanced/budget/{month}/approve", {
            params: { path: { month } },
            body: { budget_version: number(budget.version)!, reason },
          }),
        ),
  );
  return (
    <>
      <p>{approved.version ? <Badge tone="success">{a.approved} · {text(approved.version)}</Badge> : "План не утверждён"}</p>
      <p className="field-label-with-help">
        Отклонение = факт − план.
        <FieldHelp title={a.variance} text="Зелёный — лучше плана: доход выше или расход ниже. Красный — хуже плана: доход ниже или расход выше." />
      </p>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid) save.mutate("save");
        }}
      >
        <FormSection>
          <AttentionTable rows={rows} marked={(row) => !!attentionOf(row.attention)}>{(visible) => (
          <Table tableId="finance.budget-plan.2"
            caption={a.tabs.budget}
            headings={[
              a.article,
              a.plan,
              a.fact,
              a.variance,
              a.variancePct,
              a.status,
            ]}
          >
            {visible.map((r) => {
              const code = text(r.code);
              const value = values[code] ?? "";
              const parsed = planAmount(value);
              const signal = attentionOf(r.attention);
              return <tr className="p21-budget" key={code}>
                <th scope="row">{text(r.label)}</th>
                <td>
                  {writeAllowed(me) ? (
                    <input className="input" aria-label={`${a.plan}: ${text(r.label)}`}
                      aria-invalid={Boolean(value.trim() && parsed === null)}
                      title="Введите сумму в рублях, например 2 380 400,00."
                      inputMode="decimal"
                      placeholder="Введите сумму"
                      value={code !== editing && parsed !== null ? parsed.label : value}
                      onFocus={() => setEditing(code)}
                      onBlur={() => setEditing(undefined)}
                      onChange={(event) => setValues({ ...values, [code]: event.target.value })}
                    />
                  ) : (
                    <ExplainValue request={budgetRequest(month, text(r.code), "plan")} attention={undefined} label={text(r.label)}><Value value={r.plan} /></ExplainValue>
                  )}
                </td>
                <td>
                  <ExplainValue request={budgetRequest(month, text(r.code), "actual")} attention={attentionOf(r.attention)} label={text(r.label)}><Value value={r.amount} /></ExplainValue>
                </td>
                <td
                  data-tone={
                    r.favorable == null
                      ? undefined
                      : r.favorable
                        ? "success"
                        : "danger"
                  }
                >
                  <ExplainValue request={budgetRequest(month, text(r.code), "difference")} attention={undefined} label={text(r.label)}><Value value={r.plan_difference} /></ExplainValue>
                </td>
                <td data-tone={r.favorable == null ? undefined : r.favorable ? "success" : "danger"}>
                  <Value value={r.plan_difference_pct} percent />
                </td>
                <td>
                  {signal ? <span className="small">Факт отличается от плана. Порог: {Number(signal.threshold).toLocaleString("ru-RU")} %</span> : r.complete ? (
                    <Badge tone="success">{a.current}</Badge>
                  ) : (
                    <Badge tone="warning">{a.preliminary}</Badge>
                  )}
                </td>
              </tr>;
            })}
          </Table>
          )}</AttentionTable>
          <Table tableId="finance.budget-plan.3"
            caption={a.tabs.budget}
            headings={[a.article, a.plan, a.fact, a.variance]}
          >
            {list(data.totals)
              .filter((r) =>
                ["net_revenue", "ebitda", "net_profit"].includes(text(r.key)),
              )
              .map((r) => (
                <tr key={text(r.key)}>
                  <th>
                    {text(r.label)}{" "}
                    {!r.complete && (
                      <Badge tone="warning">{a.preliminary}</Badge>
                    )}
                  </th>
                  <td>
                    <Value value={r.plan} />
                  </td>
                  <td>
                    <Value value={r.display_amount} />
                  </td>
                  <td
                    data-tone={
                      r.favorable == null
                        ? undefined
                        : r.favorable
                          ? "success"
                          : "danger"
                    }
                  >
                    <Value value={r.plan_difference} />
                  </td>
                </tr>
              ))}
          </Table>
          <section>
            <h3>{f2.tax}</h3>
            <p>
              {f2.vat}: <Value value={record(data.tax_suggestion).vat_amount} />
            </p>
            <Value
              value={record(data.tax_suggestion).amount}
              reason={text(record(data.tax_suggestion).reason)}
            />
            <p className="muted">
              {text(record(data.tax_suggestion).source_note)}
            </p>
          </section>
          {writeAllowed(me) && (
            <Button type="submit" disabled={save.isPending || invalid} title={invalid ? "Проверьте суммы в плане." : undefined}>
              {a.save}
            </Button>
          )}
        </FormSection>
      </form>
      {writeAllowed(me) &&
        effectiveRoles(me).some((r) => ["head", "admin"].includes(r)) && (
          <>
            <Note value={reason} onChange={setReason} />
            <Button
              disabled={Boolean(approveReason) || save.isPending}
              title={approveReason}
              onClick={() => save.mutate("approve")}
            >
              Утвердить план · {monthLabel(month)}
            </Button>
            {approveReason && <p className="muted small">{approveReason}</p>}
          </>
        )}
      <Failure error={save.error} />
    </>
  );
}
