import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, EmptyState } from "../../ui/primitives";
import { DateValue, State, Value, record, rows, text, type Row } from "../../ui/Operations";
import { ProcurementForm, type Field } from "./ProcurementForm";
import { number, options, today } from "./procurement-model";
import { supplyKey } from "./queries";
import { historyAction } from "./ProcurementOperations";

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

export function ShipmentDetail({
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
