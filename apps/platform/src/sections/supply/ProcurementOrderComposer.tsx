import { pp3 } from "../../i18n/pp3";
import type { OrderSeed } from "../new-products/supplier-selection-model";
import { FormSection } from "../../ui/primitives";
import { f1 } from "./f1-copy";
import { p20 } from "../../i18n/p20";
import { useState } from "react";
import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, EmptyState } from "../../ui/primitives";
import { Failure, State, Value, numeric, record, rows, text, type Row } from "../../ui/Operations";
import { Fields, ProcurementForm, type Field } from "./ProcurementForm";
import { number, options, orderSeed, quantityProblem, quotePrice } from "./procurement-model";
import { supplyKey } from "./queries";
import { loadOrders } from "./ProcurementOrders";

export const actionNames: Record<string, string> = {
  approve: p20.approveOrder,
  ship: p20.copy004,
  receive: p20.copy005,
  reschedule: p20.copy006,
  cancel: p20.cancelOrder,
  refresh_conditions: p20.copy008,
};

export function OrderComposer({
  selected = [],
  prefilled,
  done,
}: {
  selected?: Row[];
  prefilled?: OrderSeed & { selectionId?: string; trialId?: string };
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "procurement", "workspace"],
    queryFn: ({ signal }) => loadOrders(signal),
  });
  return (
    <>
      <State query={query} />
      {query.data && (
        <Composer data={query.data} selected={selected} prefilled={prefilled} done={done} />
      )}
    </>
  );
}

function Composer({
  data,
  selected,
  prefilled,
  done,
}: {
  data: Row;
  selected: Row[];
  prefilled?: OrderSeed & { selectionId?: string; trialId?: string };
  done: () => void;
}) {
  if (!record(data.can).create) return <p>{p20.copy009}</p>;
  if (!rows(data.suppliers).length || !rows(data.products).length)
    return <EmptyState title={p20.copy010} reason={p20.copy011} />;
  return selected.length ? (
    <BatchComposer data={data} selected={selected} done={done} />
  ) : (
    <CreateOne data={data} seed={prefilled ?? {}} selectionId={prefilled?.selectionId} trialId={prefilled?.trialId} done={done} />
  );
}

function BatchComposer({
  data,
  selected,
  done,
}: {
  data: Row;
  selected: Row[];
  done: () => void;
}) {
  const [drafts, setDrafts] = useState(() =>
      selected.map((r) => orderSeed(data, r)),
    ),
    [key, setKey] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  const conditions = useQueries({
    queries: drafts.map((d) => ({
      queryKey: [...supplyKey, "conditions-for-order", d.sku_id, d.supplier_id],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        result(
          api.GET("/v3/supply/procurement/order-conditions", {
            params: { query: { sku_id: d.sku_id, supplier_id: d.supplier_id } },
            signal,
          }),
        ).then(record),
      enabled: !!d.sku_id && !!d.supplier_id,
    })),
  });
  const body = {
    idempotency_key: key,
    items: drafts.map((d, i) => {
      const basis = conditions[i].data ?? {};
      return {
        sku_id: d.sku_id,
        supplier_id: d.supplier_id,
        sku_version: number(
          rows(data.products).find((p) => p.id === d.sku_id)?.version,
        ),
        supplier_version: number(
          rows(data.suppliers).find((p) => p.id === d.supplier_id)?.version,
        ),
        parameter_version:
          numeric(
            record(rows(basis.sources).find((r) => r.kind === "sku_parameters"))
              .version,
          ) ?? undefined,
        quantity: Number(d.quantity),
        unit_cost: d.unit_cost,
        expected_on: d.expected_on,
        conditions_fingerprint: text(basis.fingerprint, ""),
        recommendation_hash:
          text(selected[i].recommendation_hash, "") || undefined,
      };
    }),
  };
  const preview = useMutation({
    mutationFn: async () => ({
      request: body,
      response: record(
        await result(
          api.POST("/v3/supply/procurement/orders/preview", { body }),
        ),
      ),
    }),
  });
  const create = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/procurement/orders/batch", {
          body: preview.data!.request,
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: supplyKey });
      await client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      done();
    },
  });
  const problem = drafts
    .map((d, i) =>
      !conditions[i].data || conditions[i].data.ready !== true
        ? text(conditions[i].data?.reason, p20.copy012)
        : quantityProblem(d.quantity, conditions[i].data),
    )
    .find(Boolean);
  return (
    <form
      className="stack p20-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!problem && !preview.isPending) preview.mutate();
      }}
    >
      <FormSection>
        <p>{p20.copy013}</p>
        {drafts.map((draft, i) => (
          <Card key={draft.sku_id} title={text(selected[i].name)}>
            <Fields
              value={draft}
              fields={[
                {
                  key: "supplier_id",
                  label: p20.copy014,
                  options: options(data.suppliers),
                },
                { key: "quantity", label: p20.copy015, type: "number", min: 1, help: "Укажите количество в учётных единицах товара. Проверьте минимальную партию и кратность поставщика." },
                {
                  key: "unit_cost",
                  label: p20.copy016,
                  type: "number",
                  min: 0.01,
                  step: "0.01",
                },
                { key: "expected_on", label: p20.copy017, type: "date" },
              ]}
              set={(next) => {
                setDrafts((old) =>
                  old.map((r, at) =>
                    at === i
                      ? {
                          ...r,
                          ...next,
                          unit_cost:
                            next.supplier_id !== r.supplier_id
                              ? quotePrice(data, r.sku_id, next.supplier_id)
                              : next.unit_cost,
                        }
                      : r,
                  ),
                );
                setKey(crypto.randomUUID());
                preview.reset();
                create.reset();
              }}
            />
            <State query={conditions[i]} />
            <Conditions data={conditions[i].data ?? {}} />
          </Card>
        ))}
        {problem && <p role="status">{problem}</p>}
        <Failure error={preview.error ?? create.error} />
        <Button
          type="submit"
          disabled={!!problem || preview.isPending || create.isPending}
        >
          {p20.copy018}
        </Button>
        {preview.data && (
          <Card title={p20.copy019}>
            <ul>
              {rows(preview.data.response.items).map((r, i) => (
                <li key={i}>
                  {text(r.sku)} · {text(r.supplier)} ·{" "}
                  <Value value={r.quantity} /> {p20.copy020}
                  <Value value={r.amount} currency />
                </li>
              ))}
            </ul>
            <p>
              {p20.copy021}
              <Value value={preview.data.response.total} currency />
            </p>
            <p>{p20.copy022}</p>
            <Button
              type="button"
              variant="primary"
              disabled={create.isPending}
              onClick={() => create.mutate()}
            >
              {p20.copy023}
            </Button>
          </Card>
        )}
      </FormSection>
    </form>
  );
}

