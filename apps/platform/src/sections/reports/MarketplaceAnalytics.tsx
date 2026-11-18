import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me, SearchItem } from "../../shell/model";
import { ScreenBlock, ScreenLayout } from "../../experience/ScreenLayout";
import { useBlockProjection } from "../../experience/block-context";
import { useScreenState } from "../../experience/Navigation";
import { Tabs } from "../../ui/ContentTabs";
import { DataTable } from "../../ui/data";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { Dialog } from "../../ui/overlays";
import { SidePanel } from "../../ui/SidePanel";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { ExportButton } from "../../ui/WorkbookExport";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { State, response } from "../tables/shared";
import { Failure } from "../../ui/Operations";
import { marketplaceAnalytics as t } from "./marketplace-analytics-copy";
import {
  displayCell,
  deltaText,
  replenishQty,
  reportDate,
  reportTime,
  signedMoney,
  type Row,
} from "./marketplace-analytics-model";
import { UrgentMarketplace } from "./UrgentMarketplace";
import "./marketplace-analytics.css";

const Actions = lazy(() => import("./MarketplaceAnalyticsActions"));
type Provider = "wb" | "ozon";
type Snapshot = components["schemas"]["SnapshotOutput"];
type View = Snapshot["view"];
type Spec = Snapshot["columns"][number];
type RowAction = { kind: "shipment" | "task"; row: Row };
const filterKeys = [
  "risk_flag",
  "buy_decision",
  "abcxyz_class",
  "abc_xyz",
  "business_driver",
];
const base = ["platform", "marketplace-analytics"] as const;
const viewSpecs = [
  ["dashboard", t.dashboard],
  ["drivers", t.drivers],
  ["replenishment", t.replenishment],
  ["forecast", t.forecast],
  ["abcxyz", t.abcxyz],
  ["scenarios", t.scenarios],
  ["reconciliation", t.reconciliation],
] as const;

