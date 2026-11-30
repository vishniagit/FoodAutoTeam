import { fieldHelp } from "../../help/field-copy";
import { p20 } from "../../i18n/p20";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, EmptyState } from "../../ui/primitives";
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
import { binding, number, options, today } from "./procurement-model";
import { supplyKey } from "./queries";
import { historyAction } from "./ProcurementOperations";

export function ParameterForm({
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

export function ConditionForm({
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