function CreateOne({
  data,
  seed,
  selectionId,
  trialId,
  done,
}: {
  data: Row;
  seed: Row;
  selectionId?: string;
  trialId?: string;
  done: () => void;
}) {
  const [draft, setDraft] = useState(() => orderSeed(data, seed));
  const query = useQuery({
    queryKey: [
      ...supplyKey,
      "conditions-for-order",
      draft.sku_id,
      draft.supplier_id,
    ],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/order-conditions", {
          params: {
            query: { sku_id: draft.sku_id, supplier_id: draft.supplier_id },
          },
          signal,
        }),
      ).then(record),
    enabled: !!draft.sku_id && !!draft.supplier_id,
  });
  const conditions = query.data ?? {};
  const fields: Field[] = [
    { key: "sku_id", label: p20.copy024, options: options(data.products) },
    {
      key: "supplier_id",
      label: p20.copy014,
      options: options(data.suppliers),
    },
  ];
  return (
    <div className="stack p20-form">
      {selectionId || trialId ? <div data-pp3="order-prefill">
        <strong>{pp3.draft}</strong>
        <p>{options(data.products).find((item) => item.value === draft.sku_id)?.label}
          {" · "}{options(data.suppliers).find((item) => item.value === draft.supplier_id)?.label}</p>
        <small>{pp3.dryOrder}</small>
      </div> : <Fields
        fields={fields}
        value={draft}
        set={(next) =>
          setDraft({
            ...draft,
            sku_id: next.sku_id,
            supplier_id: next.supplier_id,
            unit_cost: quotePrice(data, next.sku_id, next.supplier_id),
          })
        }
      />}
      {draft.supplier_id ? (
        draft.sku_id && <State query={query} />
      ) : (
        <p className="muted">{p20.chooseSupplier}</p>
      )}
      {query.data && (
        <>
          <Conditions data={conditions} />
          {rows(conditions.open_orders).length > 0 && (
            <p role="alert">
              {f1.openOrders}{" "}
              {rows(conditions.open_orders)
                .map((o) => `${text(o.id)}: ${text(o.quantity)}`)
                .join("; ")}
            </p>
          )}
          <ProcurementForm
            key={`${draft.sku_id}:${draft.supplier_id}`}
            initial={draft}
            fields={[
              { key: "quantity", label: p20.copy015, type: "number", min: 1, help: "Укажите количество в учётных единицах товара. Проверьте минимальную партию и кратность поставщика." },
              {
                key: "unit_cost",
                label: p20.copy016,
                type: "number",
                min: 0.01,
                step: "0.01",
              },
              { key: "expected_on", label: p20.copy017, type: "date" },
              { key: "note", label: p20.copy025, type: "textarea" },
            ]}
            validate={(v) =>
              (selectionId || trialId) && (Number(v.quantity) !== Number(seed.quantity) ||
                (trialId ? Number(v.unit_cost) !== Number(seed.unit_cost) : Number(v.unit_cost) > Number(seed.unit_cost)))
                ? pp3.noOrderChanges
                : trialId ? (conditions.state === "blocked" ? text(conditions.reason, p20.copy026) : "")
                  : conditions.ready !== true ? text(conditions.reason, p20.copy026) : quantityProblem(v.quantity, conditions)
            }
            submit={(v) =>
              result(
                api.POST("/v3/supply/procurement/orders", {
                  body: {
                    supplier_id: draft.supplier_id,
                    sku_id: draft.sku_id,
                    quantity: Number(v.quantity),
                    unit_cost: v.unit_cost,
                    expected_on: v.expected_on,
                    note: v.note,
                    conditions_fingerprint: text(conditions.fingerprint, ""),
                    ...(selectionId ? { supplier_selection_id: selectionId } : {}),
                    ...(trialId ? { trial_sample_id: trialId } : {}),
                  },
                }),
              )
            }
            done={done}
            label={p20.copy027}
          />
        </>
      )}
    </div>
  );
}

export function Conditions({ data }: { data: Row }) {
  return (
    <dl className="p20-facts">
      <dt>{p20.copy028}</dt>
      <dd>
        <Value value={data.lead_days} />
      </dd>
      <dt>{p20.copy029}</dt>
      <dd>
        <Value value={data.moq} />
      </dd>
      <dt>{p20.copy030}</dt>
      <dd>
        <Value value={data.pack_size ?? data.pack_units} />
      </dd>
      {Boolean(data.reason) && (
        <>
          <dt>{p20.copy031}</dt>
          <dd>{text(data.reason)}</dd>
        </>
      )}
    </dl>
  );
}
