import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Badge } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import type { Me } from "../../shell/model";
import { response, list, record, text, type Data } from "./model";
import { State, NoData, Value, Failure, useWrite, Table } from "./shared";
import { a } from "./advanced-copy";
import {
  key,
  today,
  Note,
  NativeSelect,
  Grid,
  useAttempt,
  writeAllowed,
  stateName,
} from "./advanced-shared";
import { date } from "../../lib/format";
export default function PayoutReconciliation({ me }: { me: Me }) {
  const query = useQuery({
    queryKey: key("payouts"),
    queryFn: () => response(api.GET("/v3/finance/advanced/payouts")),
  });
  const events = useQuery({
    queryKey: key("payout-events"),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/payout-events", {
          params: { query: { limit: 100 } },
        }),
      ),
  });
  const rows = list(record(query.data).items);
  return (
    <>
      <h2>{a.tabs.reconciliation}</h2>
      <p className="muted">{a.bankHint}</p>
      <State query={query} />
      {query.data && !rows.length && <NoData />}
      {rows.map((row) => (
        <article className="p21-card stack" key={text(row.key)}>
          <div className="row-between">
            <h3>
              {text(row.channel)} · {date(text(row.since))} —{" "}
              {date(text(row.until))}
            </h3>
            <Badge tone={row.state === "matched" ? "success" : "warning"}>
              {stateName(row.state)}
            </Badge>
          </div>
          <Grid>
            {[
              [a.expected, row.amount],
              [a.received, row.received],
              [a.payoutDifference, row.difference],
            ].map(([label, value]) => (
              <p key={text(label)}>
                {text(label)}: <Value value={value} />
              </p>
            ))}
          </Grid>
          {!row.complete && (
            <p className="muted">
              {a.preliminary}{" "}
              {Array.isArray(row.without) ? row.without.join(", ") : ""}
            </p>
          )}
          {Array.isArray(row.receipts) && row.receipts.length > 0 && (
            <Table
              caption={a.receipt}
              headings={[a.receivedOn, a.amount, a.bank, a.document]}
            >
              {list(row.receipts).map((r, i) => (
                <tr key={i}>
                  <td>{date(text(r.on))}</td>
                  <td>
                    <Value value={r.amount} />
                  </td>
                  <td>{text(r.bank_account)}</td>
                  <td>{text(r.document)}</td>
                </tr>
              ))}
            </Table>
          )}
          {writeAllowed(me) &&
            !["matched", "accepted"].includes(text(row.state)) && (
              <details>
                <summary>{a.receipt}</summary>
                <Receipt row={row} />
              </details>
            )}
        </article>
      ))}
      <h3>{a.history}</h3>
      <State query={events} />
      {events.data && (
        <Table
          caption={a.history}
          headings={[a.headings.day, a.decision, a.amount, a.headings.id]}
        >
          {list(record(events.data).items).map((e, i) => (
            <tr key={i}>
              <td>{date(text(e.created_at))}</td>
              <td>{e.action === "allocate" ? a.allocate : a.mismatch}</td>
              <td>
                <Value value={e.allocation} />
              </td>
              <td>{text(e.id)}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}
function Receipt({ row }: { row: Data }) {
  const [amount, setAmount] = useState(""),
    [on, setOn] = useState(today()),
    [bank, setBank] = useState(""),
    [document, setDocument] = useState(""),
    [note, setNote] = useState(""),
    [decision, setDecision] = useState<"accept" | "mismatch">("accept");
  const attempt = useAttempt();
  const save = useWrite(() => {
    const body = {
      amount,
      received_on: on,
      bank_account: bank,
      document,
      note,
      decision,
    };
    return response(
      api.POST("/v3/finance/advanced/payouts/{provider}/{since}/received", {
        params: {
          path: { provider: text(row.provider), since: text(row.since) },
        },
        body: { ...body, idempotency_key: attempt(body) },
      }),
    );
  });
  return (
    <form
      className="p6-editor"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <fieldset disabled={save.isPending}>
        <Grid>
          <Input
            label={a.amount}
            value={amount}
            required
            inputMode="decimal"
            pattern="[0-9]+([.,][0-9]{1,2})?"
            onChange={(e) => setAmount(e.target.value.replace(",", "."))}
          />
          <PeriodPicker
            mode="date"
            label={a.receivedOn}
            value={on}
            onChange={setOn}
            max={today()}
            required
          />
          <Input
            label={a.bank}
            value={bank}
            onChange={(e) => setBank(e.target.value)}
            required
          />
          <Input
            label={a.document}
            value={document}
            onChange={(e) => setDocument(e.target.value)}
            required
          />
          <NativeSelect
            label={a.decision}
            value={decision}
            onChange={(v) => setDecision(v as typeof decision)}
            options={[
              { value: "accept", label: a.accept },
              { value: "mismatch", label: a.mismatch },
            ]}
          />
          <Note value={note} onChange={setNote} />
        </Grid>
      </fieldset>
      <Failure error={save.error} />
      <Button type="submit" disabled={save.isPending}>
        {a.confirm}
      </Button>
    </form>
  );
}