export default function MarketplaceAnalytics({
  me,
  select,
  go,
}: {
  me: Me;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const projection = useBlockProjection();
  const [provider, setProvider] = useScreenState<Provider>(
    "provider",
    (params) => (params.get("provider") === "ozon" ? "ozon" : "wb"),
  );
  const [view, setView] = useScreenState<View>(
    "view",
    (params) =>
      viewSpecs.find(([key]) => key === params.get("view"))?.[0] ?? "dashboard",
  );
  const [day, setDay] = useScreenState(
    "snapshot",
    (params) => params.get("snapshot") ?? "",
  );
  const [method, setMethod] = useState(false);
  const [action, setAction] = useState<RowAction>();
  const actualView =
    (provider === "wb" && view === "scenarios") ||
    (view === "reconciliation" && !me.permissions.includes("integrations.read"))
      ? "dashboard"
      : view;
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...base, me.tenant_id, provider, actualView, day],
    enabled: !projection,
    queryFn: () =>
      response(
        api.GET("/v3/reports/marketplace-analytics/{provider}/snapshot", {
          params: {
            path: { provider },
            query: { view: actualView, snapshot_date: day || undefined },
          },
        }),
      ),
    refetchInterval: (q) => (q.state.data?.queued ? 15_000 : false),
    staleTime: 30_000,
  });
  const recalculate = useMutation({
    mutationFn: () =>
      response(
        api.POST("/v3/reports/marketplace-analytics/{provider}/recompute", {
          params: { path: { provider } },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: base }),
  });
  const data = query.data;
  const openProduct = (row: Row) => {
    if (typeof row.sku_id === "string")
      select({
        id: row.sku_id,
        kind: "product",
        title: String(row.name ?? row.sku_id),
      });
  };
  const renderReport = (
    section: Pick<Snapshot, "rows" | "columns">,
    title: string,
    id: string,
    allowActions = false,
  ) => (
    <MarketplaceTable
      key={id}
      rows={section.rows}
      specs={section.columns}
      title={title}
      id={id}
      labels={data?.labels ?? {}}
      openProduct={openProduct}
      task={
        allowActions && me.permissions.includes("tasks.write")
          ? (row) => setAction({ kind: "task", row })
          : undefined
      }
      shipment={
        allowActions &&
        actualView === "replenishment" &&
        me.permissions.includes("procurement.write")
          ? (row) => {
              if (replenishQty(row, provider))
                setAction({ kind: "shipment", row });
            }
          : undefined
      }
      provider={provider}
    />
  );
  return (
    <ScreenLayout
      page="reports:marketplaces"
      className="stack a16-report"
      data-testid="marketplace-analytics"
    >
      {!projection && (
        <>
          <Toolbar>
            <Tabs
              value={provider}
              onChange={(value) => {
                setProvider(value === "ozon" ? "ozon" : "wb");
                if (value === "wb" && view === "scenarios")
                  setView("dashboard");
                setDay("");
              }}
              items={[
                { value: "wb", label: t.wb },
                { value: "ozon", label: t.ozon },
              ]}
              label={t.provider}
            />
            <Select
              label={t.date}
              value={day || "latest"}
              onChange={(next) => setDay(next === "latest" ? "" : next)}
              options={[
                { value: "latest", label: t.latest },
                ...(data?.dates ?? []).map((d) => ({
                  value: d,
                  label: reportDate(d),
                })),
              ]}
            />
            <span className="grow" />
            {me.permissions.includes("marketplace_reports.sync") && (
              <Button
                onClick={() => recalculate.mutate()}
                disabled={recalculate.isPending || data?.queued}
              >
                {data?.queued ? t.queued : t.recalculate}
              </Button>
            )}
            <ExportButton
              disabled={!data?.computed_at}
              run={async () => {
                const result = await api.GET(
                  "/v3/reports/marketplace-analytics/{provider}/xlsx",
                  {
                    params: {
                      path: { provider },
                      query: {
                        view: actualView,
                        snapshot_date: data?.snapshot_date ?? undefined,
                      },
                    },
                    parseAs: "blob",
                  },
                );
                if (!result.data || !result.response.ok)
                  throw new Error(t.missing);
                return { blob: result.data, response: result.response };
              }}
            />
            <Button onClick={() => setMethod(true)}>{t.how}</Button>
          </Toolbar>
          <Tabs
            value={actualView}
            onChange={(next) =>
              setView(
                viewSpecs.find(([key]) => key === next)?.[0] ?? "dashboard",
              )
            }
            label={t.views}
            items={viewSpecs
              .filter(
                ([key]) =>
                  (key !== "scenarios" || provider === "ozon") &&
                  (key !== "reconciliation" ||
                    me.permissions.includes("integrations.read")),
              )
              .map(([value, label]) => ({ value, label }))}
          />
          {data?.computed_at && data.snapshot_date && (
            <p className="small muted">
              {t.updated} {reportTime(data.computed_at)} · {t.through}{" "}
              {reportDate(data.snapshot_date)}
            </p>
          )}
          <State query={query} />
          <Failure error={recalculate.error} />
          {data?.reason && (
            <EmptyState title={t.missing} reason={data.reason} />
          )}
          {data && actualView === "reconciliation" && (
            <Reconciliation key={provider} data={data} me={me} />
          )}
          {data?.computed_at && actualView !== "reconciliation" && (
            <>
              <MetricGroups data={data} />
              {data.sections.map((section) => (
                <Card key={section.key} title={section.label}>
                  {section.key === "driver_summary" && (
                    <DriverBars rows={section.rows} labels={data.labels} />
                  )}
                  {renderReport(
                    section,
                    section.label,
                    `${provider}.${actualView}.${section.key}`,
                    true,
                  )}
                </Card>
              ))}
              {!["dashboard", "scenarios"].includes(actualView) &&
                renderReport(
                  data,
                  t[actualView],
                  `${provider}.${actualView}`,
                  true,
                )}
            </>
          )}
          <SidePanel
            open={method}
            close={() => setMethod(false)}
            title={t.howTitle}
            description={t.methodology[actualView]}
          >
            <dl className="a16-params">
              {Object.entries(t.params).flatMap(([key, label]) => {
                const value = data?.params[key];
                if (value == null) return [];
                const source =
                  key === "revenue_field"
                    ? (
                        {
                          revenue_operational: t.operationalRevenue,
                          revenue: t.accrualRevenue,
                          buyer_amount: t.buyerRevenue,
                        } as Record<string, string>
                      )[String(value)]
                    : undefined;
                const content = source ?? paramValue(value);
                return [
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{content}</dd>
                  </div>,
                ];
              })}
              {data && (
                <div>
                  <dt>{t.versions}</dt>
                  <dd>{data.params_version}</dd>
                </div>
              )}
              {data?.stock_history_days != null && (
                <div>
                  <dt>{t.stockHistory}</dt>
                  <dd>{data.stock_history_days}</dd>
                </div>
              )}
            </dl>
          </SidePanel>
          {action && (
            <Dialog
              open
              onOpenChange={(open) => {
                if (!open) setAction(undefined);
              }}
              title={action.kind === "shipment" ? t.shipmentPreview : t.task}
              description={
                action.kind === "shipment"
                  ? t.shipmentDescription
                  : t.taskDescription
              }
            >
              <Actions
                action={action}
                provider={provider}
                me={me}
                close={() => setAction(undefined)}
              />
            </Dialog>
          )}
        </>
      )}
      <ScreenBlock id="urgent-replenishment" title={t.urgent}>
        <UrgentMarketplace me={me} go={go} select={select} />
      </ScreenBlock>
    </ScreenLayout>
  );
}

