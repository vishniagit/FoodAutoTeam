import { FieldHelp } from "../../help/FieldHelp";
import { terms } from "../../i18n/terms";
import { supplyUx as ux } from "./ux-copy";
import { lotStatus } from "./model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { TableRows } from "../../ui/TableRows";
import { flushTablePreferences } from "../../ui/table-preferences";
import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Badge, Button, Card, EmptyState, Toolbar } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { SectionActions } from "../../ui/FilterBar";
import { DateValue, Failure, State, Value, record, rows, text, type Row } from "../../ui/Operations";
import { number, procurementTabs, saveBase64, type ProcurementTab } from "./procurement-model";
import { supplyKey } from "./queries";
import { procurementStatus } from "../../i18n/procurement";
import { Operation } from "./ProcurementOperationDetail";

export const historyAction = (value: unknown) =>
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

export type Tab = Exclude<ProcurementTab, "orders" | "suppliers">;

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
              {["conditions", "parameters"].includes(tab) && <p className="muted">{ux.productTerms}</p>}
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
                      {ux.operationHeadings[tab].map((label) => (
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
                          <small>{ux.article} {text(r.sku_code ?? r.code, "")}</small>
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
                                    ? terms.marketplaceTransit.label
                                    : p20.copy233}
                            </>
                          ) : tab === "quarantine" ? (
                            <>
                              <small>{ux.batch} {text(r.lot)}</small>
                              <Badge tone={r.quarantined || r.expired || r.state === "soon" ? "warning" : "neutral"}>
                                {lotStatus(r)}
                              </Badge>
                            </>
                          ) : tab === "parameters" ? (
                            r.supplier_name ? text(r.supplier_name) : <span>{ux.unassignedImpact}</span>
                          ) : tab === "risks" ? (
                            <span>{ux.risk(r.risk_reason)}<small>{text(r.supplier_name)}</small></span>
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
                        {["parameters", "conditions"].includes(tab) && (
                          <td>{r.pack_units == null ? <Value value={null} reason={ux.unassignedImpact} /> : (
                            <FieldHelp title={terms.orderMultiple.label} text={terms.orderMultiple.help} inline={<Value value={r.pack_units} />} />
                          )}</td>
                        )}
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

export { ShipmentForm } from "./ProcurementShipments";
