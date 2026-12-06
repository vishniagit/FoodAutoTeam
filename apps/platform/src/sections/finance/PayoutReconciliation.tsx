import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Badge } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import type { Me } from "../../shell/model";
import { response, list, record, text, type Data } from "./model";
import { State, NoData, Value, Failure, useWrite, Table } from "./shared";
import { f2 } from "./f2Copy";
import { a } from "./advanced-copy";
import {
  key,
  today,
  Note,
  NativeSelect,
  Grid,
  useAttempt,
  writeAllowed,
} from "./advanced-shared";
import { DrillLink, useScreenParams } from "../../experience/Navigation";
import { f } from "./copy";
import { date } from "../../lib/format";
import { payoutCopy, PayoutBankWarning, PayoutReceived, Unreconciled } from "./PayoutStatus";
import { bank } from "../../i18n/bank";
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
  const provider = useScreenParams().get("provider");
  const rows = (query.data?.items ?? []).filter((row) => !provider || provider === "all" || row.provider === provider);
  const [receipt, setReceipt] = useState<string>();
  return (
    <ScreenLayout page="finance:reconciliation">
      <>
      <h2>{a.tabs.reconciliation}</h2>
      <p className="muted">{a.bankHint} {f.payoutDifferenceHelp}</p>
      <DrillLink href={`/finance?tab=payouts${provider ? `&provider=${provider}` : ""}`} title={f.payoutBack} />
      <State query={query} />
      {query.data && <PayoutBankWarning missing={query.data.bank_data_missing} />}
      <Unreconciled rows={rows} />
      {query.data && !rows.length && <NoData reason="Нет начислений для сверки. Проверьте, загружены ли отчёты во вкладке «Выплаты площадок»." />}
      {rows.map((row) => (
        <article
          className="p21-card stack"
          key={text(row.key)}
          data-period={text(row.key)}
        >
          <div className="row-between">
            <h3>
              {text(row.channel)} · {date(text(row.since))} —{" "}
              {date(text(row.until))}
            </h3>
            <Badge tone={row.state === "matched" ? "success" : "warning"}>
              {text(row.state_name)}
            </Badge>
          </div>
          <p className="muted small">
            {[row.account_label, row.basis === "bank_order" ? `${f.bankOrder} ${text(row.bank_order)}` : null,
              `${payoutCopy.expectedOn}: ${date(text(row.expected_on))}`].filter(Boolean).join(" · ")}
          </p>
          <Grid>
            {[
              [f.expected, row.amount],
              [f.difference, row.difference],
              ...(row.state === "waiting" ? [[f.waiting, row.amount]] : []),
            ].map(([label, value]) => (
              <p key={text(label)}>
                {text(label)}: <Value value={value} reason={text(row.reason, f.payoutMissing)} />
              </p>
            ))}
            <p>{f.received}: <PayoutReceived row={row} /></p>
          </Grid>
          {row.state === "mismatch" && <p className="muted">{f.payoutCheckHelp}</p>}
          {typeof row.reason === "string" && <p className="muted">{row.reason}</p>}
          {!row.complete && row.basis !== "bank_order" && (
            <p className="muted">
              {a.preliminary}{" "}
              {Array.isArray(row.without) ? row.without.join(", ") : ""}
            </p>
          )}
          {Array.isArray(row.receipts) && row.receipts.length > 0 && (
              <ScreenBlock
                id="registry"
                title={blockTitle(a.receipt, layoutCopy.registry)}
              >
                <Table tableId="finance.payout-reconciliation.1"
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
              </ScreenBlock>
            )}
          {!["matched", "accepted", "conflict"].includes(text(row.state)) && (
              <Matches row={row} writable={writeAllowed(me)} />
            )}
          {writeAllowed(me) && row.basis !== "bank_order" &&
            !["matched", "accepted"].includes(text(row.state)) && (
              <div className="stack">
                <Button aria-expanded={receipt === row.key}
                  onClick={() => setReceipt(receipt === row.key ? undefined : text(row.key))}>
                  {f.payoutRegister}
                </Button>
                {receipt === row.key && <section aria-label={f.payoutRegister}>
                  <Receipt row={row} onSaved={() => setReceipt(undefined)} />
                </section>}
              </div>
            )}
        </article>
      ))}
      <h3>{a.history}</h3>
      <State query={events} />
      {events.data && (
          <ScreenBlock
            id="registry-1"
            title={blockTitle(a.history, layoutCopy.registry)}
          >
            <Table tableId="finance.payout-reconciliation.2"
          caption={a.history}
          headings={[a.headings.day, a.decision, a.amount]}
        >
          {list(record(events.data).items).map((e, i) => (
            <tr key={i}>
              <td>{date(text(e.created_at))}</td>
              <td>{e.action === "allocate" ? a.allocate : a.mismatch}</td>
              <td>
                <Value value={e.allocation} />
              </td>
            </tr>
          ))}
        </Table>
          </ScreenBlock>
        )}
    </>
    </ScreenLayout>
  );
}
function Receipt({ row, onSaved }: { row: Data; onSaved: () => void }) {
  const [amount, setAmount] = useState(""),
    [on, setOn] = useState(today()),
    [bank, setBank] = useState(""),
    [document, setDocument] = useState(""),
    [note, setNote] = useState(""),
    [decision, setDecision] = useState<"accept" | "mismatch">("mismatch");
  const [approvalReason, setApprovalReason] = useState("");
  const attempt = useAttempt();
  const save = useWrite(() => {
    const body = {
      amount,
      received_on: on,
      bank_account: bank,
      document,
      note,
      decision,
      approval_reason: approvalReason,
    };
    return response(
      api.POST("/v3/finance/advanced/payouts/{provider}/{since}/received", {
        params: {
          path: { provider: text(row.provider), since: text(row.reconcile_ref, text(row.since)) },
        },
        body: { ...body, idempotency_key: attempt(body) },
      }),
    );
  }, onSaved);
  return (
    <form
      className="p6-editor"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <FormSection>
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
            <p>
              {f2.difference}:{" "}
              <Value
                value={receiptDifference(row.amount, row.received, amount)}
              />
            </p>
            <p className="muted">{f2.threshold}</p>
            {decision === "accept" && (
              <Input
                label={f2.approvalReason}
                value={approvalReason}
                onChange={(e) => setApprovalReason(e.target.value)}
              />
            )}
            <Note value={note} onChange={setNote} />
          </Grid>
        </fieldset>
        <Failure error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          {a.confirm}
        </Button>
      </FormSection>
    </form>
  );
}