function paramValue(value: unknown): string {
  if (Array.isArray(value)) return value.map(paramValue).join(" / ");
  if (typeof value === "boolean") return value ? t.yes : t.no;
  if (typeof value === "object" && value !== null)
    return Object.entries(value)
      .map(
        ([key, item]) => `${t.paramValues[key] ?? key} · ${paramValue(item)}`,
      )
      .join(" · ");
  return typeof value === "number"
    ? displayCell(value, "number")
    : (t.paramValues[String(value)] ?? String(value));
}

function MarketplaceTable({
  rows,
  specs,
  labels,
  id,
  title,
  openProduct,
  task,
  shipment,
  provider,
}: {
  rows: Row[];
  specs: Spec[];
  labels: Record<string, string>;
  id: string;
  title: string;
  openProduct?: (row: Row) => void;
  task?: (row: Row) => void;
  shipment?: (row: Row) => void;
  provider: Provider;
}) {
  const phone = usePhoneLayout();
  const [filters, setFilters] = useState<Record<string, string>>({});
  const visible = rows.filter((row) =>
    Object.entries(filters).every(([k, v]) => !v || row[k] === v),
  );
  const columns: ColumnDef<Row>[] = [...specs]
    .sort((a, b) => Number(b.key === "name") - Number(a.key === "name"))
    .map((spec) => ({
      id: spec.key,
      accessorFn: (row) => row[spec.key] ?? undefined,
      header: spec.label,
      size: spec.key === "name" ? 310 : spec.kind === "text" ? 165 : 142,
      enableHiding: spec.key !== "name",
      sortUndefined: "last",
      cell: ({ row }) => {
        const value = row.original[spec.key];
        if (spec.key !== "name")
          return (
            <span title={value == null ? t.missingCell : undefined}>
              {spec.key === "next_eta_date" &&
              !value &&
              row.original.inbound_without_eta
                ? t.noEta
                : displayCell(value, spec.kind, labels, spec.key)}
            </span>
          );
        return (
          <div className="a16-row-title">
            {row.original.sku_id && openProduct ? (
              <a
                className="a16-product-link"
                href={`/products/${encodeURIComponent(String(row.original.sku_id))}`}
                onClick={(event) => {
                  if (
                    event.metaKey ||
                    event.ctrlKey ||
                    event.shiftKey ||
                    event.altKey
                  )
                    return;
                  event.preventDefault();
                  openProduct(row.original);
                }}
              >
                {String(value)}
              </a>
            ) : (
              <strong>{String(value ?? t.missing)}</strong>
            )}
            {row.original.sku_id && (task || shipment) && (
              <div className="a16-actions">
                {shipment && replenishQty(row.original, provider) && (
                  <Button onClick={() => shipment(row.original)}>
                    {t.shipment}
                  </Button>
                )}
                {task && (
                  <Button variant="ghost" onClick={() => task(row.original)}>
                    {t.task}
                  </Button>
                )}
              </div>
            )}
          </div>
        );
      },
    }));
  const groupNames = Object.fromEntries(
    specs.map((spec) => [spec.key, spec.group]),
  );
  const phoneFields = [
    "name",
    "recommended_qty",
    "final_recommended_qty",
    "stock_now",
    "days_to_oos",
    "risk_flag",
    "buy_decision",
    "abcxyz_class",
    "abc_xyz",
    "business_driver",
    "units_delta",
    "delta",
    "sales_30d",
    "revenue_30d",
  ];
  const filter = specs.filter((spec) => filterKeys.includes(spec.key));
  return (
    <div className="a16-table">
      <DataTable
        data={visible}
        columns={columns}
        caption={title}
        tableId={`a16.${id}${phone ? ".phone" : ""}`}
        columnGroups={groupNames}
        cellProps={(row, key) =>
          (key === "actual" || key === "expected") &&
          (typeof row[key] === "number" ||
            /^[-+−]?\d[\d\s]*(?:[.,]\d+)?\s*(?:₽|%|шт\.)?$/.test(
              String(row[key]),
            ))
            ? { className: "numeric" }
            : {}
        }
        virtual
        defaultVisible={(keys) =>
          phone
            ? [
                ...new Set([
                  ...phoneFields.filter((key) => keys.includes(key)),
                  ...keys,
                ]),
              ].slice(0, 6)
            : keys
        }
        emptyState={<EmptyState title={t.missing} reason={t.noRows} />}
        toolbar={
          filter.length ? (
            <div className="a16-filters">
              {filter.map(({ key, label }) => {
                const choices = [
                  ...new Set(
                    rows.flatMap((row) =>
                      typeof row[key] === "string" ? [row[key]] : [],
                    ),
                  ),
                ];
                return (
                  <Select
                    key={key}
                    label={label}
                    value={filters[key] || "all"}
                    onChange={(v) =>
                      setFilters({ ...filters, [key]: v === "all" ? "" : v })
                    }
                    options={[
                      { value: "all", label: t.filterAll },
                      ...choices.map((v) => ({
                        value: v,
                        label: labels[v] ?? v,
                      })),
                    ]}
                  />
                );
              })}
            </div>
          ) : undefined
        }
      />
    </div>
  );
}

