import { effectiveRoles } from "../../shell/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { Textarea } from "../../ui/primitives";
import { date } from "../../lib/format";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import type { Me } from "../../shell/model";
import { Input, Button, Badge, Toolbar } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { response, list, record, text, number, type Data } from "./model";
import { State, NoData, Failure, useWrite, Value } from "./shared";
import { a } from "./advanced-copy";
import {
  key,
  NativeSelect,
  Note,
  Grid,
  Pager,
  useAttempt,
  today,
  writeAllowed,
  stateName,
} from "./advanced-shared";
export default function RequestWorkflow({
  me,
  month,
}: {
  me: Me;
  month: string;
}) {
  const [status, setStatus] = useState(""),
    [offset, setOffset] = useState(0),
    [selected, setSelected] = useState(""),
    [creating, setCreating] = useState(() =>
      new URLSearchParams(location.search).has("order"),
    );
  const query = useQuery({
    queryKey: key("requests", status, offset),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/requests", {
          params: {
            query: {
              status: (status as "draft") || undefined,
              offset,
              limit: 25,
            },
          },
        }),
      ),
  });
  const options = useQuery({
    queryKey: key("request-options"),
    queryFn: () => response(api.GET("/v3/finance/advanced/requests/options")),
  });
  return (
    <ScreenLayout page="finance:requests">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <h2>{a.tabs.requests}</h2>
      <Toolbar>
        <NativeSelect
          label={a.status}
          value={status}
          onChange={(v) => {
            setStatus(v);
            setOffset(0);
          }}
          options={[
            { value: "", label: "Все статусы" },
            ...[
              "draft",
              "submitted",
              "approved",
              "rejected",
              "confirmed",
              "cancelled",
            ].map((v) => ({ value: v, label: a.states[v] })),
          ]}
        />
        {writeAllowed(me) && (
          <Button
            onClick={() => {
              setCreating(!creating);
              setSelected("");
            }}
          >
            {creating ? a.cancel : a.create}
          </Button>
        )}
      </Toolbar>
      <State query={query} />
      <State query={options} />
      {creating && options.data && (
        <RequestForm
          month={month}
          options={record(options.data)}
          done={(id) => {
            setCreating(false);
            setSelected(id);
          }}
        />
      )}
      {list(record(query.data).items).map((r) => (
        <article className="p21-card" key={text(r.id)}>
          <div className="row-between">
            <Button
              variant="ghost"
              onClick={() => {
                setSelected(selected === r.id ? "" : text(r.id));
                setCreating(false);
              }}
            >
              {text(r.title)}
            </Button>
            <Badge>{stateName(r.status)}</Badge>
          </div>
          <p>
            Поставщик: {text(r.counterparty)} · Сумма <Value value={r.amount} /> ·{" "}
                {a.remaining}: <Value value={r.remaining} />
          </p>
        </article>
      ))}
      {query.data && !list(record(query.data).items).length && <NoData />}
      <Pager
        offset={offset}
        more={Boolean(record(query.data).has_more)}
        onChange={setOffset}
      />
      {selected && (
        <RequestDetail
          key={selected}
          id={selected}
          me={me}
          month={month}
          options={record(options.data)}
        />
      )}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
type Allocation = { month: string; amount: string };
type Stage = { id: string; label: string; due_on: string; amount: string };
function RequestForm({
  month,
  options,
  row,
  done,
}: {
  month: string;
  options: Data;
  row?: Data;
  done: (id: string) => void;
}) {
  const [title, setTitle] = useState(text(row?.title, "")),
    [counterparty, setCounterparty] = useState(text(row?.counterparty, "")),
    [amount, setAmount] = useState(text(row?.amount, "")),
    [code, setCode] = useState(text(row?.pnl_code, "company_opex")),
    [source, setSource] = useState(text(row?.source_note, "")),
    [documents, setDocuments] = useState(
      Array.isArray(row?.documents) ? row.documents.join("\n") : "",
    ),
    [payroll, setPayroll] = useState(Boolean(row?.is_payroll)),
    [correction, setCorrection] = useState(text(row?.correction_of, ""));
  const [allocations, setAllocations] = useState<Allocation[]>(
    row
      ? list(row.allocations).map((v) => ({
          month: text(v.month),
          amount: text(v.amount),
        }))
      : [{ month, amount: "" }],
  );
  const [stages, setStages] = useState<Stage[]>(
    row
      ? list(row.payment_schedule).map((v) => ({
          id: text(v.id),
          label: text(v.label),
          due_on: text(v.due_on),
          amount: text(v.amount),
        }))
      : [],
  );
  const [orderId, setOrderId] = useState(() =>
    row ? "" : new URLSearchParams(location.search).get("order") || "",
  );
  const orders = useQuery({
    queryKey: key("request-orders"),
    enabled: !row,
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/supplier-payments", {
          params: { query: { limit: 100 } },
        }),
      ),
  });
  const attempt = useAttempt();
  const save = useWrite(
    () => {
      const values = {
        title,
        counterparty,
        amount,
        currency: "RUB" as const,
        pnl_code: code as
          | "company_opex"
          | "advertising"
          | "fulfillment"
          | "delivery"
          | "interest",
        allocations,
        payment_schedule: stages,
        source_note: source,
        documents: documents.split("\n").filter(Boolean),
        is_payroll: payroll,
        correction_of: correction || null,
      };
      const body = { ...values, request_key: attempt(values) };
      return row
        ? response(
            api.PATCH("/v3/finance/advanced/requests/{identity}", {
              params: { path: { identity: text(row.id) } },
              body: { ...body, version: number(row.version)! },
            }),
          )
        : orderId
          ? response(
              api.POST("/v3/finance/advanced/requests/for-order/{order_id}", {
                params: { path: { order_id: orderId } },
                body,
              }),
            )
          : response(api.POST("/v3/finance/advanced/requests", { body }));
    },
    (data) => done(text(record(data).id)),
  );
  return (
    <form
      className="p21-card p6-editor"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <FormSection>
        <fieldset disabled={save.isPending}>
          {!row && (
            <NativeSelect
              label={a.order}
              value={orderId}
              onChange={setOrderId}
              options={[
                { value: "", label: a.choose },
                ...list(record(orders.data).items).map((o) => ({
                  value: text(o.order_id),
                  label: `${text(o.supplier)} · ${text(o.sku_name)}`,
                })),
              ]}
            />
          )}
          <Grid>
            <Input
              label={a.requestTitle}
              value={title}
              required
              minLength={3}
              onChange={(e) => setTitle(e.target.value)}
            />
            <Input
              label={a.counterparty}
              value={counterparty}
              required
              onChange={(e) => setCounterparty(e.target.value)}
            />
            <Input
              label={a.amount}
              labelAside={<FieldHelp title={a.amount} text={fieldHelp.requestAmount} />}
              value={amount}
              inputMode="decimal"
              required
              onChange={(e) => setAmount(e.target.value.replace(",", "."))}
            />
            <NativeSelect
              label={a.article}
              value={code}
              onChange={setCode}
              options={list(options.pnl_codes).map((v) => ({
                value: text(v.code),
                label: text(v.label),
              }))}
            />
            <Note value={source} onChange={setSource} />
            <Input
              label={a.correctionId}
              value={correction}
              onChange={(e) => setCorrection(e.target.value)}
            />
          </Grid>
          <Textarea
            label={a.documents}
            value={documents}
            onChange={(e) => setDocuments(e.target.value)}
          />
          {options.can_payroll === true && (
            <label className="p6-check">
              <input
                type="checkbox"
                checked={payroll}
                onChange={(e) => setPayroll(e.target.checked)}
              />
              {a.payroll}
            </label>
          )}
          <h3>{a.recognition}</h3>
          {allocations.map((v, i) => (
            <div className="p21-row" key={i}>
              <PeriodPicker
                mode="month"
                label={a.month}
                value={v.month}
                onChange={(month) =>
                  setAllocations(
                    allocations.map((r, n) => (i === n ? { ...r, month } : r)),
                  )
                }
              />
              <Input
                label={a.amount}
                value={v.amount}
                required
                onChange={(e) =>
                  setAllocations(
                    allocations.map((r, n) =>
                      i === n
                        ? { ...r, amount: e.target.value.replace(",", ".") }
                        : r,
                    ),
                  )
                }
              />
              <Button
                type="button"
                disabled={allocations.length === 1}
                onClick={() =>
                  setAllocations(allocations.filter((_, n) => n !== i))
                }
              >
                {a.remove}
              </Button>
            </div>
          ))}
          <Button
            type="button"
            onClick={() =>
              setAllocations([...allocations, { month, amount: "" }])
            }
          >
            {a.add}
          </Button>
          <h3>{a.schedule}</h3>
          {stages.map((v, i) => (
            <div className="p21-card p21-row" key={v.id}>
              <Input
                label={a.stage}
                value={v.label}
                required
                onChange={(e) =>
                  setStages(
                    stages.map((r, n) =>
                      i === n ? { ...r, label: e.target.value } : r,
                    ),
                  )
                }
              />
              <PeriodPicker
                mode="date"
                label={a.due}
                value={v.due_on}
                required
                onChange={(due_on) =>
                  setStages(
                    stages.map((r, n) => (i === n ? { ...r, due_on } : r)),
                  )
                }
              />
              <Input
                label={a.amount}
                value={v.amount}
                required
                onChange={(e) =>
                  setStages(
                    stages.map((r, n) =>
                      i === n
                        ? { ...r, amount: e.target.value.replace(",", ".") }
                        : r,
                    ),
                  )
                }
              />
              <Button
                type="button"
                onClick={() => setStages(stages.filter((_, n) => n !== i))}
              >
                {a.remove}
              </Button>
            </div>
          ))}
          <Button
            type="button"
            onClick={() =>
              setStages([
                ...stages,
                {
                  id: crypto.randomUUID(),
                  label: "",
                  due_on: today(),
                  amount: "",
                },
              ])
            }
          >
            {a.add}
          </Button>
        </fieldset>
        <Failure error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          {a.save}
        </Button>
      </FormSection>
    </form>
  );
}
function RequestDetail({
  id,
  me,
  month,
  options,
}: {
  id: string;
  me: Me;
  month: string;
  options: Data;
}) {
  const query = useQuery({
    queryKey: key("request", id),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/requests/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
  });
  const history = useQuery({
    queryKey: key("request-history", id),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/requests/{identity}/history", {
          params: { path: { identity: id } },
        }),
      ),
  });
  const approval = useQuery({
    queryKey: key("request-approval", id, record(query.data).approval_version),
    enabled: !!record(query.data).approval_id,
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/requests/{identity}/approval", {
          params: { path: { identity: id } },
        }),
      ),
  });
  const [cashSearch, setCashSearch] = useState(""),
    [cashOffset, setCashOffset] = useState(0);
  const cash = useQuery({
    queryKey: key("request-cash", id, cashSearch, cashOffset),
    enabled: !!record(record(query.data).can).pay,
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/requests/payment-options", {
          params: {
            query: { request_id: id, q: cashSearch, offset: cashOffset },
          },
        }),
      ),
  });
  const [reason, setReason] = useState(""),
    [editing, setEditing] = useState(false),
    [cashId, setCashId] = useState(""),
    [paymentAmount, setPaymentAmount] = useState(""),
    [stage, setStage] = useState("");
  const attempt = useAttempt();
  const row = record(query.data),
    can = record(row.can),
    review = record(approval.data);
  const action = useWrite(
    (
      kind:
        | "submit"
        | "confirm"
        | "cancel"
        | "approve"
        | "reject"
        | { voidId: string }
        | "pay",
    ) => {
      const body = { version: number(row.version)!, reason };
      const payload = { ...body, request_key: attempt({ id, kind, ...body }) };
      const params = { path: { identity: id } };
      if (kind === "approve" || kind === "reject")
        return response(
          api.POST("/v3/finance/advanced/requests/{identity}/decision", {
            params,
            body: {
              version: number(review.version)!,
              decision: kind === "approve" ? "approve" : "reject",
              comment: reason,
              role: Array.isArray(review.pending_roles)
                ? (review.pending_roles.find((r) =>
                    effectiveRoles(me).includes(String(r)),
                  ) as string)
                : undefined,
            },
          }),
        );
      if (kind === "submit")
        return response(
          api.POST("/v3/finance/advanced/requests/{identity}/submit", {
            params,
            body: {
              version: payload.version,
              request_key: payload.request_key,
            },
          }),
        );
      if (kind === "confirm")
        return response(
          api.POST("/v3/finance/advanced/requests/{identity}/confirm", {
            params,
            body: payload,
          }),
        );
      if (kind === "cancel")
        return response(
          api.POST("/v3/finance/advanced/requests/{identity}/cancel", {
            params,
            body: payload,
          }),
        );
      if (typeof kind === "object")
        return response(
          api.POST(
            "/v3/finance/advanced/requests/{identity}/payments/{allocation_id}/unallocate",
            {
              params: { path: { identity: id, allocation_id: kind.voidId } },
              body: payload,
            },
          ),
        );
      const selected = list(record(cash.data).items).find(
        (c) => c.id === cashId,
      );
      const payBody = {
        ...body,
        amount: paymentAmount,
        cash_entry_id: cashId,
        cash_version: number(selected?.version)!,
        stage_id: stage || null,
      };
      return response(
        api.POST("/v3/finance/advanced/requests/{identity}/payments", {
          params,
          body: { ...payBody, request_key: attempt({ id, ...payBody }) },
        }),
      );
    },
  );
  return (
    <section className="p21-card stack">
      <State query={query} />
      {query.data && (
        <>
          <h3>{text(row.title)}</h3>
          <p>{text(row.source_note)}</p>
          <p>
            {a.paid}: <Value value={row.paid} /> · {a.remaining}:{" "}
            <Value value={row.remaining} />
          </p>
          <ul>
            {Array.isArray(row.documents) &&
              row.documents.map((v, i) => <li key={i}>{text(v)}</li>)}
          </ul>
          <Grid>
            {list(row.allocations).map((r, i) => (
              <p key={i}>
                {text(r.month)} · <Value value={r.amount} />
              </p>
            ))}
          </Grid>
          {can.edit === true && (
            <Button onClick={() => setEditing(!editing)}>
              {editing ? a.cancel : a.edit}
            </Button>
          )}
          {editing && (
            <RequestForm
              row={row}
              month={month}
              options={options}
              done={() => setEditing(false)}
            />
          )}
          <Note value={reason} onChange={setReason} />
          <div className="toolbar">
            {can.submit === true && (
              <Button
                disabled={action.isPending}
                onClick={() => action.mutate("submit")}
              >
                {a.submit}
              </Button>
            )}
            {review.can_decide === true &&
              me.permissions.includes("approvals.decide") && (
                <>
                  <Button
                    disabled={action.isPending}
                    onClick={() => action.mutate("approve")}
                  >
                    {a.approve}
                  </Button>
                  <Button
                    disabled={reason.length < 3 || action.isPending}
                    onClick={() => action.mutate("reject")}
                  >
                    {a.reject}
                  </Button>
                </>
              )}
            {can.confirm === true && (
              <Button
                disabled={reason.length < 3 || action.isPending}
                onClick={() => action.mutate("confirm")}
              >
                {a.recognize}
              </Button>
            )}
            {can.cancel === true && (
              <Button
                disabled={reason.length < 3 || action.isPending}
                onClick={() => action.mutate("cancel")}
              >
                {a.cancelRequest}
              </Button>
            )}
          </div>
          {!!row.approval_id && <State query={approval} />}
          {can.pay === true && (
            <>
              <h3>{a.allocate}</h3>
              <Input
                label={a.counterparty}
                value={cashSearch}
                onChange={(e) => {
                  setCashSearch(e.target.value);
                  setCashOffset(0);
                }}
              />
              <State query={cash} />
              <Pager
                offset={cashOffset}
                more={Boolean(record(cash.data).has_more)}
                onChange={setCashOffset}
              />
              {cash.data && !list(record(cash.data).items).length && (
                <p className="muted">{a.noCash}</p>
              )}
              <Grid>
                <NativeSelect
                  label={a.cash}
                  value={cashId}
                  onChange={setCashId}
                  options={[
                    { value: "", label: a.choose },
                    ...list(record(cash.data).items).map((c) => ({
                      value: text(c.id),
                      label: `${text(c.paid_on)} · ${text(c.counterparty)} · ${text(c.available)} ₽`,
                    })),
                  ]}
                />
                <NativeSelect
                  label={a.stage}
                  value={stage}
                  onChange={setStage}
                  options={[
                    { value: "", label: "Все статусы" },
                    ...list(row.payment_schedule).map((c) => ({
                      value: text(c.id),
                      label: text(c.label),
                    })),
                  ]}
                />
                <Input
                  label={a.amount}
                  value={paymentAmount}
                  onChange={(e) =>
                    setPaymentAmount(e.target.value.replace(",", "."))
                  }
                />
              </Grid>
              <Button
                disabled={
                  !cashId ||
                  !paymentAmount ||
                  reason.length < 3 ||
                  action.isPending
                }
                onClick={() => action.mutate("pay")}
              >
                {a.allocate}
              </Button>
            </>
          )}
          {list(row.payments).map((p) => (
            <p key={text(p.id)}>
              <Value value={p.amount} /> ·{" "}
              {p.paid_on ? date(text(p.paid_on)) : a.unknown}{" "}
              {writeAllowed(me) && !p.void && (
                <Button
                  disabled={reason.length < 3 || action.isPending}
                  onClick={() => action.mutate({ voidId: text(p.id) })}
                >
                  {a.unallocate}
                </Button>
              )}
            </p>
          ))}
          <Failure error={action.error} />
          <details>
            <summary>{a.history}</summary>
            <State query={history} />
            {list(record(history.data).items).map((h, i) => (
              <p key={i}>
                {h.created_at ? date(text(h.created_at)) : a.unknown} ·{" "}
                {stateName(h.action)} · {text(h.reason, "")}
              </p>
            ))}
          </details>
        </>
      )}
    </section>
  );
}
