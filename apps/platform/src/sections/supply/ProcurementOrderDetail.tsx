import { effectiveRoles } from "../../shell/model";
import { p20 } from "../../i18n/p20";
import { procurementStatus, procurementText } from "../../i18n/procurement";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { Button, Card } from "../../ui/primitives";
import { DateValue, State, Value, record, rows, text, type Row } from "../../ui/Operations";
import { ProcurementForm } from "./ProcurementForm";
import { number, options } from "./procurement-model";
import { supplyKey } from "./queries";
import { Conditions } from "./ProcurementOrderComposer";
import { ReceiptEvidence } from "./ProcurementReceiptEvidence";

export function OrderDetail({
  identity,
  me,
  select,
}: {
  identity: string;
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "procurement", "order", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/orders/{identity}", {
          params: { path: { identity: identity } },
          signal,
        }),
      ).then(record),
  });
  const [receipt, setReceipt] = useState<string | null>(null);
  const data = query.data ?? {};
  return (
    <div className="stack p20-detail">
      <State query={query} />
      {query.data && (
        <>
          <p>
            <strong>{text(data.sku_name)}</strong> · {text(data.supplier_name)}{" "}
            · {text(data.stage)}
          </p>
          <p>{text(data.next, "")}</p>
          <Conditions data={record(data.conditions_basis)} />
          <p>{text(data.note, "")}</p>
          <OrderApprovals order={data} me={me} />
          <h3>{p20.copy062}</h3>
          {rows(data.receipts).map((r) => (
            <Card key={text(r.id)} title={text(r.lot)}>
              <DateValue value={r.on} /> {p20.copy063}
              <Value value={r.received} /> {p20.copy064}
              <Value value={r.defective} />
              <p>
                {p20.copy065}
                <DateValue value={r.expires_on} />
              </p>
              <Button onClick={() => setReceipt(text(r.id))}>
                {p20.copy066}
              </Button>
            </Card>
          ))}
          {!rows(data.receipts).length && (
            <p className="muted">{p20.copy067}</p>
          )}
          <h3>{p20.copy068}</h3>
          {rows(data.tasks).map((r) => (
            <Button
              key={text(r.id)}
              onClick={() =>
                select({ kind: "task", id: text(r.id), title: text(r.title) })
              }
            >
              {text(r.title)}
            </Button>
          ))}
          <p>
            {p20.copy069}
            <Value value={data.registered_stock} /> {p20.copy070}
          </p>
          {Object.keys(record(data.payment)).length > 0 && (
            <>
              <h3>{p20.copy071}</h3>
              <p>
                {p20.copy072}
                <Value value={record(data.payment).total} currency />
              </p>
              {record(data.payment).configured ? (
                <>
                  <p>
                    {p20.copy073}
                    <Value
                      value={record(record(data.payment).plan).paid}
                      currency
                    />
                  </p>
                  {rows(record(record(data.payment).plan).stages).map(
                    (stage) => (
                      <p key={text(stage.stage_id)}>
                        {text(stage.label)} · <DateValue value={stage.due_on} />{" "}
                        · <Value value={stage.amount} currency /> {p20.copy074}
                        <Value value={stage.paid} currency />
                      </p>
                    ),
                  )}
                </>
              ) : (
                <p className="muted">{p20.copy075}</p>
              )}
              <a href="/finance">{p20.copy379}</a>
            </>
          )}
          {me.permissions.includes("finance.read") && (
            <LotCostLinks receipts={rows(data.receipts)} />
          )}
          {receipt && (
            <ReceiptEvidence
              identity={receipt}
              me={me}
              done={() => setReceipt(null)}
            />
          )}
        </>
      )}
    </div>
  );
}

function LotCostLinks({ receipts }: { receipts: Row[] }) {
  const query = useQuery({
    queryKey: [...supplyKey, "lot-cost-links"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/lots", { signal })).then((response) =>
        record(response.data),
      ),
  });
  const selected = new Set(receipts.map((r) => text(r.id)));
  const items = rows(query.data?.items).filter((r) => selected.has(text(r.id)));
  return (
    <Card title={p20.copy076}>
      <State query={query} />
      {items.map((r) => (
        <p key={text(r.id)}>
          {p20.copy077}
          {text(r.lot)} {p20.copy380}
          <Value
            value={record(r.cost).unit}
            currency
            reason={p20.copy381}
          />{" "}
          {p20.copy079}
          {Boolean(record(r.cost).status) && (
            <> · {procurementStatus(record(r.cost).status)}</>
          )}
        </p>
      ))}
      {query.data && !items.length && <p className="muted">{p20.copy080}</p>}
      <a href="/finance?tab=costs">{p20.copy382}</a>
    </Card>
  );
}