function MetricGroups({ data }: { data: Snapshot }) {
  return (
    <div className="a16-metric-groups">
      {data.metric_groups.map((group) => (
        <Card key={group.key} title={group.label}>
          <dl className="a16-kpis">
            {group.items.map((item) => (
              <div key={item.key}>
                <dt>{item.label}</dt>
                <dd title={item.value == null ? t.missingCell : undefined}>
                  {displayCell(item.value, item.kind)}
                </dd>
                {item.delta != null && (
                  <dd
                    className="small"
                    data-sign={item.delta < 0 ? "negative" : "positive"}
                  >
                    {deltaText(item.delta, item.delta_unit)}
                  </dd>
                )}
              </div>
            ))}
          </dl>
        </Card>
      ))}
    </div>
  );
}

function DriverBars({
  rows,
  labels,
}: {
  rows: Row[];
  labels: Record<string, string>;
}) {
  const pairs = rows.flatMap((row) =>
    typeof row.delta === "number"
      ? [[String(row.business_driver), row.delta] as const]
      : [],
  );
  const max = Math.max(1, ...pairs.map(([, value]) => Math.abs(value)));
  if (!pairs.length) return <EmptyState title={t.missing} reason={t.noChart} />;
  return (
    <figure className="a16-bars">
      <figcaption>{t.driverBars}</figcaption>
      <ul>
        {pairs.map(([key, value]) => (
          <li key={key}>
            <span>{labels[key] ?? key}</span>
            <span className="a16-bar-track" aria-hidden="true">
              <span
                data-sign={value < 0 ? "negative" : "positive"}
                style={{ inlineSize: `${(Math.abs(value) / max) * 50}%` }}
              />
            </span>
            <strong>{signedMoney(value)}</strong>
          </li>
        ))}
      </ul>
    </figure>
  );
}

const reconciliationSpecs = (fields: [string, string, Spec["kind"]?][]) =>
  fields.map(([key, label, kind]): Spec => ({
    key,
    label,
    kind: kind ?? "text",
    group: "",
  }));
