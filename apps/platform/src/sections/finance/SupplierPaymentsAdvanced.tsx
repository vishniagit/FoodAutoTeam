import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { date } from "../../lib/format";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input, Badge } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import type { Me } from "../../shell/model";
import { response, list, record, text, number, type Data } from "./model";
import { State, NoData, Value, Failure, useWrite } from "./shared";
import { f2 } from "./f2Copy";
import { a } from "./advanced-copy";
import {
  key,
  Grid,
  Note,
  NativeSelect,
  useAttempt,
  today,
  Pager,
  stateName,
} from "./advanced-shared";
export default function SupplierPaymentsAdvanced({ me }: { me: Me }) {
  const [offset, setOffset] = useState(0),
    [order, setOrder] = useState("");
  const query = useQuery({
    queryKey: key("supplier", offset),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/supplier-payments", {
          params: { query: { offset, limit: 25 } },
        }),
      ),
  });
  const aging = useQuery({
    queryKey: key("supplier-aging"),
    queryFn: () => response(api.GET("/v3/finance/advanced/supplier-aging")),
  });
  const rows = list(record(query.data).items);
  return (
    <ScreenLayout page="finance:supplier">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <h2>{a.tabs.supplier}</h2>
      <p className="muted">{a.internal}</p>
      <State query={query} />
      <State query={aging} />
      {aging.data && (
        <section>
          <h3>{f2.aging}</h3>
          {aging.data.reason ? (
            <NoData reason={text(aging.data.reason)} />
          ) : (
            Object.entries(f2.buckets).map(([code, label]) => (
              <p key={code}>
                {label}: <Value value={record(aging.data.buckets)[code]} />
              </p>
            ))
          )}
        </section>
      )}
      {query.data && !rows.length && <NoData />}
      {rows.map((r) => (
        <article className="p21-card" key={text(r.order_id)}>
          <div className="row-between">
            <Button
              variant="ghost"
              onClick={() =>
                setOrder(order === r.order_id ? "" : text(r.order_id))
              }
            >
              Поставщик: {text(r.supplier)} · {text(r.sku_name)}
            </Button>
            <Badge>{stateName(r.state)}</Badge>
          </div>
          <p>
            Сумма заказа: <Value value={r.total} />
          </p>
          <p>
            {a.paid}: <Value value={r.paid} /> · {a.remaining}:{" "}
            <Value value={r.remaining} />
          </p>
          {order === r.order_id && (
                <OrderPlan me={me} order={order} row={r} />
              )}
            </article>
      ))}
      <Pager
        offset={offset}
        more={Boolean(record(record(query.data).pagination).has_more)}
        onChange={setOffset}
      />
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
function OrderPlan({ order, me, row }: { order: string; me: Me; row: Data }) {
  const query = useQuery({
    queryKey: key("order-plan", order),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/order-payments/orders/{order_id}", {
          params: { path: { order_id: order } },
        }),
      ),
  });
  const data = record(query.data),
    plan = record(data.plan);
  const [ref, setRef] = useState(""),
    [note, setNote] = useState(""),
    [edit, setEdit] = useState(false),
    [stages, setStages] = useState<
      {
        stage_id: string;
        label: string;
        due_on: string;
        amount: string;
        cash_entry_id?: string | null;
        cash_source_hash?: string | null;
      }[]
    >([]),
    [stage, setStage] = useState(""),
    [amount, setAmount] = useState(""),
    [on, setOn] = useState(today());
  const cashOptions = useQuery({
    queryKey: key("order-cash-options", order),
    enabled: edit && me.permissions.includes("finance.read"),
    queryFn: () =>
      response(
        api.GET("/v3/finance/advanced/order-payments/cash-options", {
          params: { query: { limit: 100 } },
        }),
      ),
  });
  const attempt = useAttempt();
  const save = useWrite(
    (kind: "terms" | "confirm" | "cancel" | "payment") => {
      const body = {
        version: number(plan.version) ?? 0,
        order_version: number(data.order_version)!,
        source_ref: ref,
        source_note: note,
      };
      const values = {
        ...body,
        ...(kind === "terms"
          ? { stages }
          : kind === "payment"
            ? { stage_id: stage, amount, paid_on: on }
            : {}),
      };
      const payload = {
        ...body,
        idempotency_key: attempt({ order, kind, ...values }),
      };
      const params = { path: { order_id: order } };
      if (kind === "terms")
        return response(
          api.PUT(
            "/v3/finance/advanced/order-payments/orders/{order_id}/terms",
            { params, body: { ...payload, stages } },
          ),
        );
      if (kind === "confirm")
        return response(
          api.POST(
            "/v3/finance/advanced/order-payments/orders/{order_id}/confirm",
            { params, body: payload },
          ),
        );
      if (kind === "cancel")
        return response(
          api.POST(
            "/v3/finance/advanced/order-payments/orders/{order_id}/cancel",
            { params, body: payload },
          ),
        );
      return response(
        api.POST(
          "/v3/finance/advanced/order-payments/orders/{order_id}/payments",
          {
            params,
            body: { ...payload, stage_id: stage, amount, paid_on: on },
          },
        ),
      );
    },
    () => setEdit(false),
  );
  const history = useQuery({
    queryKey: key("order-history", order, plan.version),
    enabled: !!plan.id,
    queryFn: () =>
      response(
        api.GET(
          "/v3/finance/advanced/order-payments/plans/{identity}/history",
          { params: { path: { identity: text(plan.id) } } },
        ),
      ),
  });
  return (
    <div className="p6-editor">
      <State query={query} />
      {query.data && (
        <>
          <p>
            {a.status}: {stateName(plan.status)} · {a.order}:{" "}
            {text(row.order_status)}
          </p>
          {list(plan.stages).map((s) => (
            <p key={text(s.stage_id)}>
              {text(s.label)} · {s.due_on ? date(text(s.due_on)) : a.unknown} ·{" "}
              <Value value={s.amount} /> · {a.remaining}:{" "}
              <Value value={s.remaining} />
            </p>
          ))}
          {data.may_propose === true && (
            <Button
              onClick={() => {
                setStages(
                  list(plan.stages).map((s) => ({
                    stage_id: text(s.stage_id),
                    label: text(s.label),
                    due_on: text(s.due_on),
                    amount: text(s.amount),
                    cash_entry_id:
                      typeof s.cash_entry_id === "string"
                        ? s.cash_entry_id
                        : null,
                    cash_source_hash:
                      typeof s.cash_source_hash === "string"
                        ? s.cash_source_hash
                        : null,
                  })),
                );
                setEdit(!edit);
              }}
            >
              {edit ? a.cancel : a.terms}
            </Button>
          )}
          <Grid>
            <Note label={a.sourceRef} value={ref} onChange={setRef} />
            <Note label={a.sourceNote} value={note} onChange={setNote} />
          </Grid>
          {edit && (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                save.mutate("terms");
              }}
            >
              <FormSection>
                {stages.map((s, i) => (
                  <div className="p21-row" key={s.stage_id}>
                    <Input
                      label={a.stage}
                      required
                      minLength={3}
                      value={s.label}
                      onChange={(e) =>
                        setStages(
                          stages.map((r, n) =>
                            n === i ? { ...r, label: e.target.value } : r,
                          ),
                        )
                      }
                    />
                    <PeriodPicker
                      mode="date"
                      label={a.due}
                      value={s.due_on}
                      onChange={(due_on) =>
                        setStages(
                          stages.map((r, n) =>
                            n === i ? { ...r, due_on } : r,
                          ),
                        )
                      }
                      required
                    />
                    <Input
                      label={a.amount}
                      required
                      value={s.amount}
                      onChange={(e) =>
                        setStages(
                          stages.map((r, n) =>
                            n === i
                              ? {
                                  ...r,
                                  amount: e.target.value.replace(",", "."),
                                }
                              : r,
                          ),
                        )
                      }
                    />
                    {me.permissions.includes("finance.read") && (
                      <NativeSelect
                        label={a.plannedCash}
                        value={s.cash_entry_id || ""}
                        onChange={(id) => {
                          const cash = list(
                            record(cashOptions.data).items,
                          ).find((c) => c.id === id);
                          setStages(
                            stages.map((r, n) =>
                              n === i
                                ? {
                                    ...r,
                                    cash_entry_id: id || null,
                                    cash_source_hash: cash
                                      ? text(cash.source_hash)
                                      : null,
                                  }
                                : r,
                            ),
                          );
                        }}
                        options={[
                          { value: "", label: a.choose },
                          ...(s.cash_entry_id &&
                          !list(record(cashOptions.data).items).some(
                            (c) => c.id === s.cash_entry_id,
                          )
                            ? [
                                {
                                  value: s.cash_entry_id,
                                  label: s.cash_entry_id,
                                },
                              ]
                            : []),
                          ...list(record(cashOptions.data).items).map((c) => ({
                            value: text(c.id),
                            label: `${text(c.day)} · ${text(c.label)} · ${text(c.amount)} ₽`,
                          })),
                        ]}
                      />
                    )}
                    <Button
                      type="button"
                      onClick={() =>
                        setStages(stages.filter((_, n) => n !== i))
                      }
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
                        stage_id: crypto.randomUUID(),
                        label: "",
                        due_on: today(),
                        amount: "",
                      },
                    ])
                  }
                >
                  {a.add}
                </Button>
                <Button
                  type="submit"
                  disabled={
                    !stages.length ||
                    ref.length < 3 ||
                    note.length < 3 ||
                    save.isPending
                  }
                >
                  {a.save}
                </Button>
              </FormSection>
            </form>
          )}
          {data.may_confirm === true && plan.id && (
            <div className="toolbar">
              {plan.status === "draft" && (
                <Button
                  disabled={ref.length < 3 || note.length < 3 || save.isPending}
                  onClick={() => save.mutate("confirm")}
                >
                  {a.confirm}
                </Button>
              )}
              {plan.status !== "cancelled" && (
                <Button
                  disabled={ref.length < 3 || note.length < 3 || save.isPending}
                  onClick={() => save.mutate("cancel")}
                >
                  {a.cancelRequest}
                </Button>
              )}
            </div>
          )}
          {data.may_confirm === true && plan.status === "ready" && (
            <details><summary>{a.bankPaymentAction}</summary><form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                save.mutate("payment");
              }}
            >
              <FormSection>
                <Grid>
                  <NativeSelect
                    label={a.stage}
                    value={stage}
                    onChange={setStage}
                    options={[
                      { value: "", label: a.choose },
                      ...list(plan.stages).map((s) => ({
                        value: text(s.stage_id),
                        label: text(s.label),
                      })),
                    ]}
                    required
                  />
                  <Input
                    label={a.amount}
                    value={amount}
                    required
                    onChange={(e) =>
                      setAmount(e.target.value.replace(",", "."))
                    }
                  />
                  <PeriodPicker
                    mode="date"
                    label={a.paidOn}
                    value={on}
                    onChange={setOn}
                    required
                    max={today()}
                  />
                </Grid>
                <Button
                  type="submit"
                  disabled={
                    !stage ||
                    ref.length < 3 ||
                    note.length < 3 ||
                    save.isPending ||
                    !me.permissions.includes("finance.write")
                  }
                >
                  {a.pay}
                </Button>
              </FormSection>
            </form></details>
          )}
          <details>
            <summary>{a.history}</summary>
            <State query={history} />
            {list(record(history.data).items).map((h, i) => (
              <p key={i}>
                {h.created_at ? date(text(h.created_at)) : a.unknown} ·{" "}
                {stateName(h.action)} · <Value value={h.payment_amount} />
              </p>
            ))}
          </details>
        </>
      )}
      <Failure error={save.error} />
    </div>
  );
}
