import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Badge } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, type Data } from "./model";
import { State, Value, Failure, useWrite, Table } from "./shared";
import { a } from "./advanced-copy";
import { key, Note, writeAllowed } from "./advanced-shared";
export default function BudgetPlan({ month, me }: { month: string; me: Me }) {
  const query = useQuery({
    queryKey: key("plan-fact", month),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/plan-fact/{month}", {
          params: { path: { month } },
        }),
      ),
  });
  return (
    <>
      <h2>{a.tabs.budget}</h2>
      <p className="muted">{a.planHint}</p>
      <State query={query} />
      {query.data && (
        <Editor
          key={month + ":" + text(record(record(query.data).budget).version)}
          month={month}
          me={me}
          data={record(query.data)}
        />
      )}
    </>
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
        <Table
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
          {rows.map((r) => (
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
                  <Value value={r.plan} />
                )}
              </td>
              <td>
                <Value value={r.amount} />
              </td>
              <td>
                <Value value={r.plan_difference} />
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
        {writeAllowed(me) && (
          <Button type="submit" disabled={save.isPending}>
            {a.save}
          </Button>
        )}
      </form>
      {writeAllowed(me) &&
        me.roles.some((r) => ["head", "admin"].includes(r)) && (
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