function Reconciliation({ data, me }: { data: Snapshot; me: Me }) {
  const ctl = data.control;
  const client = useQueryClient();
  const [pending, setPending] = useState<{
    sheet_id: string;
    enabled: boolean;
  }>();
  const value = pending ?? ctl;
  const update = useMutation({
    mutationFn: () =>
      response(
        api.PUT("/v3/reports/marketplace-analytics/{provider}/control", {
          params: { path: { provider: data.provider } },
          body: {
            sheet_id: value!.sheet_id.trim(),
            enabled: value!.enabled,
            version: ctl!.version,
          },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: base });
      setPending(undefined);
    },
  });
  const table = (
    key: string,
    title: string,
    rows: Row[],
    specs: Spec[],
    empty: ReactNode,
  ) => (
    <Card title={title}>
      {rows.length ? (
        <MarketplaceTable
          id={`${data.provider}.${key}`}
          rows={rows}
          specs={specs}
          labels={data.labels}
          title={title}
          provider={data.provider}
        />
      ) : (
        <p className="muted">{empty}</p>
      )}
    </Card>
  );
  const sheet: [string, string] = ["sheet", t.sheet];
  const block: [string, string] = ["block", t.section];
  const col: [string, string] = ["column", t.column];
  const columns = new Map(data.columns.map((spec) => [spec.key, spec]));
  const blockName = (value: string) => t.reconciliationBlocks[value] ?? value;
  const columnName = (value: string) => columns.get(value)?.label ?? value;
  const sourceValue = (value: Row[string], kind: string, key: string) => {
    if (
      (kind === "money" ||
        kind === "number" ||
        kind === "percent" ||
        kind === "percent_per_day") &&
      typeof value === "string" &&
      /^[-+]?\d+(?:[.,]\d+)?$/.test(value)
    )
      value = Number(value.replace(",", "."));
    return displayCell(value, kind, data.labels, key);
  };
  const error = ctl?.last_error;
  return (
    <>
      {ctl && value && (
        <Card title={t.reconciliation}>
          {ctl.last_run_at && (
            <p>
              {t.lastRun} {reportTime(ctl.last_run_at)}
            </p>
          )}
          {!ctl.enabled && <p>{t.disabled}</p>}
          {error && (
            <p role="status">
              {error === "source_pending"
                ? t.loadingSheet
                : error === "snapshot_date_mismatch"
                  ? t.wrongDate
                  : error === "invalid_workbook"
                    ? t.invalidWorkbook
                    : error === "source_access_required"
                      ? t.accessRequired
                      : t.failed}
            </p>
          )}
          {me.permissions.includes("integrations.write") && (
            <form
              className="a16-filters"
              onSubmit={(e) => {
                e.preventDefault();
                update.mutate();
              }}
            >
              <Input
                label={t.googleId}
                value={value.sheet_id}
                required
                maxLength={120}
                onChange={(e) =>
                  setPending({ ...value, sheet_id: e.target.value })
                }
              />
              <Checkbox
                label={t.checkGoogle}
                checked={value.enabled}
                onChange={(enabled) => setPending({ ...value, enabled })}
              />
              <Button type="submit" disabled={!pending || update.isPending}>
                {t.save}
              </Button>
            </form>
          )}
          <Failure error={update.error} />
        </Card>
      )}
      {data.computed_at && (
        <>
          {table(
            "matches",
            t.columnMatches,
            (data.matches ?? []).map((row) => ({
              ...row,
              block: blockName(row.block),
              column: columnName(row.column),
            })),
            reconciliationSpecs([
              sheet,
              block,
              col,
              ["matched", t.matched, "number"],
              ["checked", t.checked, "number"],
              ["ratio", t.share, "percent"],
            ]),
            t.missing,
          )}
          {table(
            "differences",
            t.differences,
            (data.differences ?? []).map((row) => {
              const kind =
                row.block === "dynamics"
                  ? "percent"
                  : (columns.get(row.column)?.kind ?? "text");
              return {
                ...row,
                block: blockName(row.block),
                column: columnName(row.column),
                actual: sourceValue(row.actual, kind, row.column),
                expected: sourceValue(row.expected, kind, row.column),
              };
            }),
            reconciliationSpecs([
              sheet,
              block,
              ["sku", t.sku],
              col,
              ["actual", t.actual],
              ["expected", t.expected],
              ["difference", t.difference, "number"],
            ]),
            t.noneDifferences,
          )}
          {table(
            "missing",
            t.missingRows,
            (data.missing ?? []).map((r) => ({
              ...r,
              block: blockName(r.block),
              missing_in:
                r.missing_in === "sheet" ? t.missingSheet : t.missingPlatform,
            })),
            reconciliationSpecs([
              sheet,
              block,
              ["sku", t.sku],
              ["name", t.sku],
              ["missing_in", t.missingIn],
              ["reason", t.missingReason],
            ]),
            t.noneMissing,
          )}
        </>
      )}
    </>
  );
}