function Matches({ row, writable }: { row: Data; writable: boolean }) {
  const attempt = useAttempt();
  const match = useWrite((item: Data) =>
    response(
      api.POST("/v3/finance/advanced/payouts/{provider}/{since}/match", {
        params: {
          path: { provider: text(row.provider), since: text(row.reconcile_ref, text(row.since)) },
        },
        body: {
          operation_id: text(item.id),
          operation_version: Number(item.version),
          request_key: attempt(item),
          ...(typeof item.expected_version === "number" ? { expected_version: item.expected_version } : {}),
          ...(Array.isArray(item.periods) ? { periods: item.periods.map(String) } : {}),
        },
      }),
    ),
  );
  const items = list(row.suggestions).filter((item) => writable || item.bank_review);
  return (
    items.length > 0 && (
      <div className="stack">
        <p>{items.some((item) => item.bank_review) ? bank.review : f2.suggestions}</p>
        {items.map((item) => (
          <div className="row-between" key={`${text(item.id)}-${Array.isArray(item.periods) ? item.periods.join(",") : ""}`}>
            <span>
              {date(text(item.received_on))} · {text(item.account_name, text(item.account))} ·{" "}
              <Value value={item.amount} />
              <span>
                {" "}
                · {text(item.counterparty, "")} · {text(item.note, "")}
              </span>
              <span>
                {" "}
                · {item.bank_review && Number(item.difference) !== 0 ? bank.amountMismatch : f2.difference}: <Value value={item.difference} />
              </span>
              {Array.isArray(item.periods) && (
                <span> · {item.periods.length} периода, {date(text(row.since))} — {date(text(item.group_until))}</span>
              )}
            </span>
            {writable && <Button
              disabled={match.isPending}
              onClick={() => match.mutate(item)}
            >
              {Array.isArray(item.periods) ? "Подтвердить за несколько периодов" : f2.match}
            </Button>}
          </div>
        ))}
        <Failure error={match.error} />
      </div>
    )
  );
}
export function receiptDifference(
  expected: unknown,
  received: unknown,
  amount: string,
) {
  const cents = (value: unknown) => {
    const s = String(value ?? "").replace(",", ".");
    if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
    const [whole, part = ""] = s.split(".");
    return BigInt(whole) * 100n + BigInt(part.padEnd(2, "0"));
  };
  const e = cents(expected),
    r = cents(received),
    a = cents(amount);
  if (e === null || r === null || a === null) return null;
  const delta = r + a - e,
    value = delta < 0 ? -delta : delta;
  return `${delta < 0 ? "-" : ""}${value / 100n}.${String(value % 100n).padStart(2, "0")}`;
}
