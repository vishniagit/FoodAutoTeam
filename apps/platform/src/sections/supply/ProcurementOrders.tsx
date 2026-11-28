import { pp3 } from "../../i18n/pp3";
import { sampleKey } from "../new-products/SupplierResearchSamples";
import { result as researchResult } from "../new-products/request";
import type { OrderSeed } from "../new-products/supplier-selection-model";
import { effectiveRoles } from "../../shell/model";
import { TableRows } from "../../ui/TableRows";
import { FormSection } from "../../ui/primitives";
import { f1 } from "./f1-copy";
import { TransitionBoard } from "../../experience/TransitionBoard";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import {
  DrillLink,
  useScreenState,
  useScreenParams,
} from "../../experience/Navigation";
import { p23 } from "../../i18n/p23";
import { p20 } from "../../i18n/p20";
import { procurementStatus, procurementText } from "../../i18n/procurement";
import { useEffect, useState } from "react";
import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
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
  number,
  options,
  orderSeed,
  quantityProblem,
  quotePrice,
  printHtml,
  receiptProblem,
  saveBase64,
  saveBlob,
} from "./procurement-model";
import { supplyKey } from "./queries";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { objectActions } from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { p24 } from "../../i18n/p24";
export const loadOrders = (signal?: AbortSignal) =>
  result(api.GET("/v3/supply/procurement/workspace", { signal })).then(record);
