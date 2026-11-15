import { lazy, Suspense, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Kpi,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Tabs } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import {
  DateValue,
  Failure,
  Missing,
  State,
  Status,
  Value,
  numeric,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import {
  availableTabs,
  filterRows,
  regionRows,
  stale,
  toggleSelection,
  urgent,
  type Tab,
} from "./model";
import { load, supplyKey } from "./queries";
import "./supply.css";
import { charts as chartCopy } from "../../i18n/charts";
import { Skeleton } from "../../ui/primitives";
const Chart = lazy(() => import("../../ui/Chart"));
const providers = [
  { value: "all", label: t.all },
  { value: "wb", label: t.wb },
  { value: "ozon", label: t.ozon },
  { value: "ym", label: t.ym },
];
export default function Supply({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const allowed = availableTabs(me);
  const [tab, setTab] = useState<Tab>(allowed[0] ?? "stock");
  const [search, setSearch] = useState(""),
    [provider, setProvider] = useState<"all" | "wb" | "ozon" | "ym">("all"),
    [days, setDays] = useState("28");
  return (
    <div className="p12-supply stack dashboard-gap">
      {!allowed.includes("replenishment") && (
        <p className="muted">{t.noSupply}</p>
      )}
      <Toolbar>
        <Input
          label={t.search}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {tab === "stock" && (
          <Select
            label={t.provider}
            value={provider}
            options={providers}
            onChange={(v) => setProvider(v as typeof provider)}
          />
        )}
        {["wb", "regions"].includes(tab) && (
          <Select
            label={t.horizon}
            value={days}
            options={[...t.daysOptions]}
            onChange={setDays}
          />
        )}
      </Toolbar>
      <div className="p12-tabs">
        <Tabs
          label={t.supply}
          value={tab}
          onChange={(v) => setTab(v as Tab)}
          items={allowed.map((value) => ({
            value,
            label: t.tabs[value],
            content:
              tab === value ? (
                <SupplyView
                  key={value}
                  tab={value}
                  me={me}
                  search={search}
                  provider={provider}
                  days={Number(days)}
                  select={select}
                />
              ) : undefined,
          }))}
        />
      </div>
    </div>
  );
}
function SupplyView({
  tab,
  me,
  search,
  provider,
  days,
  select,
}: {
  tab: Tab;
  me: Me;
  search: string;
  provider: "all" | "wb" | "ozon" | "ym";
  days: number;
  select: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, tab, provider, days],
    queryFn: ({ signal }) => load(tab, provider, days, signal),
    staleTime: 60_000,
  });
  const [selected, setSelected] = useState<string[]>([]),
    [sort, setSort] = useState("urgency"),
    [dialog, setDialog] = useState(false),
    [due, setDue] = useState(
      new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Moscow" }),
    );
  const [role, setRole] = useState(me.roles[0]);
  const client = useQueryClient();
  const task = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/supply/task", {
          body: { sku_ids: selected, due_on: due, role },
        }),
      ),
    onSuccess: async (created) => {
      setDialog(false);
      setSelected([]);
      toast.success(t.taskCreated, {
        action: {
          label: t.openTask,
          onClick: () =>
            select({ kind: "task", id: created.id, title: created.title }),
        },
      });
      await Promise.all([
        client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  const data = query.data?.data ?? {},
    sourceRows = rows(data.sources);
  const allRows = rows(data.items ?? data.products);
  const display = tab === "regions" ? regionRows(allRows) : allRows;
  const filtered = filterRows(display, search);
  const visible = tab === "replenishment" ? urgent(filtered, sort) : filtered;
  const canTask =
    tab === "replenishment" && me.permissions.includes("tasks.write");
  const columns = useMemo<ColumnDef<Row>[]>(() => {
    const col = (
      key: string,
      label: string,
      kind: "number" | "money" | "date" | "status" | "text" = "number",
    ): ColumnDef<Row> => ({
      id: key,
      accessorFn: (r) =>
        kind === "number" || kind === "money"
          ? numeric(r[key])
          : text(r[key], ""),
      header: label,
      cell: ({ row: { original: r } }) =>
        kind === "date" ? (
          <DateValue value={r[key]} />
        ) : kind === "status" ? (
          <Status value={r[key]} />
        ) : kind === "text" ? (
          r[key] ? (
            text(r[key])
          ) : (
            <Missing reason={r.reason} />
          )
        ) : (
          <Value
            value={r[key]}
            currency={kind === "money"}
            reason={r.reason ?? r.next_action}
          />
        ),
    });
    const product: ColumnDef<Row> = {
      id: "name",
      accessorFn: (r) => text(r.name ?? r.sku_name),
      header: t.name,
      cell: ({ row: { original: r } }) => (
        <button
          className="p12-product"
          onClick={() =>
            select({
              kind: "product",
              id: text(r.sku_id ?? r.id),
              title: text(r.name ?? r.sku_name),
            })
          }
        >
          <strong>{text(r.name ?? r.sku_name)}</strong>
          <small>{text(r.code ?? r.sku_code)}</small>
        </button>
      ),
    };
    const market: ColumnDef<Row> = {
      id: "provider",
      accessorKey: "provider",
      header: t.provider,
      cell: ({ row: { original: r } }) =>
        text(providers.find((p) => p.value === r.provider)?.label),
    };
    if (tab === "replenishment")
      return [
        ...(canTask
          ? [
              {
                id: "select",
                enableSorting: false,
                header: () => (
                  <Checkbox
                    label={t.chooseAll}
                    checked={
                      visible.length > 0 &&
                      visible.every((r) => selected.includes(text(r.id)))
                    }
                    onChange={(checked) =>
                      setSelected((old) =>
                        toggleSelection(
                          old,
                          visible.map((r) => text(r.id)),
                          checked,
                        ),
                      )
                    }
                  />
                ),
                cell: ({
                  row: { original: r },
                }: {
                  row: { original: Row };
                }) => (
                  <Checkbox
                    label={`${t.choose}: ${text(r.name)}`}
                    checked={selected.includes(text(r.id))}
                    onChange={(checked) =>
                      setSelected((old) =>
                        toggleSelection(old, [text(r.id)], checked),
                      )
                    }
                  />
                ),
              },
            ]
          : []),
        product,
        ...["wb", "ozon", "ym"].map((p) => ({
          id: p,
          header: t[p as "wb" | "ozon" | "ym"],
          cell: ({ row: { original: r } }: { row: { original: Row } }) => {
            const channel = rows(r.channels).find((c) => c.provider === p);
            return (
              <span>
                <Value
                  value={channel?.available}
                  reason={
                    channel?.stale
                      ? t.stale
                      : channel?.quantity_complete === false
                        ? t.blocked
                        : t.notLoaded
                  }
                />
                {channel?.stale === true && (
                  <Badge tone="warning">{t.stale}</Badge>
                )}
              </span>
            );
          },
        })),
        {
          id: "own",
          header: t.own,
          cell: ({ row: { original: r } }) => (
            <span>
              <Value
                value={
                  record(r.pipeline).warehouse_as_of
                    ? record(record(r.pipeline).own).physical
                    : null
                }
                reason={r.reason}
              />
              {Boolean(record(r.pipeline).warehouse_as_of) && (
                <small>
                  <DateValue value={record(r.pipeline).warehouse_as_of} />
                  {stale(record(r.pipeline).warehouse_as_of, 48) && (
                    <Badge tone="warning">{t.stale}</Badge>
                  )}
                </small>
              )}
            </span>
          ),
        },
        {
          id: "daily",
          header: t.daily,
          accessorFn: (r) => numeric(r.units_30),
          cell: ({ row: { original: r } }) => (
            <Value
              value={
                numeric(r.units_30) === null ? null : numeric(r.units_30)! / 30
              }
              reason={r.reason}
            />
          ),
        },
        col("days_stock", t.days),
        col("quantity", t.quantity),
        col("supplier_name", t.supplier, "text"),
        {
          id: "reason",
          header: t.status,
          cell: ({ row: { original: r } }) =>
            r.reason ? (
              <span title={text(r.reason)}>
                <Badge tone="warning">{t.needsCheck}</Badge>
              </span>
            ) : (
              <Status value="ok" />
            ),
        },
      ];
    if (tab === "stock")
      return [
        product,
        market,
        col("available", t.available),
        col("daily", t.daily),
        col("days", t.days),
        col("status", t.status, "status"),
        {
          id: "regions",
          header: t.warehouses,
          cell: ({ row: { original: r } }) =>
            rows(r.regions).map((c) => (
              <div key={text(c.name)}>
                {text(c.name)} · <Value value={c.available} />
              </div>
            )),
        },
        {
          id: "stale",
          header: t.snapshot,
          cell: ({ row: { original: r } }) => (
            <Status value={r.stale ? "stale" : "ok"} />
          ),
        },
      ];
    if (tab === "wb")
      return [
        product,
        col("stock", t.stock),
        col("returning", t.returning),
        col("to_buyers", t.toBuyers),
        col("sold_wb", t.soldWb),
        col("sold_own", t.soldOwn),
        col("cover_days", t.days),
        col("ship", t.ship),
        col("availability_label", t.status, "text"),
      ];
    if (tab === "stuck")
      return [
        product,
        col("units", t.problem),
        col("available", t.available),
        col("kind", t.status, "status"),
        {
          id: "warehouses",
          header: t.warehouses,
          cell: ({ row: { original: r } }) =>
            rows(r.warehouses).map((w, i) => (
              <div key={i}>
                {text(w.name)} · <Status value={w.kind} /> ·{" "}
                <Value value={w.units} />
              </div>
            )),
        },
        col("value", t.value, "money"),
        {
          id: "advice",
          header: t.advice,
          cell: ({ row: { original: r } }) =>
            text(rows(data.kinds).find((k) => k.kind === r.kind)?.advice),
        },
      ];
    if (tab === "turnover")
      return [
        product,
        market,
        col("available", t.stock),
        col("daily", t.daily),
        col("days", t.days),
        col("band", t.band, "status"),
        col("value", t.value, "money"),
      ];
    if (tab === "regions")
      return [
        product,
        col("cluster", t.cluster, "text"),
        col("available", t.available),
        col("incoming", t.incoming),
        col("daily", t.daily),
        col("days", t.days),
        col("ship", t.ship),
      ];
    if (tab === "orders")
      return [
        product,
        col("supplier_name", t.supplier, "text"),
        col("stage", t.stage, "text"),
        col("expected_on", t.expected, "date"),
        col("quantity", t.ordered),
        col("accepted", t.accepted),
        col("outstanding", t.remaining),
        col("total", t.amount, "money"),
        col("next", t.next, "text"),
      ];
    if (tab === "suppliers")
      return [
        col("name", t.supplier, "text"),
        col("country", t.country, "text"),
        col("status", t.status, "status"),
        col("lead_days", t.lead),
        col("moq", t.moq),
        col("pack_size", t.pack),
        col("quality_rating", t.quality),
        col("last_receipt_at", t.accepted, "date"),
      ];
    return [
      product,
      col("lot", t.lot, "text"),
      col("supplier", t.supplier, "text"),
      col("remaining", t.remaining),
      col("expires_on", t.expires, "date"),
      col("days_left", t.left),
      col("state", t.status, "status"),
      col("quarantine_reason", t.reason, "text"),
    ];
  }, [tab, canTask, visible, selected, select, data.kinds]);
  return (
    <div className="stack dashboard-gap" data-p12-tab={tab}>
      <State query={query} />
      {query.data && (
        <>
          <div className="row-between p12-wrap">
            <div className="row p12-wrap">
              <span className="muted">
                {t.sourceDate}:{" "}
                <DateValue
                  value={
                    data.as_of ?? data.until ?? data.today ?? data.updated_at
                  }
                />
              </span>
              {Boolean(data.updated_at) && stale(data.updated_at, 2) && (
                <Badge tone="warning">{t.stale}</Badge>
              )}
            </div>
            <Button
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              {t.refresh}
            </Button>
          </div>
          {sourceRows.length > 0 && (
            <div className="p12-sources">
              {sourceRows.map((source, i) => (
                <span key={i}>
                  {text(source.name)} · <DateValue value={source.updated_at} />
                  {(stale(source.updated_at, 2) || source.error === true) && (
                    <Badge tone="warning">{t.stale}</Badge>
                  )}
                </span>
              ))}
            </div>
          )}
          <div className="kpi-grid">
            <Kpi
              hint={t.sourceDate}
              label={t.count}
              value={<Value value={allRows.length} />}
            />
            <Kpi
              hint={t.snapshot}
              label={tab === "replenishment" ? t.needsCheck : t.stock}
              value={
                <Value
                  value={
                    tab === "replenishment"
                      ? allRows.filter((r) => r.quantity == null || r.reason)
                          .length
                      : (data.units ??
                        record(data.totals).stock ??
                        record(data.summary).ok)
                  }
                />
              }
            />
            <Kpi
              hint={t.maxSelection}
              label={t.selected}
              value={<Value value={selected.length} />}
            />
          </div>
          {tab === "replenishment" && (
            <Toolbar>
              <Select
                label={t.sort}
                value={sort}
                onChange={setSort}
                options={[
                  { value: "urgency", label: t.urgency },
                  { value: "name", label: t.byName },
                ]}
              />
              {canTask && (
                <Button
                  variant="primary"
                  disabled={!selected.length}
                  onClick={() => setDialog(true)}
                >
                  {t.createTask} · {selected.length}
                </Button>
              )}
              <span className="muted">{t.maxSelection}</span>
            </Toolbar>
          )}
          {tab === "wb" && (
            <p className="muted">
              {t.wbNote} {t.offerUnits}
            </p>
          )}
          {tab === "regions" && <p className="muted">{t.offerUnits}</p>}
          {["stuck", "turnover"].includes(tab) && (
            <p className="muted">{t.valueHint}</p>
          )}
          {data.has_more === true && <p role="status">{t.partialList}</p>}
          {["stock", "wb", "regions", "turnover"].includes(tab) && (
            <Suspense fallback={<Skeleton rows={5} />}>
              <Chart
                id={`supply.${tab}`}
                type="bar"
                label={chartCopy.stock}
                labels={visible.map((r, i) =>
                  text(r.name ?? r.sku_name ?? r.code, String(i + 1)),
                )}
                values={visible.map((r) =>
                  numeric(r.available ?? r.stock ?? r.quantity),
                )}
                unit={chartCopy.units}
                basis={chartCopy.stockBasis}
                partial={data.has_more === true}
              />
            </Suspense>
          )}
          <Card title={t.tabs[tab]}>
            {visible.length ? (
              <DataTable
                caption={t.tabs[tab]}
                data={visible}
                columns={columns}
                virtual={visible.length > 40}
              />
            ) : (
              <EmptyState
                title={t.empty}
                reason={
                  search ? t.noMatches : (query.data.reason ?? t.emptyReason)
                }
              />
            )}
          </Card>
          {tab === "stock" && <Warehouse search={search} select={select} />}
        </>
      )}
      <Dialog
        open={dialog}
        onOpenChange={(v) => {
          if (!task.isPending) setDialog(v);
        }}
        title={t.taskTitle}
        description={t.taskHint}
      >
        <form
          className="stack p12-form"
          onSubmit={(e) => {
            e.preventDefault();
            task.mutate();
          }}
        >
          <ul>
            {allRows
              .filter((r) => selected.includes(text(r.id)))
              .map((r) => (
                <li key={text(r.id)}>
                  {text(r.code)} · {text(r.name)} ·{" "}
                  <Value value={r.quantity} reason={r.reason} />
                </li>
              ))}
          </ul>
          <Input
            label={t.due}
            type="date"
            value={due}
            required
            onChange={(e) => setDue(e.target.value)}
          />
          <Select
            label={t.role}
            value={role}
            onChange={setRole}
            options={(me.roles.some((r) => ["head", "admin"].includes(r))
              ? Object.keys(me.available_roles)
              : me.roles
            ).map((value) => ({
              value,
              label: me.available_roles[value] ?? value,
            }))}
          />
          <Failure error={task.error} />
          <Button
            variant="primary"
            type="submit"
            disabled={task.isPending || !due}
          >
            {t.createTask}
          </Button>
        </form>
      </Dialog>
    </div>
  );
}
function Warehouse({
  search,
  select,
}: {
  search: string;
  select: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "warehouse"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/warehouse", { signal })),
    staleTime: 60_000,
  });
  const data = record(query.data?.data),
    snapshot = record(data.snapshot),
    products = filterRows(rows(data.products), search);
  const columns: ColumnDef<Row>[] = [
    {
      id: "name",
      header: t.name,
      cell: ({ row: { original: r } }) =>
        record(r.sku).id ? (
          <button
            className="p12-product"
            onClick={() =>
              select({
                kind: "product",
                id: text(record(r.sku).id),
                title: text(record(r.sku).name),
              })
            }
          >
            {text(record(r.sku).name)}
            <small>{text(r.code)}</small>
          </button>
        ) : (
          <span>
            {text(r.name_1c)}
            <small>
              {text(r.code)} · {t.unlinked}
            </small>
          </span>
        ),
    },
    {
      id: "total",
      accessorFn: (r) => numeric(r.total),
      header: t.total,
      cell: ({ row: { original: r } }) => <Value value={r.total} />,
    },
    {
      id: "warehouses",
      header: t.warehouses,
      cell: ({ row: { original: r } }) =>
        Object.entries(record(r.warehouses)).map(([name, value]) => (
          <div key={name}>
            {name} · <Value value={value} />
          </div>
        )),
    },
  ];
  return (
    <Card
      title={t.warehouse}
      aside={
        <span>
          <DateValue value={snapshot.as_of} />
          {stale(snapshot.as_of) && <Badge tone="warning">{t.stale}</Badge>}
        </span>
      }
    >
      <State query={query} />
      {query.data &&
        (products.length ? (
          <DataTable
            caption={t.warehouse}
            data={products}
            columns={columns}
            virtual={products.length > 40}
          />
        ) : (
          <EmptyState
            title={t.empty}
            reason={search ? t.noMatches : (query.data.reason ?? t.emptyReason)}
          />
        ))}
    </Card>
  );
}
