import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionTable } from "../../explain/AttentionFilter";
import { attentionOf, monthPeriod, type ExplainRequest } from "../../explain/model";
import { effectiveRoles } from "../../shell/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Badge, Select } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, type Data } from "./model";
import { State, Value, Failure, useWrite, Table } from "./shared";
import { f2 } from "./f2Copy";
import { a } from "./advanced-copy";
import { key, Note, writeAllowed } from "./advanced-shared";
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
        label={a.plan}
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
    [reason, setReason] = useState("");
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
                  amount: amount.replace(",", "."),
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
      <p>
        {a.version}: {text(budget.version)}{" "}
        {!!approved.version && (
          <Badge tone="success">
            {a.approved} · {text(approved.version)}
          </Badge>
        )}
      </p>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate("save");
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
            {visible.map((r) => (
              <tr className="p21-budget" key={text(r.code)}>
                <th scope="row">{text(r.label)}</th>
                <td>
                  {writeAllowed(me) ? (
                    <Input
                      label={`${a.plan}: ${text(r.label)}`}
                      value={values[text(r.code)] ?? ""}
                      inputMode="decimal"
                      onChange={(e) =>
                        setValues({ ...values, [text(r.code)]: e.target.value })
                      }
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
                <td>
                  <Value value={r.plan_difference_pct} percent />
                </td>
                <td>
                  {r.complete ? (
                    <Badge tone="success">{a.current}</Badge>
                  ) : (
                    <Badge tone="warning">{a.preliminary}</Badge>
                  )}
                </td>
              </tr>
            ))}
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
            <Button type="submit" disabled={save.isPending}>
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
              disabled={
                reason.length < 3 ||
                !budget.version ||
                save.isPending ||
                JSON.stringify(values) !== JSON.stringify(record(budget.lines))
              }
              onClick={() => save.mutate("approve")}
            >
              {a.approvePlan}
            </Button>
          </>
        )}
      <Failure error={save.error} />
    </>
  );
}