function OrderApprovals({ order, me }: { order: Row; me: Me }) {
  const identity = text(order.id);
  const query = useQuery({
    queryKey: [...supplyKey, "approvals", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/orders/{identity}/approvals", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [ask, setAsk] = useState(false),
    [decision, setDecision] = useState<{
      approval: Row;
      action: string;
    } | null>(null);
  const data = query.data ?? {};
  return (
    <Card title={p20.copy082}>
      <State query={query} />
      {query.data && (
        <>
          {rows(data.items).map((r) => (
            <div key={text(r.id)} className="stack">
              <p>
                {text(r.title)} ·{" "}
                {procurementStatus(r.effective_status ?? r.status)}
              </p>
              {rows(r.decisions).map((d, i) => (
                <p key={i}>
                  {me.available_roles[text(d.role)] ?? text(d.role)} ·{" "}
                  {procurementStatus(d.decision)} · {text(d.comment, "")}
                </p>
              ))}
              {r.can_decide === true && (
                <div className="p20-actions">
                  <Button
                    onClick={() =>
                      setDecision({ approval: r, action: "approve" })
                    }
                  >
                    {p20.copy083}
                  </Button>
                  <Button
                    onClick={() =>
                      setDecision({ approval: r, action: "reject" })
                    }
                  >
                    {p20.copy084}
                  </Button>
                </div>
              )}
            </div>
          ))}
          {data.can_create === true && order.status === "draft" && (
            <Button onClick={() => setAsk(!ask)}>{p20.copy085}</Button>
          )}
          {ask && (
            <ProcurementForm
              fields={[
                {
                  key: "template_id",
                  label: p20.copy086,
                  options: options(data.templates),
                },
              ]}
              initial={{ template_id: text(rows(data.templates)[0]?.id, "") }}
              validate={(v) => (!v.template_id ? p20.copy087 : "")}
              submit={(v) =>
                result(
                  api.POST(
                    "/v3/supply/procurement/orders/{identity}/approvals",
                    {
                      params: { path: { identity } },
                      body: {
                        title: procurementText.approvalTitle(
                          text(order.sku_name),
                        ),
                        description: "",
                        template_id: v.template_id,
                        object_type: "purchase_order",
                        object_id: identity,
                        object_version: number(order.version),
                      },
                    },
                  ),
                )
              }
              done={() => setAsk(false)}
              label={p20.copy088}
            />
          )}
          {decision && (
            <ProcurementForm
              key={`${text(decision.approval.id)}:${decision.action}`}
              fields={[
                {
                  key: "role",
                  label: p20.copy089,
                  options: Array.isArray(decision.approval.pending_roles)
                    ? decision.approval.pending_roles
                        .filter((role) => effectiveRoles(me).includes(String(role)))
                        .map((role) => ({
                          value: String(role),
                          label:
                            me.available_roles[String(role)] ?? String(role),
                        }))
                    : [],
                },
                {
                  key: "comment",
                  label: p20.copy090,
                  type: "textarea",
                  required: decision.action === "reject",
                },
              ]}
              initial={{
                role: text(
                  Array.isArray(decision.approval.pending_roles)
                    ? decision.approval.pending_roles.find((role) =>
                        effectiveRoles(me).includes(String(role)),
                      )
                    : "",
                  "",
                ),
                comment: "",
              }}
              submit={(v) =>
                result(
                  api.POST(
                    "/v3/supply/procurement/approvals/{identity}/decision",
                    {
                      params: {
                        path: { identity: text(decision.approval.id) },
                      },
                      body: {
                        version: number(decision.approval.version),
                        decision: decision.action,
                        comment: v.comment,
                        role: v.role,
                      },
                    },
                  ),
                )
              }
              done={() => setDecision(null)}
            />
          )}
        </>
      )}
    </Card>
  );
}
