import { pp3 } from "../../i18n/pp3";
import { sampleKey } from "../new-products/SupplierResearchSamples";
import { result as researchResult } from "../new-products/request";
import { TableRows } from "../../ui/TableRows";
import { TransitionBoard } from "../../experience/TransitionBoard";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useScreenState, useScreenParams } from "../../experience/Navigation";
import { p23 } from "../../i18n/p23";
import { p20 } from "../../i18n/p20";
import { procurementText } from "../../i18n/procurement";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { Badge, Button, Card, EmptyState, Select, Toolbar } from "../../ui/primitives";
import { p12 } from "../../i18n/p12";
import { terms } from "../../i18n/terms";
import { FieldHelp } from "../../help/FieldHelp";
import { supplyUx as ux } from "./ux-copy";
import { Dialog } from "../../ui/overlays";
import { DateValue, Failure, State, Value, record, rows, text, type Row } from "../../ui/Operations";
import { printHtml, saveBase64 } from "./procurement-model";
import { supplyKey } from "./queries";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { objectActions } from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { p24 } from "../../i18n/p24";
import { actionNames, OrderComposer } from "./ProcurementOrderComposer";
import { OrderAction } from "./ProcurementOrderActions";
import { OrderDetail } from "./ProcurementOrderDetail";

export const loadOrders = (signal?: AbortSignal) =>
  result(api.GET("/v3/supply/procurement/workspace", { signal })).then(record);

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
                    return text(order.conditions_blocker, p23.unavailable);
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
                          p12.expected,
                          p20.copy041,
                          p20.copy042,
                          p24.actions,
                          "",
                        ].map((label) => (
                          <th key={label} scope="col">
                            {label || <span className="sr-only">{ux.moreActions}</span>}
                          </th>
                        ))}
                      </tr>
                    </>}>
                      {items.map((r) => {
                        const orderActions = Array.isArray(r.actions) ? r.actions.map(String) : [];
                        const main = orderActions.find(action => ["approve", "refresh_conditions", "ship", "receive"].includes(action));
                        return (
                        <ContextTableRow
                          key={text(r.id)}
                          label={text(r.sku_name)}
                          actions={[...orderActions.filter(action => action !== main).map(action => ({
                            id: action, label: actionNames[action], danger: action === "cancel", run: () => setAsk({ order: r, action }),
                          })),
                          { id: "print", label: ux.printOrder, run: () => void download(r, true) },
                          { id: "export", label: ux.exportOrder, run: () => void download(r) },
                          ...objectActions({
                            open: () => setFocus(r),
                            preview: () => setFocus(r),
                            href: `/supply?tab=orders&selected=${encodeURIComponent(text(r.id))}`,
                            code: text(r.id),
                            task: me.permissions.includes("tasks.write")
                              ? () =>
                                  requestObjectTask({
                                    title: text(r.sku_name),
                                    sku: text(r.sku_id),
                                    href: `/supply?tab=orders&selected=${encodeURIComponent(text(r.id))}`,
                                  })
                              : undefined,
                          })]}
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
                              {r.status === "draft" ? <FieldHelp title={terms.approval.label} text={ux.approvalBy}
                                inline={terms.approval.label} /> : text(r.stage)}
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
                            {main ? (
                              <Button size="compact" variant="primary" onClick={() => setAsk({ order: r, action: main })}>
                                {actionNames[main]}
                              </Button>
                            ) : <Button size="compact" onClick={() => setFocus(r)}>{ux.openOrder}</Button>}
                          </td>
                        </ContextTableRow>
                        );
                      })}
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

export { OrderComposer, Conditions } from "./ProcurementOrderComposer";
