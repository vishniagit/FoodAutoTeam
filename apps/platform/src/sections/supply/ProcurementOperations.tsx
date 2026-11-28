import { fieldHelp } from "../../help/field-copy";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { TableRows } from "../../ui/TableRows";
import { flushTablePreferences } from "../../ui/table-preferences";
import { p20 } from "../../i18n/p20";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { SectionActions } from "../../ui/FilterBar";
import PeriodPicker from "../../ui/PeriodPicker";
import {
  DateValue,
  Failure,
  State,
  Value,
  numeric,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { Fields, ProcurementForm, type Field } from "./ProcurementForm";
import {
  binding,
  number,
  options,
  procurementTabs,
  saveBase64,
  today,
  type Draft,
  type ProcurementTab,
} from "./procurement-model";
import { supplyKey } from "./queries";
import { procurementStatus } from "../../i18n/procurement";
const historyAction = (value: unknown) =>
  (
    ({
      create: p20.copy211,
      revise: p20.copy212,
      sent: p20.copy213,
      accepted: p20.copy214,
      cancel: p20.copy215,
      conditions: p20.copy216,
      primary_replaced: p20.copy217,
    }) as Record<string, string>
  )[text(value)] ?? procurementStatus(value);
type Tab = Exclude<ProcurementTab, "orders" | "suppliers">;
const load = async (
  tab: Tab,
  cursor: string | undefined,
  signal: AbortSignal,
) => {
  const init = { params: { query: { limit: 50, cursor } }, signal };
  if (tab === "shipments")
    return record(
      await result(api.GET("/v3/supply/procurement/shipment-plans", init)),
    );
  if (tab === "conditions")
    return record(
      await result(api.GET("/v3/supply/procurement/conditions", init)),
    );
  if (tab === "parameters")
    return record(
      await result(api.GET("/v3/supply/procurement/parameters", { signal })),
    );
  if (tab === "risks")
    return record(
      await result(api.GET("/v3/supply/procurement/risks/orders", init)),
    );
  if (tab === "quarantine")
    return {
      items: await result(
        api.GET("/v3/supply/procurement/inventory/quarantine", { signal }),
      ),
      disposals: await result(
        api.GET("/v3/supply/procurement/inventory/disposals", { signal }),
      ),
    };
  return {
    items: await result(
      api.GET("/v3/supply/procurement/inventory/issues", { signal }),
    ),
  };
};
export default function ProcurementOperations({
  tab,
  search,
}: {
  tab: Tab;
  search: string;
}) {
  const client = useQueryClient();
  const [cursor, setCursor] = useState<string | undefined>(undefined),
    [ask, setAsk] = useState<{ action: string; row: Row } | null>(null),
    [error, setError] = useState<unknown>(null);
  const query = useQuery({
    queryKey: [...supplyKey, "operations", tab, cursor],
    queryFn: ({ signal }) => load(tab, cursor, signal),
  });
  const capability = useQuery({
    queryKey: [...supplyKey, "capabilities"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/procurement/capabilities", { signal })).then(
        record,
      ),
    staleTime: 30_000,
  });
  const data = record(query.data),
    can = capability.data ?? {},
    skus = rows(can.skus),
    suppliers = rows(can.suppliers);
  const items = rows(data.items)
    .map((r): Row => ({
      ...r,
      sku_name: r.sku_name ?? skus.find((s) => s.id === r.sku_id)?.name,
      supplier_name:
        r.supplier_name ?? suppliers.find((s) => s.id === r.supplier_id)?.name,
    }))
    .filter((r) =>
      Object.values(r).some(
        (v) =>
          typeof v === "string" &&
          v.toLocaleLowerCase("ru").includes(search.toLocaleLowerCase("ru")),
      ),
    );
  const createAllowed =
    tab === "shipments"
      ? can.shipment_write
      : tab === "conditions"
        ? can.conditions_write
        : tab === "issues"
          ? can.inventory_write
          : false;
  async function exportPlans() {
    try {
      setError(null);
      await flushTablePreferences(client);
      saveBase64(
        await result(
          api.POST("/v3/supply/procurement/shipment-plans/export", {
            params: { query: { view: "table" } },
            body: { ids: items.map((r) => text(r.id)) },
          }),
        ),
      );
    } catch (e) {
      setError(e);
    }
  }
  return (
    <ScreenLayout
      page={`supply:${tab}`}
      className="stack dashboard-gap"
      data-p20-tab={tab}
    >
      <State query={query} />
      <State query={capability} />
      {query.data && capability.data && (
        <>
          <SectionActions>
          <Toolbar>
            {createAllowed === true && (
              <Button
                variant="primary"
                onClick={() => setAsk({ action: "create", row: {} })}
              >
                {
                  {
                    shipments: p20.copy218,
                    conditions: p20.copy219,
                    issues: p20.copy220,
                  }[tab as "shipments" | "conditions" | "issues"]
                }
              </Button>
            )}
            {tab === "shipments" && (
              <Button
                disabled={!items.length}
                onClick={() => void exportPlans()}
              >
                {p20.copy221}
              </Button>
            )}
            <Button onClick={() => void query.refetch()}>{p20.copy036}</Button>
          </Toolbar>
          </SectionActions>
          {can.options_truncated === true && (
            <p className="muted">{p20.copy222}</p>
          )}
          <Failure error={error} />
          {
            <ScreenBlock
              id="details"
              title={blockTitle(procurementTabs[tab], layoutCopy.details)}
            >
              <Card title={procurementTabs[tab]}>
              <div className="p20-table">
                <TableRows
                    emptyState={
                      <EmptyState
                        title={p20.copy249}
              reason={search ? p20.copy126 : p20.copy250}
                      />
                    }
                    tableId={`supply.procurement.${tab}`} caption={procurementTabs[tab]}
                    headings={
                      <>
                        <tr>
                      {[
                        p20.copy223,
                        p20.copy224,
                        p20.copy225,
                        p20.copy040,
                        p20.copy043,
                      ].map((label) => (
                        <th key={label} scope="col">
                          {label}
                        </th>
                      ))}
                    </tr>
                      </>
                    }
                  >
                    {items.map((r, i) => (
                      <tr key={text(r.id ?? r.sku_id, String(i))}>
                        <td>
                          <strong title={text(r.sku_name ?? r.name)}>
                            {text(r.sku_name ?? r.name)}
                          </strong>
                          <small>{text(r.sku_code ?? r.code, "")}</small>
                          {Boolean(r.lot) && <div>{text(r.lot)}</div>}
                        </td>
                        <td>
                          {tab === "conditions" ? (
                            <>
                              {text(r.supplier_name)} ·{" "}
                              {r.assignment === "primary"
                                ? p20.copy226
                                : r.assignment === "reserve"
                                  ? p20.copy227
                                  : p20.copy228}{" "}
                              ·{" "}
                              {r.state === "active" ? p20.copy229 : p20.copy230}
                            </>
                          ) : tab === "shipments" ? (
                            <>
                              {text(r.channel)} ·{" "}
                              {r.cancelled
                                ? p20.copy231
                                : r.accepted_final
                                  ? p20.copy232
                                  : number(r.sent_units) > 0
                                    ? p20.copy004
                                    : p20.copy233}
                            </>
                          ) : tab === "quarantine" ? (
                            <Badge
                              tone={
                                r.quarantined || r.expired
                                  ? "warning"
                                  : "success"
                              }
                            >
                              {r.expired
                                ? p20.copy234
                                : r.quarantined
                                  ? p20.copy235
                                  : p20.copy236}
                            </Badge>
                          ) : tab === "parameters" ? (
                            <>
                              {text(r.supplier_name, p20.copy237)} {p20.copy238}
                              <Value value={r.moq} /> {p20.copy239}
                              <Value value={r.pack_units} />
                            </>
                          ) : (
                            text(
                              r.supplier_name ??
                                r.purpose ??
                                r.reference ??
                                r.status,
                            )
                          )}
                        </td>
                        <td>
                          {tab === "shipments" ? (
                            <span className="p20-shipment-amount">
                              {p20.copy240}
                              <Value value={r.planned_units} />
                              <small>
                                {p20.copy241}
                                <Value value={r.sent_units} /> {p20.copy063}
                                <Value value={r.accepted_units} />
                              </small>
                            </span>
                          ) : (
                            <Value
                              value={
                                r.remaining ??
                                r.remaining_units ??
                                r.quantity ??
                                r.moq
                              }
                            />
                          )}
                        </td>
                        <td>
                          <DateValue
                            value={
                              r.planned_on ??
                              r.effective_on ??
                              r.expected_on ??
                              r.expires_on ??
                              r.created_at
                            }
                          />
                        </td>
                        <td>
                          <div className="p20-actions">
                            {tab === "shipments" && (
                              <Button
                                onClick={() =>
                                  setAsk({ action: "detail", row: r })
                                }
                              >
                                {p20.copy242}
                              </Button>
                            )}
                            {tab === "conditions" && (
                              <Button
                                onClick={() =>
                                  setAsk({ action: "edit", row: r })
                                }
                              >
                                {p20.copy243}
                              </Button>
                            )}
                            {tab === "parameters" &&
                              can.parameters_write === true && (
                                <Button
                                  onClick={() =>
                                    setAsk({ action: "edit", row: r })
                                  }
                                >
                                  {p20.copy137}
                                </Button>
                              )}
                            {tab === "risks" && (
                              <Button
                                onClick={() =>
                                  setAsk({ action: "preview", row: r })
                                }
                              >
                                {p20.copy244}
                              </Button>
                            )}
                            {tab === "quarantine" &&
                              can.inventory_write === true && (
                                <>
                                  <Button
                                    disabled={
                                      r.expired === true &&
                                      r.quarantined === true
                                    }
                                    onClick={() =>
                                      setAsk({ action: "quarantine", row: r })
                                    }
                                  >
                                    {r.quarantined ? p20.copy245 : p20.copy246}
                                  </Button>
                                  {(r.quarantined || r.expired) &&
                                    number(r.remaining) > 0 && (
                                      <Button
                                        onClick={() =>
                                          setAsk({ action: "dispose", row: r })
                                        }
                                      >
                                        {p20.copy247}
                                      </Button>
                                    )}
                                </>
                              )}
                            {tab === "issues" && (
                              <Button
                                onClick={() =>
                                  setAsk({ action: "issue-detail", row: r })
                                }
                              >
                                {p20.copy248}
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </TableRows>
              </div>
              </Card>
            </ScreenBlock>
          }
          {Boolean(data.next_cursor || cursor) && (
            <Toolbar>
              {cursor && (
                <Button onClick={() => setCursor(undefined)}>
                  {p20.copy251}
                </Button>
              )}
              {Boolean(data.next_cursor) && (
                <Button onClick={() => setCursor(text(data.next_cursor))}>
                  {p20.copy252}
                </Button>
              )}
            </Toolbar>
          )}
          {tab === "quarantine" && (
            <>
              <h3>{p20.copy253}</h3>
              {rows(data.disposals).map((r) => (
                <ScreenBlock
                  id={`details-1-${String(text(r.id)).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
                  key={text(r.id)}
                  title={blockTitle(text(r.reference), layoutCopy.details)}
                >
                  <Card key={text(r.id)} title={text(r.reference)}>
                  <p>
                    <Value value={r.quantity} /> {p20.copy020}
                    {procurementStatus(r.status)} · {text(r.reason)}
                  </p>
                  {can.disposal_approve === true &&
                    !["executed", "rejected"].includes(text(r.status)) && (
                      <div className="p20-actions">
                        {(r.status === "pending"
                          ? ["approve", "reject"]
                          : ["execute", "reject"]
                        ).map((action) => (
                          <Button
                            key={action}
                            onClick={() => setAsk({ action, row: r })}
                          >
                            {
                              {
                                approve: p20.copy003,
                                reject: p20.copy084,
                                execute: p20.copy254,
                              }[action]
                            }
                          </Button>
                        ))}
                      </div>
                    )}
                </Card>
                </ScreenBlock>
              ))}
              {!rows(data.disposals).length && (
                <p className="muted">{p20.copy255}</p>
              )}
            </>
          )}
        </>
      )}
      <Dialog
        open={!!ask}
        onOpenChange={(open) => {
          if (!open) setAsk(null);
        }}
        title={procurementTabs[tab]}
        description={tab === "shipments" ? p20.copy256 : p20.copy257}
      >
        {ask && (
          <Operation
            key={`${tab}:${ask.action}:${text(ask.row.id ?? ask.row.sku_id, "new")}`}
            tab={tab}
            action={ask.action}
            row={ask.row}
            can={can}
            done={() => setAsk(null)}
          />
        )}
      </Dialog>
    </ScreenLayout>
  );
}
function Operation({
  tab,
  action,
  row,
  can,
  done,
}: {
  tab: Tab;
  action: string;
  row: Row;
  can: Row;
  done: () => void;
}) {
  if (tab === "shipments")
    return action === "create" ? (
      <ShipmentForm can={can} done={done} />
    ) : (
      <ShipmentDetail identity={text(row.id)} can={can} done={done} />
    );
  if (tab === "conditions")
    return <ConditionForm row={row} can={can} done={done} />;
  if (tab === "parameters")
    return <ParameterForm row={row} can={can} done={done} />;
  if (tab === "risks") return <RiskForm row={row} can={can} done={done} />;
  if (tab === "issues")
    return action === "create" ? (
      <IssueForm can={can} done={done} />
    ) : (
      <>
        <p>
          {text(row.reference)} · {text(row.purpose)}
        </p>
        <Value value={row.quantity} /> {p20.copy070}
        <pre className="p20-prose">
          {rows(row.allocations)
            .map(
              (r) => `${text(r.lot ?? r.receipt_id)} · ${text(r.quantity)}${p20.copy070}`,
            )
            .join("\n")}
        </pre>
      </>
    );
  if (action === "quarantine")
    return (
      <ProcurementForm
        initial={{ reason: "" }}
        fields={[
          {
            key: "reason",
            label: p20.copy162,
            type: "textarea",
            required: true,
          },
        ]}
        submit={(v) =>
          result(
            api.PUT(
              "/v3/supply/procurement/inventory/lots/{receipt_id}/quarantine",
              {
                params: { path: { receipt_id: text(row.id) } },
                body: {
                  version: number(row.version),
                  active: !row.quarantined,
                  reason: v.reason,
                },
              },
            ),
          )
        }
        done={done}
      />
    );
  if (action === "dispose")
    return (
      <ProcurementForm
        initial={{
          reference: "",
          quantity: text(row.remaining),
          reason: "",
          disposition: "destruction",
        }}
        fields={[
          { key: "reference", label: p20.copy258 },
          {
            key: "quantity",
            label: p20.copy015,
            type: "number",
            min: 1,
            max: number(row.remaining),
          },
          {
            key: "reason",
            label: p20.copy259,
            type: "textarea",
            required: true,
          },
          {
            key: "disposition",
            label: p20.copy260,
            options: [
              { value: "destruction", label: p20.copy261 },
              { value: "supplier_return", label: p20.copy262 },
              { value: "other", label: p20.copy263 },
            ],
          },
        ]}
        submit={(v) =>
          result(
            api.POST("/v3/supply/procurement/inventory/disposals", {
              body: {
                reference: v.reference,
                quantity: Number(v.quantity),
                receipt_id: text(row.id),
                receipt_version: number(row.version),
                reason: v.reason,
                disposition: v.disposition as
                  "destruction" | "supplier_return" | "other",
              },
            }),
          )
        }
        done={done}
        label={p20.copy264}
      />
    );
  return (
    <ProcurementForm
      initial={{ reason: "", execution_reference: "" }}
      fields={[
        { key: "reason", label: p20.copy265, type: "textarea", required: true },
        ...(action === "execute"
          ? [{ key: "execution_reference", label: p20.copy266 }]
          : []),
      ]}
      submit={(v) =>
        result(
          api.PATCH(
            "/v3/supply/procurement/inventory/disposals/{disposal_id}",
            {
              params: { path: { disposal_id: text(row.id) } },
              body: {
                version: number(row.version),
                action: action as "approve" | "reject" | "execute",
                reason: v.reason,
                execution_reference: v.execution_reference,
              },
            },
          ),
        )
      }
      done={done}
    />
  );
}
const grounds: Field[] = [
  { key: "source_ref", label: p20.copy267 },
  { key: "source_note", label: p20.copy268, type: "textarea", required: true },
];
export function ShipmentForm({
  can,
  plan = {},
  done,
  preview = false,
}: {
  can: Row;
  plan?: Row;
  done: () => void;
  preview?: boolean;
}) {
  const skuOptions = options(can.skus).filter(
    (option) => !(plan.id || preview && plan.sku_id) || option.value === plan.sku_id,
  );
  const fields: Field[] = [
    { key: "sku_id", label: p20.copy024, options: skuOptions },
    {
      key: "channel",
      label: p20.copy269,
      options: [
        { value: "WB", label: "WB" },
        { value: "Ozon", label: "Ozon" },
      ],
    },
    { key: "account_label", label: p20.copy270 },
    { key: "origin_label", label: p20.copy271 },
    { key: "destination_label", label: p20.copy272 },
    { key: "planned_on", label: p20.copy273, type: "date" },
    {
      key: "planned_units",
      label: p20.copy015,
      type: "number",
      min: Math.max(1, number(plan.sent_units)),
      help: "План резервирует годные единицы своего склада. Укажите общий объём поставки, включая уже отправленное по этому плану.",
    },
    { key: "declared_slot", label: p20.copy274, required: false },
    ...grounds,
  ];
  if (!skuOptions.length)
    return <EmptyState title={p20.copy275} reason={p20.copy276} />;
  return (
    <ProcurementForm
      fields={fields}
      initial={{
        sku_id: text(plan.sku_id, skuOptions[0]?.value),
        channel: text(plan.channel, "WB"),
        account_label: text(plan.account_label, ""),
        origin_label: text(plan.origin_label, ""),
        destination_label: text(plan.destination_label, ""),
        planned_on: text(plan.planned_on, today()),
        planned_units: text(plan.planned_units, ""),
        declared_slot: text(plan.declared_slot, ""),
        source_ref: text(plan.source_ref, ""),
        source_note: text(plan.source_note, ""),
      }}
      preview={preview}
      submit={(v, key) => {
        const body = {
          sku_id: v.sku_id,
          sku_version: number(
            rows(can.skus).find((r) => r.id === v.sku_id)?.version,
          ),
          channel: v.channel as "WB" | "Ozon",
          account_label: v.account_label.trim(),
          origin_label: v.origin_label.trim(),
          destination_label: v.destination_label.trim(),
          planned_on: v.planned_on,
          planned_units: Number(v.planned_units),
          declared_slot: v.declared_slot.trim() || null,
          source_ref: v.source_ref.trim(),
          source_note: v.source_note.trim(),
          idempotency_key: key,
        };
        return plan.id
          ? result(
              api.PUT("/v3/supply/procurement/shipment-plans/{identity}", {
                params: { path: { identity: text(plan.id) } },
                body: { ...body, version: number(plan.version) },
              }),
            )
          : result(api.POST("/v3/supply/procurement/shipment-plans", { body }));
      }}
      done={done}
      label={plan.id ? p20.copy277 : p20.copy278}
    />
  );
}
function ShipmentDetail({
  identity,
  can,
  done,
}: {
  identity: string;
  can: Row;
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "shipment", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/shipment-plans/{identity}", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const history = useQuery({
    queryKey: [...supplyKey, "shipment-history", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/shipment-plans/{identity}/history", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [action, setAction] = useState("");
  const data = query.data ?? {},
    plan = record(data.plan);
  return (
    <div className="stack p20-detail">
      <State query={query} />
      {query.data && (
        <>
          <p>
            <strong>{text(record(data.sku).name)}</strong> ·{" "}
            {text(plan.channel)} · {text(plan.origin_label)} →{" "}
            {text(plan.destination_label)}
          </p>
          <p>
            {p20.copy279}
            <Value value={plan.planned_units} /> {p20.copy280}
            <Value value={plan.sent_units} /> {p20.copy281}
            <Value value={plan.accepted_units} />
          </p>
          <p>
            <DateValue value={plan.planned_on} /> ·{" "}
            {text(plan.declared_slot, p20.copy282)}
          </p>
          {can.shipment_write === true &&
            !plan.cancelled &&
            !plan.accepted_final && (
              <div className="p20-actions">
                {number(plan.sent_units) === 0 && (
                  <>
                    <Button onClick={() => setAction("revise")}>
                      {p20.copy283}
                    </Button>
                    <Button onClick={() => setAction("cancel")}>
                      {p20.copy007}
                    </Button>
                  </>
                )}
                {number(plan.sent_units) < number(plan.planned_units) && (
                  <Button onClick={() => setAction("sent")}>
                    {p20.copy284}
                  </Button>
                )}
                {number(plan.sent_units) > number(plan.accepted_units) && (
                  <Button onClick={() => setAction("accepted")}>
                    {p20.copy285}
                  </Button>
                )}
              </div>
            )}
          {action === "revise" ? (
            <ShipmentForm can={can} plan={plan} done={done} />
          ) : (
            action && (
              <ProcurementForm
                key={action}
                fields={[
                  ...(action !== "cancel"
                    ? [
                        {
                          key: "units",
                          label: p20.copy286,
                          type: "number" as const,
                          min: 0,
                          max:
                            action === "sent"
                              ? number(plan.planned_units) -
                                number(plan.sent_units)
                              : number(plan.sent_units) -
                                number(plan.accepted_units),
                        },
                        {
                          key: "observed_on",
                          label: p20.copy287,
                          type: "date" as const,
                        },
                      ]
                    : []),
                  ...(action === "accepted"
                    ? [
                        {
                          key: "accepted_final",
                          label: p20.copy232,
                          type: "checkbox" as const,
                        },
                        {
                          key: "acknowledge_historical_basis",
                          label: p20.copy288,
                          type: "checkbox" as const,
                        },
                      ]
                    : []),
                  ...grounds,
                ]}
                initial={{
                  units: String(
                    action === "sent"
                      ? number(plan.planned_units) - number(plan.sent_units)
                      : number(plan.sent_units) - number(plan.accepted_units),
                  ),
                  observed_on: today(),
                  accepted_final: "false",
                  acknowledge_historical_basis: "false",
                  source_ref: "",
                  source_note: "",
                }}
                submit={(v, key) => {
                  const common = {
                      version: number(plan.version),
                      sku_version: number(record(data.sku).version),
                      source_ref: v.source_ref.trim(),
                      source_note: v.source_note.trim(),
                      idempotency_key: key,
                    },
                    body = {
                      ...common,
                      units: Number(v.units),
                      observed_on: v.observed_on,
                      accepted_final: v.accepted_final === "true",
                      acknowledge_historical_basis:
                        v.acknowledge_historical_basis === "true",
                    };
                  if (action === "cancel")
                    return result(
                      api.POST(
                        "/v3/supply/procurement/shipment-plans/{identity}/cancel",
                        { params: { path: { identity } }, body: common },
                      ),
                    );
                  return action === "sent"
                    ? result(
                        api.POST(
                          "/v3/supply/procurement/shipment-plans/{identity}/sent",
                          { params: { path: { identity } }, body },
                        ),
                      )
                    : result(
                        api.POST(
                          "/v3/supply/procurement/shipment-plans/{identity}/accepted",
                          { params: { path: { identity } }, body },
                        ),
                      );
                }}
                done={done}
              />
            )
          )}
          <h3>{p20.copy289}</h3>
          <State query={history} />
          {rows(history.data?.items).map((r) => (
            <p key={text(r.id)}>
              {historyAction(r.action)} · <DateValue value={r.created_at} />
            </p>
          ))}
        </>
      )}
    </div>
  );
}
function ParameterForm({
  row,
  can,
  done,
}: {
  row: Row;
  can: Row;
  done: () => void;
}) {
  const names = {
    unit_price: p20.copy016,
    production_days: p20.copy290,
    delivery_days: p20.copy291,
    moq: p20.copy029,
    pack_units: p20.copy030,
    shelf_life_days: p20.copy292,
    safety_days: p20.copy293,
  };
  return (
    <ProcurementForm
      fields={[
        {
          key: "supplier_id",
          label: p20.copy014,
          options: [
            { value: "none", label: p20.copy294 },
            ...options(can.suppliers),
          ],
        },
        ...Object.entries(names).map(([key, label]): Field => ({
          key,
          label,
          type: "number",
          required: false,
          min:
            key === "unit_price"
              ? 0.000001
              : ["moq", "pack_units", "shelf_life_days"].includes(key)
                ? 1
                : 0,
          step: key === "unit_price" ? "0.000001" : "1",
        })),
        { key: "effective_on", label: p20.copy295, type: "date" },
        {
          key: "source_ref",
          label: p20.copy296,
          type: "textarea",
          required: true,
        },
      ]}
      initial={{
        supplier_id: text(row.supplier_id, "none"),
        effective_on: text(row.effective_on, today()),
        source_ref: text(row.source_ref, ""),
        ...Object.fromEntries(
          Object.keys(names).map((key) => [key, text(row[key], "")]),
        ),
      }}
      submit={(v) =>
        result(
          api.POST("/v3/supply/procurement/parameters/batch", {
            body: {
              items: [
                {
                  sku_id: text(row.sku_id),
                  version: number(row.version),
                  supplier_id: v.supplier_id === "none" ? null : v.supplier_id,
                  unit_price: v.unit_price || null,
                  production_days: numeric(v.production_days),
                  delivery_days: numeric(v.delivery_days),
                  moq: numeric(v.moq),
                  pack_units: numeric(v.pack_units),
                  shelf_life_days: numeric(v.shelf_life_days),
                  safety_days: numeric(v.safety_days),
                  effective_on: v.effective_on,
                  source_ref: v.source_ref,
                },
              ],
            },
          }),
        )
      }
      done={done}
    />
  );
}
function ConditionForm({
  row,
  can,
  done,
}: {
  row: Row;
  can: Row;
  done: () => void;
}) {
  const [pair, setPair] = useState({
    sku_id: text(row.sku_id, text(rows(can.skus)[0]?.id, "")),
    supplier_id: text(row.supplier_id, text(rows(can.suppliers)[0]?.id, "")),
  });
  const [reference, setReference] = useState({
    kind: text(row.reference_kind, "none"),
    identity: text(row.reference_id, ""),
  });
  const query = useQuery({
    queryKey: [...supplyKey, "condition-pair", pair.sku_id, pair.supplier_id],
    enabled: !!pair.sku_id && !!pair.supplier_id,
    queryFn: ({ signal }) =>
      result(
        api.GET(
          "/v3/supply/procurement/conditions/pair/{sku_id}/{supplier_id}",
          { params: { path: pair }, signal },
        ),
      ).then(record),
  });
  const primary = useQuery({
    queryKey: [...supplyKey, "condition-primary", pair.sku_id],
    enabled: !!pair.sku_id,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/conditions", {
          params: {
            query: {
              sku_id: pair.sku_id,
              assignment: "primary",
              state: "active",
              limit: 100,
            },
          },
          signal,
        }),
      ).then(record),
  });
  const proof = useMutation({
    mutationFn: () =>
      result(
        api.GET(
          "/v3/supply/procurement/conditions/reference/{kind}/{identity}",
          {
            params: {
              path: {
                kind: reference.kind as "contract" | "quote",
                identity: reference.identity.trim(),
              },
              query: pair,
            },
          },
        ),
      ).then(record),
  });
  const data = query.data ?? {},
    current = binding(data),
    previous = rows(primary.data?.items).find((item) => item.id !== current.id);
  const resetProof = proof.reset;
  useEffect(() => {
    setReference({
      kind: text(current.reference_kind, "none"),
      identity: text(current.reference_id, ""),
    });
    resetProof();
  }, [
    current.id,
    current.version,
    current.reference_kind,
    current.reference_id,
    resetProof,
  ]);
  if (!pair.sku_id || !pair.supplier_id)
    return <EmptyState title={p20.copy249} reason={p20.copy297} />;
  return (
    <div className="stack p20-form">
      <Fields
        fields={[
          { key: "sku_id", label: p20.copy024, options: options(can.skus) },
          {
            key: "supplier_id",
            label: p20.copy014,
            options: options(can.suppliers),
          },
        ]}
        value={pair}
        set={(next) => {
          setPair({ sku_id: next.sku_id, supplier_id: next.supplier_id });
          setReference({ kind: "none", identity: "" });
          proof.reset();
        }}
      />
      <State query={query} />
      <State query={primary} />
      {query.data && data.may_write === true && (
        <>
          <Fields
            fields={[
              {
                key: "kind",
                label: p20.copy298,
                options: [
                  { value: "none", label: p20.copy299 },
                  { value: "contract", label: p20.copy118 },
                  { value: "quote", label: p20.copy300 },
                ],
              },
              ...(reference.kind !== "none"
                ? [{ key: "identity", label: p20.copy301 }]
                : []),
            ]}
            value={reference}
            set={(next) => {
              setReference({ kind: next.kind, identity: next.identity });
              proof.reset();
            }}
          />
          {reference.kind !== "none" && (
            <>
              <Button
                disabled={!reference.identity.trim() || proof.isPending}
                onClick={() => proof.mutate()}
              >
                {p20.copy302}
              </Button>
              <Failure error={proof.error} />
              {proof.data && <p role="status">{p20.copy303}</p>}
            </>
          )}
          {previous && (
            <p>
              {p20.copy304}
              {text(previous.supplier_name)}
              {p20.copy305}
            </p>
          )}
          <ProcurementForm
            key={`${pair.sku_id}:${pair.supplier_id}:${text(current.version, "0")}`}
            initial={{
              assignment: text(current.assignment, "unassigned"),
              state: text(current.state, "active"),
              lead_days: text(current.lead_days, ""),
              moq: text(current.moq, ""),
              pack_units: text(current.pack_units, ""),
              conditions: text(current.conditions, ""),
              source_ref: "",
              effective_on: today(),
              replace_primary: "false",
            }}
            fields={[
              {
                key: "assignment",
                label: p20.copy306,
                options: [
                  { value: "unassigned", label: p20.copy228 },
                  { value: "primary", label: p20.copy226 },
                  { value: "reserve", label: p20.copy227 },
                ],
              },
              {
                key: "state",
                label: p20.copy307,
                options: [
                  { value: "active", label: p20.copy229 },
                  { value: "suspended", label: p20.copy230 },
                ],
              },
              {
                key: "lead_days",
                label: p20.copy028,
                help: fieldHelp.supplierLead,
                type: "number",
                min: 0,
                required: false,
              },
              {
                key: "moq",
                label: p20.copy029,
                help: fieldHelp.supplierMinimum,
                type: "number",
                min: 1,
                required: false,
              },
              {
                key: "pack_units",
                label: p20.copy030,
                help: fieldHelp.supplierPack,
                type: "number",
                min: 1,
                required: false,
              },
              { key: "conditions", label: p20.copy308, type: "textarea" },
              { key: "source_ref", label: p20.copy267 },
              { key: "effective_on", label: p20.copy295, type: "date" },
              ...(previous
                ? [
                    {
                      key: "replace_primary",
                      label: p20.copy309,
                      type: "checkbox" as const,
                    },
                  ]
                : []),
            ]}
            validate={(value) =>
              primary.isPending || primary.error
                ? p20.copy310
                : reference.kind !== "none" && !proof.data
                  ? p20.copy311
                  : value.assignment === "primary" &&
                      value.state === "active" &&
                      previous &&
                      value.replace_primary !== "true"
                    ? p20.copy312
                    : ""
            }
            submit={(v, key) =>
              result(
                api.PUT(
                  "/v3/supply/procurement/conditions/pair/{sku_id}/{supplier_id}",
                  {
                    params: { path: pair },
                    body: {
                      version: number(current.version),
                      sku_version: number(record(data.sku).version),
                      supplier_version: number(record(data.supplier).version),
                      assignment: v.assignment as
                        "primary" | "reserve" | "unassigned",
                      state: v.state as "active" | "suspended",
                      lead_days: numeric(v.lead_days),
                      moq: numeric(v.moq),
                      pack_units: numeric(v.pack_units),
                      conditions: v.conditions.trim(),
                      source_ref: v.source_ref.trim(),
                      effective_on: v.effective_on,
                      idempotency_key: key,
                      ...(v.assignment === "primary" &&
                      v.state === "active" &&
                      previous &&
                      v.replace_primary === "true"
                        ? {
                            replace_primary: {
                              binding_id: text(previous.id),
                              version: number(previous.version),
                            },
                          }
                        : {}),
                      ...(reference.kind !== "none" && proof.data
                        ? {
                            reference_kind: reference.kind as
                              "contract" | "quote",
                            reference_id: reference.identity.trim(),
                            reference_hash: text(proof.data.source_hash),
                            reference_version:
                              reference.kind === "contract"
                                ? number(proof.data.version)
                                : undefined,
                          }
                        : {}),
                    },
                  },
                ),
              )
            }
            done={done}
          />
        </>
      )}
      {Boolean(current.id) && <ConditionHistory identity={text(current.id)} />}
      {query.data && data.may_write !== true && (
        <dl className="p20-facts">
          <dt>{p20.copy308}</dt>
          <dd>{text(current.conditions)}</dd>
          <dt>{p20.copy028}</dt>
          <dd>
            <Value value={current.lead_days} />
          </dd>
          <dt>{p20.copy029}</dt>
          <dd>
            <Value value={current.moq} />
          </dd>
          <dt>{p20.copy030}</dt>
          <dd>
            <Value value={current.pack_units} />
          </dd>
        </dl>
      )}
    </div>
  );
}
function ConditionHistory({ identity }: { identity: string }) {
  const query = useQuery({
    queryKey: [...supplyKey, "condition-history", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET(
          "/v3/supply/procurement/conditions/bindings/{identity}/history",
          { params: { path: { identity } }, signal },
        ),
      ).then(record),
  });
  return (
    <details>
      <summary>{p20.copy313}</summary>
      <State query={query} />
      {rows(query.data?.items).map((r) => (
        <p key={text(r.id)}>
          {historyAction(r.action)} · <DateValue value={r.created_at} />
        </p>
      ))}
    </details>
  );
}
const riskStates: Record<string, string> = {
  insufficient_data: p20.copy314,
  shortage_risk: p20.copy315,
  no_shortage_in_horizon: p20.copy316,
};
const riskReasons: Record<string, string> = {
  incoming_source_limit_exceeded: p20.copy317,
  receipt_source_limit_exceeded: p20.copy318,
  forecast_demand_limit_exceeded: p20.copy319,
  unsupported_source_date: p20.copy320,
  unsupported_available_stock_quantity: p20.copy321,
  unsupported_incoming_quantity: p20.copy322,
  unsupported_target_quantity: p20.copy323,
  target_order_not_confirmed: p20.copy324,
  target_order_no_remaining_units: p20.copy325,
  invalid_aggregate_demand_source: p20.copy326,
  source_row_limit_exceeded: p20.copy327,
  source_bytes_limit_exceeded: p20.copy328,
  invalid_source_values: p20.copy329,
  unknown_available_stock: p20.copy330,
  stock_snapshot_date_mismatch: p20.copy331,
  inconsistent_registered_stock: p20.copy332,
  forecast_snapshot_date_mismatch: p20.copy333,
  stale_forecast_source: p20.copy334,
  unreliable_demand_basis: p20.copy335,
  original_arrival_before_projection: p20.copy336,
  delayed_arrival_outside_forecast_horizon: p20.copy337,
  missing_daily_demand: p20.copy338,
  unknown_daily_demand: p20.copy339,
  confirmed_incoming_before_projection: p20.copy340,
  forecast_not_current: p20.copy341,
  forecast_unreliable: p20.copy342,
  forecast_missing_dates: p20.copy343,
  forecast_unknown_demand: p20.copy344,
  stock_unknown: p20.copy345,
  stock_not_current: p20.copy346,
  stock_inconsistent: p20.copy347,
  incoming_limit_exceeded: p20.copy348,
  no_saved_daily_forecast: p20.copy349,
};
function RiskView({ data }: { data: Row }) {
  const value = record(data.result);
  return (
    <section aria-label={p20.copy350}>
      <h3>{riskStates[text(value.state ?? data.state)] ?? p20.copy351}</h3>
      <p>
        {p20.copy352}
        <DateValue value={value.as_of} /> — <DateValue value={value.until} />
      </p>
      {Array.isArray(value.reasons) &&
        value.reasons.map((reason, index) => (
          <p key={index}>{riskReasons[text(reason)] ?? p20.copy353}</p>
        ))}
      <p>
        {p20.copy354}
        <Value value={value.additional_unmet_units} reason={p20.copy355} />{" "}
        {p20.copy070}
      </p>
      <p className="muted">{p20.copy356}</p>
      <RiskProjection title={p20.copy357} data={record(value.baseline)} />
      <RiskProjection title={p20.copy060} data={record(value.delayed)} />
    </section>
  );
}
function RiskProjection({ title, data }: { title: string; data: Row }) {
  return (
    <div>
      <h4>{title}</h4>
      {Object.keys(data).length ? (
        <dl className="p20-facts">
          <dt>{p20.copy358}</dt>
          <dd>
            {data.first_shortage_on ? (
              <DateValue value={data.first_shortage_on} />
            ) : (
              p20.copy359
            )}
          </dd>
          <dt>{p20.copy360}</dt>
          <dd>
            <Value value={data.shortage_days} />
          </dd>
          <dt>{p20.copy361}</dt>
          <dd>
            <Value value={data.total_unmet_units} />
          </dd>
        </dl>
      ) : (
        <p className="muted">{p20.copy362}</p>
      )}
    </div>
  );
}
function RiskForm({
  row,
  can,
  done,
}: {
  row: Row;
  can: Row;
  done: () => void;
}) {
  const [expected, setExpected] = useState(""),
    [horizon, setHorizon] = useState("84");
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/procurement/risks/{order_id}/preview", {
          params: { path: { order_id: text(row.id) } },
          body: {
            version: number(row.version),
            expected_on: expected,
            horizon_days: Number(horizon),
          },
        }),
      ).then(record),
  });
  const data = preview.data ?? {};
  const valid =
    expected > text(row.expected_on) &&
    Number.isInteger(Number(horizon)) &&
    Number(horizon) >= 1 &&
    Number(horizon) <= 84;
  return (
    <div className="stack p20-form">
      <p>
        {text(row.sku_name)} · {text(row.supplier_name)}
      </p>
      <p>
        {p20.copy363}
        <DateValue value={row.expected_on} />
      </p>
      <PeriodPicker
        mode="date"
        label={p20.copy364}
        value={expected}
        onChange={(value) => {
          setExpected(value);
          preview.reset();
        }}
        required
      />
      <Input
        label={p20.copy365}
        type="number"
        min={1}
        max={84}
        value={horizon}
        onChange={(e) => {
          setHorizon(e.target.value);
          preview.reset();
        }}
      />
      {expected && expected <= text(row.expected_on) && (
        <p role="status">{p20.copy366}</p>
      )}
      <Button
        disabled={!valid || preview.isPending}
        onClick={() => preview.mutate()}
      >
        {p20.copy367}
      </Button>
      <Failure error={preview.error} />
      {preview.data && (
        <>
          <RiskView data={data} />
          {can.risk_write === true && (
            <ProcurementForm
              fields={[]}
              initial={{}}
              submit={() =>
                result(
                  api.POST("/v3/supply/procurement/risks/{order_id}/record", {
                    params: { path: { order_id: text(row.id) } },
                    body: {
                      version: number(row.version),
                      expected_on: expected,
                      horizon_days: Number(horizon),
                      preview_hash: text(data.preview_hash),
                      business_date: text(data.business_date),
                    },
                  }),
                )
              }
              done={done}
              label={p20.copy368}
            />
          )}
        </>
      )}
      <RiskHistory identity={text(row.id)} />
    </div>
  );
}
function RiskHistory({ identity }: { identity: string }) {
  const query = useQuery({
    queryKey: [...supplyKey, "risk-history", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/risks/{order_id}/history", {
          params: { path: { order_id: identity } },
          signal,
        }),
      ).then(record),
  });
  const [selected, setSelected] = useState("");
  const detail = useQuery({
    queryKey: [...supplyKey, "risk-evidence", selected],
    enabled: !!selected,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/risks/evidence/{identity}", {
          params: { path: { identity: selected } },
          signal,
        }),
      ).then(record),
  });
  return (
    <details>
      <summary>{p20.copy369}</summary>
      <State query={query} />
      {rows(query.data?.items).map((r) => (
        <p key={text(r.id)}>
          <Button onClick={() => setSelected(text(r.id))}>
            <DateValue value={r.business_date} /> ·{" "}
            {riskStates[text(r.state)] ?? p20.copy351} ·{" "}
            <DateValue value={r.expected_on} />
          </Button>
        </p>
      ))}
      {selected && (
        <>
          <State query={detail} />
          {detail.data && (
            <>
              <p className="muted">{p20.copy370}</p>
              <RiskView data={detail.data} />
            </>
          )}
        </>
      )}
    </details>
  );
}
function IssueForm({ can, done }: { can: Row; done: () => void }) {
  const [draft, setDraft] = useState<Draft>({
    sku_id: text(rows(can.skus)[0]?.id, ""),
    quantity: "",
    reference: "",
    purpose: "",
  });
  const preview = useMutation({
    mutationFn: () =>
      result(
        api.GET("/v3/supply/procurement/inventory/plan", {
          params: {
            query: { sku_id: draft.sku_id, quantity: Number(draft.quantity) },
          },
        }),
      ).then(record),
  });
  const quantity = Number(draft.quantity);
  if (!rows(can.skus).length)
    return <EmptyState title={p20.copy275} reason={p20.copy371} />;
  return (
    <div className="stack p20-form">
      <Fields
        fields={[
          { key: "sku_id", label: p20.copy024, options: options(can.skus) },
          { key: "quantity", label: p20.copy015, type: "number", min: 1 },
        ]}
        value={draft}
        set={(next) => {
          setDraft(next);
          preview.reset();
        }}
      />
      <Button
        disabled={
          !draft.sku_id ||
          !Number.isSafeInteger(quantity) ||
          quantity < 1 ||
          preview.isPending
        }
        onClick={() => preview.mutate()}
      >
        {p20.copy372}
      </Button>
      <Failure error={preview.error} />
      {preview.data && (
        <>
          <p>
            {p20.copy373}
            <Value value={preview.data.stock} /> {p20.copy374}
            <Value value={preview.data.shortage} /> {p20.copy070}
          </p>
          {rows(preview.data.allocations).map((r, i) => (
            <p key={i}>
              {text(r.lot)} · <Value value={r.quantity} /> {p20.copy020}
              <DateValue value={r.expires_on} />
            </p>
          ))}
          {preview.data.available === true ? (
            <ProcurementForm
              fields={[
                { key: "reference", label: p20.copy375 },
                {
                  key: "purpose",
                  label: p20.copy376,
                  type: "textarea",
                  required: true,
                },
              ]}
              initial={draft}
              submit={(v) =>
                result(
                  api.POST("/v3/supply/procurement/inventory/issues", {
                    body: {
                      sku_id: draft.sku_id,
                      quantity,
                      reference: v.reference,
                      purpose: v.purpose,
                    },
                  }),
                )
              }
              done={done}
              label={p20.copy377}
            />
          ) : (
            <p role="status">{p20.copy378}</p>
          )}
        </>
      )}
    </div>
  );
}