const actionNames: Record<string, string> = {
  approve: p20.copy003,
  ship: p20.copy004,
  receive: p20.copy005,
  reschedule: p20.copy006,
  cancel: p20.copy007,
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
export function ProcurementOrders({
  search,
  me,
  select,
}: {
  search: string;
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const params = useScreenParams();
  const [board, setBoard] = useScreenState("board", false);
  const query = useQuery({
    queryKey: [...supplyKey, "procurement", "workspace"],
    queryFn: ({ signal }) => loadOrders(signal),
    staleTime: 30_000,
  });
  const selectionId = params.get("pp3Selection"), trialId = params.get("pp3Trial");
  const prefill = useQuery({
    queryKey: ["pp3-order-preview", selectionId],
    enabled: Boolean(selectionId),
    retry: false,
    queryFn: () => researchResult(api.GET("/v3/supplier-research/selections/{identity}/order-preview",
      { params: { path: { identity: selectionId! } } })),
  });
  const trial = useQuery({
    queryKey: sampleKey(trialId ?? ""),
    enabled: Boolean(trialId),
    retry: false,
    queryFn: () => researchResult(api.GET("/v3/supplier-research/samples/{identity}",
      { params: { path: { identity: trialId! } } })),
  });
  const prefilled = prefill.data?.order ? { ...prefill.data.order, selectionId: selectionId ?? undefined }
    : trial.data?.trial_order ? { ...trial.data.trial_order, trialId: trialId ?? undefined } : undefined;
  const [create, setCreate] = useState(Boolean(selectionId || trialId)),
    [focus, setFocus] = useState<Row | null>(() => {
      const id = params.get("selected");
      return id ? { id } : null;
    }),
    [ask, setAsk] = useState<{ order: Row; action: string } | null>(null),
    [view, setView] = useState("open"),
    [error, setError] = useState<unknown>(null);
  const data = query.data ?? {},
    all = rows(data.items),
    items = all.filter(
      (r) =>
        (view === "all" ||
          (view === "open"
            ? ["draft", "approved", "in_transit"].includes(text(r.status))
            : r.status === view)) &&
        [r.sku_name, r.sku_code, r.supplier_name]
          .join(" ")
          .toLocaleLowerCase("ru")
          .includes(search.toLocaleLowerCase("ru")),
    );
  const linked =
    new URLSearchParams(location.search).get("tab") === "orders"
      ? new URLSearchParams(location.search).get("selected")
      : null;
  useEffect(() => {
    if (linked && query.data)
      setFocus(rows(query.data.items).find((r) => r.id === linked) ?? null);
  }, [linked, query.data]);
  async function download(order: Row, print = false) {
    try {
      setError(null);
      if (print) {
        const html = await result(
          api.GET("/v3/supply/procurement/orders/{identity}/print", {
            params: { path: { identity: text(order.id) } },
            parseAs: "text",
          }),
        );
        printHtml(String(html), procurementText.orderFile(text(order.id)));
      } else
        saveBase64(
          await result(
            api.POST("/v3/supply/procurement/orders/{identity}/export", {
              params: { path: { identity: text(order.id) } },
            }),
          ),
        );
    } catch (e) {
      setError(e);
    }
  }
  return (
    <ScreenLayout
      page="supply-orders"
      data-p20-tab="orders"
      className="stack dashboard-gap"
    >
      <State query={query} />
      {query.data && (
        <>
          <Toolbar>
            <Select
              label={p20.copy032}
              value={view}
              onChange={setView}
              options={[
                { value: "open", label: p20.copy033 },
                { value: "all", label: p20.copy034 },
                ...rows(data.statuses).map((r) => ({
                  value: text(r.key),
                  label: text(r.label),
                })),
              ]}
            />
            {record(data.can).create === true && (
              <Button variant="primary" onClick={() => setCreate(true)}>
                {p20.copy035}
              </Button>
            )}
            <Button onClick={() => void query.refetch()}>{p20.copy036}</Button>
          </Toolbar>
          <Failure error={error} />
          <ScreenBlock id="orders" title={p20.copy037}>
            <Card title={p20.copy037} aside={
              <Button aria-pressed={board} onClick={() => setBoard(!board)}>
                {p23.board}
              </Button>
            }>
            {board ? (
              <TransitionBoard
                columns={rows(data.statuses).map((s) => ({
                  value: text(s.key),
                  label: text(s.label),
                }))}
                items={items}
                id={(r) => text(r.id)}
                status={(r) => text(r.status)}
                title={(r) => text(r.sku_name)}
                render={(r) => (
                  <Button onClick={() => setFocus(r)}>
                    {text(r.sku_name)} · {text(r.supplier_name)}
                  </Button>
                )}
                move={async (order, target) => {
                  const action = (
                    {
                      approved: "approve",
                      in_transit: "ship",
                      received: "receive",
                      cancelled: "cancel",
                    } as Record<string, string>
                  )[target];
                  if (
                    !action ||
                    !Array.isArray(order.actions) ||
                    !order.actions.includes(action)
                  )
                    return text(order.approval_blocker, p23.unavailable);
                  setAsk({ order, action });
                  return null;
                }}
              />
            ) : items.length ? (
                <div className="p20-table">
                  <TableRows tableId="supply.procurement.orders" caption={p20.copy037} headings={<>
                      <tr>
                        {[
                          p20.copy038,
                          p20.copy039,
                          p20.copy040,
                          p20.copy041,
                          p20.copy042,
                          p20.copy043,
                          p24.actions,
                        ].map((label) => (
                          <th key={label} scope="col">
                            {label}
                          </th>
                        ))}
                      </tr>
                    </>}>
                      {items.map((r) => (
                        <ContextTableRow
                          key={text(r.id)}
                          label={text(r.sku_name)}
                          actions={objectActions({
                            open: () => setFocus(r),
                            preview: () => setFocus(r),
                            href: `/supply?tab=orders&selected=${encodeURIComponent(text(r.id))}`,
                            code: text(r.id),
                            export: () => download(r),
                            task: me.permissions.includes("tasks.write")
                              ? () =>
                                  requestObjectTask({
                                    title: text(r.sku_name),
                                    sku: text(r.sku_id),
                                    href: `/supply?tab=orders&selected=${encodeURIComponent(text(r.id))}`,
                                  })
                              : undefined,
                          })}
                        >
                          <td>
                            <button
                              className="p12-product"
                              onClick={() => setFocus(r)}
                            >
                              <strong>{text(r.sku_name)}</strong>
                              <small>
                                {text(r.sku_code)} · {text(r.supplier_name)}
                              </small>
                            </button>
                          </td>
                          <td>
                            <Badge tone={r.late ? "warning" : "neutral"}>
                              {text(r.stage)}
                            </Badge>
                          </td>
                          <td>
                            <DateValue value={r.expected_on} />
                          </td>
                          <td>
                            <Value value={r.quantity} /> /{" "}
                            <Value value={r.accepted} />
                          </td>
                          <td>
                            <Value
                              value={r.total}
                              currency
                              reason={p20.copy044}
                            />
                          </td>
                          <td>
                            <div className="p20-actions">
                              {Array.isArray(r.actions) &&
                                r.actions.map((action) => (
                                  <Button
                                    key={String(action)}
                                    size="compact"
                                    onClick={() =>
                                      setAsk({
                                        order: r,
                                        action: String(action),
                                      })
                                    }
                                  >
                                    {actionNames[String(action)]}
                                  </Button>
                                ))}
                              <Button
                                size="compact"
                                onClick={() => void download(r, true)}
                              >
                                {p20.copy045}
                              </Button>
                              <Button
                                size="compact"
                                onClick={() => void download(r)}
                              >
                                XLSX
                              </Button>
                            </div>
                          </td>
                        </ContextTableRow>
                      ))}
                  </TableRows>
                </div>
            ) : (
              <EmptyState
                title={p20.copy046}
                reason={all.length ? p20.copy047 : p20.copy048}
              />
            )}
            </Card>
          </ScreenBlock>
        </>
      )}
      <Dialog
        open={create}
        onOpenChange={setCreate}
        title={p20.copy049}
        description={p20.copy050}
      >
        {selectionId || trialId ? (
          <div className="stack">
            {selectionId && <State query={prefill} />}
            {trialId && <State query={trial} />}
            {prefill.data && !prefill.data.order &&
              <p role="alert">{[...prefill.data.missing, ...prefill.data.violations].join(" · ")}</p>}
            {trial.data && !trial.data.trial_order && <p role="alert">{pp3.waitingTrial}</p>}
            {prefilled && <OrderComposer prefilled={prefilled} done={() => setCreate(false)} />}
          </div>
        ) : <OrderComposer done={() => setCreate(false)} />}
      </Dialog>
      <Dialog
        open={!!ask}
        onOpenChange={(open) => {
          if (!open) setAsk(null);
        }}
        title={actionNames[ask?.action ?? ""] ?? p20.copy051}
        description={p20.copy052}
      >
        {ask && (
          <OrderAction
            order={ask.order}
            action={ask.action}
            done={() => setAsk(null)}
          />
        )}
      </Dialog>
      <Dialog
        open={!!focus}
        onOpenChange={(open) => {
          if (!open) setFocus(null);
        }}
        title={p20.copy053}
        description={p20.copy054}
      >
        {focus && (
          <OrderDetail identity={text(focus.id)} me={me} select={select} />
        )}
      </Dialog>
    </ScreenLayout>
  );
}
function OrderAction({
  order,
  action,
  done,
}: {
  order: Row;
  action: string;
  done: () => void;
}) {
  const receive = action === "receive";
  const fields: Field[] = receive
    ? [
        {
          key: "received",
          label: p20.copy055,
          type: "number",
          min: 1,
          hint: f1.surplus,
        },
        { key: "defective", label: p20.copy056, type: "number", min: 0, help: "Брак входит в фактически принятое количество. Если из 100 принятых единиц 3 бракованные, укажите 100 и 3." },
        { key: "lot", label: p20.copy057 },
        { key: "expires_on", label: p20.copy058, type: "date" },
        { key: "close_order", label: p20.copy059, type: "checkbox" },
        { key: "quarantined", label: f1.quarantine, type: "checkbox" },
      ]
    : action === "reschedule"
      ? [{ key: "expected_on", label: p20.copy060, type: "date" }]
      : action === "refresh_conditions"
        ? [{ key: "quantity", label: p20.copy015, type: "number", min: 1 }]
        : [];
  return (
    <>
      <p>
        {text(order.sku_name)} · {text(order.supplier_name)}
      </p>
      {order.supplier_id && (
        <DrillLink
          href={`/supply?tab=suppliers&selected=${encodeURIComponent(text(order.supplier_id))}`}
          title={text(order.supplier_name)}
        />
      )}
      {order.sku_id && (
        <DrillLink
          href={`/products/${encodeURIComponent(text(order.sku_id))}`}
          title={text(order.sku_name)}
          object={{
            kind: "product",
            id: text(order.sku_id),
            title: text(order.sku_name),
          }}
        />
      )}
      <Conditions
        data={record(
          action === "refresh_conditions"
            ? order.conditions
            : order.conditions_basis,
        )}
      />
      <ProcurementForm
        initial={{
          received: text(order.outstanding),
          defective: "0",
          lot: "",
          expires_on: "",
          close_order: "true",
          quarantined: "false",
          expected_on: text(order.expected_on),
          note: "",
          quantity: text(order.quantity),
        }}
        fields={[
          ...fields,
          {
            key: "note",
            label: p20.copy061,
            type: "textarea",
            required: ["reschedule", "cancel"].includes(action),
          },
        ]}
        validate={receive ? (v) => receiptProblem(v, order) : undefined}
        submit={(v) =>
          receive
            ? result(
                api.POST("/v3/supply/procurement/orders/{identity}/receipt", {
                  params: { path: { identity: text(order.id) } },
                  body: {
                    version: number(order.version),
                    received: Number(v.received),
                    defective: Number(v.defective),
                    expires_on: v.expires_on,
                    lot: v.lot,
                    note: v.note,
                    close_order: v.close_order === "true",
                    quarantined: v.quarantined === "true",
                  },
                }),
              )
            : result(
                api.PATCH("/v3/supply/procurement/orders/{identity}", {
                  params: { path: { identity: text(order.id) } },
                  body: {
                    version: number(order.version),
                    action: action as
                      | "approve"
                      | "ship"
                      | "cancel"
                      | "reschedule"
                      | "refresh_conditions",
                    expected_on:
                      action === "reschedule" ? v.expected_on : undefined,
                    quantity:
                      action === "refresh_conditions"
                        ? Number(v.quantity)
                        : undefined,
                    conditions_fingerprint: [
                      "approve",
                      "refresh_conditions",
                    ].includes(action)
                      ? text(record(order.conditions).fingerprint, "")
                      : undefined,
                    note: v.note,
                  },
                }),
              )
        }
        done={done}
        label={actionNames[action]}
      />
    </>
  );
}
function OrderDetail({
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
function ReceiptEvidence({
  identity,
  me,
  done,
}: {
  identity: string;
  me: Me;
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "evidence", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/receipts/{identity}/evidence", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [file, setFile] = useState<{
      name: string;
      type: string;
      data: string;
    } | null>(null),
    [fileError, setFileError] = useState("");
  const data = query.data ?? {},
    context = record(data.context);
  return (
    <Card title={p20.copy091}>
      <State query={query} />
      {query.data && (
        <>
          <ul>
            {rows(data.photos)
              .filter((r) => text(r.mime_type).startsWith("image/"))
              .map((r) => (
                <li key={text(r.id)}>
                  <Button
                    variant="ghost"
                    onClick={() => {
                      void result(
                        api.GET(
                          "/v3/supply/procurement/receipts/{identity}/photos/{attachment_id}/download",
                          {
                            params: {
                              path: { identity, attachment_id: text(r.id) },
                            },
                            parseAs: "blob",
                          },
                        ),
                      )
                        .then((blob) => saveBlob(blob, text(r.file_name)))
                        .catch(() => setFileError(p20.copy092));
                    }}
                  >
                    {text(r.file_name)}
                  </Button>
                </li>
              ))}
          </ul>
          {rows(data.items).map((r, i) => (
            <p key={i}>
              {text(r.note)} · <DateValue value={r.created_at} />
            </p>
          ))}
          {data.can_record === true &&
            me.permissions.includes("procurement.write") && (
              <>
                <Input
                  label={p20.copy093}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => {
                    const chosen = e.target.files?.[0];
                    setFile(null);
                    setFileError("");
                    if (!chosen) return;
                    if (chosen.size > 5 * 1024 * 1024) {
                      setFileError(p20.copy094);
                      return;
                    }
                    const reader = new FileReader();
                    reader.onload = () =>
                      setFile({
                        name: chosen.name,
                        type: chosen.type,
                        data: String(reader.result).split(",")[1],
                      });
                    reader.onerror = () => setFileError(p20.copy095);
                    reader.readAsDataURL(chosen);
                  }}
                />
                {fileError && <p role="alert">{fileError}</p>}
                <ProcurementForm
                  fields={[
                    { key: "barcode", label: p20.copy096, required: false },
                    {
                      key: "note",
                      label: p20.copy097,
                      type: "textarea",
                      required: true,
                    },
                  ]}
                  initial={{ barcode: "", note: "" }}
                  validate={(v) => (!v.barcode && !file ? p20.copy098 : "")}
                  submit={(v, key) =>
                    result(
                      api.POST(
                        "/v3/supply/procurement/receipts/{identity}/evidence",
                        {
                          params: { path: { identity } },
                          body: {
                            receipt_version: number(context.receipt_version),
                            sku_version: number(context.sku_version),
                            idempotency_key: key,
                            note: v.note,
                            barcode: v.barcode || undefined,
                            file_name: file?.name,
                            mime_type: file?.type,
                            content_base64: file?.data,
                          },
                        },
                      ),
                    )
                  }
                  done={done}
                />
              </>
            )}
          <ReceiptDocuments identity={identity} done={done} />
        </>
      )}
    </Card>
  );
}
function ReceiptDocuments({
  identity,
  done,
}: {
  identity: string;
  done: () => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "receipt-documents", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/receipts/{identity}/attachments", {
          params: { path: { identity } },
          signal,
        }),
      ).then(record),
  });
  const [file, setFile] = useState<{
      name: string;
      type: string;
      data: string;
    } | null>(null),
    [error, setError] = useState("");
  const data = query.data ?? {};
  return (
    <div className="stack p20-form">
      <h3>{p20.copy099}</h3>
      <State query={query} />
      {rows(data.attachments)
        .filter((r) => !text(r.mime_type).startsWith("image/"))
        .map((r) => (
          <Button
            key={text(r.id)}
            variant="ghost"
            onClick={() => {
              void result(
                api.GET(
                  "/v3/supply/procurement/attachments/{identity}/download",
                  {
                    params: { path: { identity: text(r.id) } },
                    parseAs: "blob",
                  },
                ),
              )
                .then((blob) => saveBlob(blob, text(r.file_name)))
                .catch(() => setError(p20.copy092));
            }}
          >
            {text(r.file_name)}
          </Button>
        ))}
      {data.can_upload === true && (
        <>
          <Input
            label={p20.copy100}
            type="file"
            accept="application/pdf,text/plain"
            onChange={(e) => {
              const chosen = e.target.files?.[0];
              setFile(null);
              setError("");
              if (!chosen) return;
              if (chosen.size > 5 * 1024 * 1024) {
                setError(p20.copy094);
                return;
              }
              const reader = new FileReader();
              reader.onload = () =>
                setFile({
                  name: chosen.name,
                  type:
                    chosen.type ||
                    (chosen.name.endsWith(".txt")
                      ? "text/plain"
                      : "application/pdf"),
                  data: String(reader.result).split(",")[1],
                });
              reader.onerror = () => setError(p20.copy095);
              reader.readAsDataURL(chosen);
            }}
          />
          <ProcurementForm
            fields={[{ key: "note", label: p20.copy101, type: "textarea" }]}
            initial={{ note: "" }}
            validate={() => (!file ? p20.copy102 : "")}
            submit={(v) => {
              if (!file) throw new Error(p20.copy102);
              return result(
                api.POST(
                  "/v3/supply/procurement/receipts/{identity}/attachments",
                  {
                    params: { path: { identity } },
                    body: {
                      object_version: number(data.object_version),
                      file_name: file.name,
                      mime_type: file.type,
                      content_base64: file.data,
                      note: v.note,
                    },
                  },
                ),
              );
            }}
            done={done}
            label={p20.copy103}
          />
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
