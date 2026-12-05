import { TableActions } from "../../ui/OverflowMenu";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import { Button, Card, EmptyState, Select, Toolbar } from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { type Me } from "../../shell/model";
import { money } from "../../lib/format";
import Forms, { key, RecordAction, type Mode } from "./forms";
import { State, result } from "./request";
import {
  type Row,
  rows,
  str,
  status,
  record,
  dateValue,
  factoryPath,
} from "./model";
import { t } from "./copy";
type Resource = "samples" | "rfqs" | "quotes" | "suppliers" | "readiness";
export default function Workbench({
  tab,
  me,
  go,
}: {
  tab: "samples" | "launch";
  me: Me;
  go: (path: string) => void;
}) {
  const choices: { value: Resource; label: string; right: string }[] = [
    { value: "samples", label: t.samples, right: "samples.read" },
    { value: "rfqs", label: t.rfqs, right: "suppliers.read" },
    { value: "quotes", label: t.quotes, right: "suppliers.read" },
    { value: "suppliers", label: t.supplier, right: "suppliers.read" },
  ];
  const permitted = choices.filter((c) => me.permissions.includes(c.right));
  const [resource, setResource] = useState<Resource>(
    tab === "launch" ? "readiness" : (permitted[0]?.value ?? "samples"),
  );
  const [offset, setOffset] = useState(0),
    [form, setForm] = useState<Mode | null>(null);
  const [action, setAction] = useState<{
    row: Row;
    kind: "sample" | "rfq" | "launch";
    action: string;
  } | null>(null);
  const allowed =
    tab === "launch"
      ? me.permissions.includes("catalog.read")
      : permitted.length > 0;
  const query = useQuery({
    queryKey: [...key, "workbench", resource, offset],
    enabled: allowed,
    queryFn: () =>
      result(
        api.GET("/v3/new-products/workbench", {
          params: { query: { resource, offset, limit: 50 } },
        }),
      ),
    staleTime: 60_000,
  });
  const data = query.data?.data;
  const columns: ColumnDef<Row>[] = [
    {
      id: "name",
      header: resource === "suppliers" ? t.supplier : t.sku,
      cell: ({ row: { original: r } }) =>
        str(r.sku_name ?? r.name ?? record(record(r.source_snapshot).sku).name),
    },
    {
      id: "status",
      header: resource === "readiness" ? t.checks : t.stage,
      cell: ({ row: { original: r } }) =>
        resource === "readiness" ? (
          <span>{r.readiness
            ? t.checksDone(Number(record(r.readiness).done), Number(record(r.readiness).total))
            : t.noData}</span>
        ) : (
          status(r.status)
        ),
    },
    {
      id: "details",
      header: resource === "quotes" ? t.price : resource === "readiness" ? t.checksMissing : resource === "samples" ? t.supplier : t.source,
      cell: ({ row: { original: r } }) =>
        resource === "quotes" ? (
          <span>
            {r.currency === "RUB"
              ? money(Number(r.unit_price))
              : `${str(r.unit_price)} ${str(r.currency)}`}{" "}
            · {str(r.source)}
          </span>
        ) : resource === "readiness" ? (
          r.readiness ? (
            Number(record(r.readiness).done) === Number(record(r.readiness).total) ? <span>{t.checksReady}</span> : (
              <ul>
                {rows(record(r.readiness).checks).filter(c => c.ok !== true).map(c => (
                  <li key={str(c.key)}><strong>{t.checkLabels[str(c.key)]}</strong> · {str(c.note)}</li>
                ))}
              </ul>
            )
          ) : t.noData
        ) : (
          str(r.supplier_name ?? r.conditions ?? r.country)
        ),
    },
    {
      id: "due",
      header: t.due,
      cell: ({ row: { original: r } }) => dateValue(r.due_on ?? r.deadline_at),
    },
    {
      id: "actions",
      header: t.action,
      enableSorting: false,
      meta: { kind: "actions" },
      cell: ({ row: { original: r } }) => {
        if (resource === "readiness")
          return me.permissions.includes("content.read") && Number(record(r.readiness).total) > 0 &&
            record(r.readiness).done === record(r.readiness).total ? (
            <Button onClick={() => go(factoryPath(str(r.sku_id)))}>
              {t.factory}
            </Button>
          ) : null;
        const actions =
          resource === "samples" && me.permissions.includes("samples.write")
            ? r.can_work === true
              ? r.status === "requested"
                ? ["shipped"]
                : r.status === "shipped"
                  ? ["received"]
                  : r.status === "received"
                    ? ["evaluate"]
                    : []
              : r.can_decide === true && r.status === "evaluated"
                ? ["accepted", "rejected"]
                : []
            : resource === "rfqs" &&
                me.permissions.includes("suppliers.write") &&
                !["closed", "cancelled"].includes(str(r.status))
              ? r.status === "draft"
                ? ["outgoing", "cancel"]
                : ["incoming", "close", "cancel"]
              : [];
        const start = (a: string) =>
          setAction({
            row: r,
            kind: resource === "samples" ? "sample" : "rfq",
            action: a,
          });
        // H18: one compact primary action, the rest in «⋯».
        return actions.length ? (
          <TableActions
            label={t.action}
            primary={
              <Button size="compact" onClick={() => start(actions[0])}>
                {t.actions[actions[0]] ?? t.evaluate}
              </Button>
            }
            more={actions.slice(1).map((a) => ({
              id: a,
              label: t.actions[a] ?? t.evaluate,
              run: () => start(a),
            }))}
          />
        ) : null;
      },
    },
  ];
  if (!allowed) return <EmptyState title={t.noData} reason={t.noRights} />;
  const title = tab === "launch" ? t.checks : permitted.find((choice) => choice.value === resource)?.label ?? t.samples;
  return (
    <ScreenLayout page={`new-products:${tab}`} className="stack dashboard-gap">
      <ScreenBlock id="details" title={blockTitle(title, layoutCopy.details)}>
        <Card title={title}>
          {tab === "samples" && (
            <Toolbar>
              <Select
                label={t.view}
                value={resource}
                onChange={(v) => {
                  setResource(v as Resource);
                  setOffset(0);
                }}
                options={permitted}
              />
              {me.permissions.includes("samples.write") && (
                <Button onClick={() => setForm("sample")}>{t.newSample}</Button>
              )}
              {me.permissions.includes("suppliers.write") && (
                <>
                  <Button onClick={() => setForm("rfq")}>{t.newRFQ}</Button>
                  <Button onClick={() => setForm("quote")}>{t.newQuote}</Button>
                </>
              )}
            </Toolbar>
          )}
          <State
            pending={query.isPending}
            error={query.error}
            retry={() => void query.refetch()}
          />
          {data && (
            <>
              <p className="muted">{str(data.source)}</p>
              {rows(data.items).length ? (
                <DataTable
                  defaultVisible={(ids) => ids.slice(0, 6)}
                  tableId="new-products.workbench.1"
                  data={rows(data.items)}
                  columns={columns}
                  caption={tab === "launch" ? t.checks : t.samples}
                />
              ) : (
                <EmptyState title={t.noData} reason={str(data.reason)} />
              )}
              <div className="row">
                <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>
                  {t.previous}
                </Button>
                <Button disabled={data.has_more !== true} onClick={() => setOffset(offset + 50)}>
                  {t.next}
                </Button>
              </div>
            </>
          )}
        </Card>
      </ScreenBlock>
      {form && <Forms mode={form} close={() => setForm(null)} />}{" "}
      {action && <RecordAction {...action} done={() => setAction(null)} />}
    </ScreenLayout>
  );
}
