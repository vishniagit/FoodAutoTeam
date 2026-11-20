import { effectiveRoles } from "../../shell/model";
import { responseEvidence } from "../../ui/BlockMenu-model";
import Select from "./ReportSelect";
import { useState } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  LayoutDashboard,
  Table2,
  ChartLine,
  ChartColumn,
  Hash,
  Columns3,
} from "lucide-react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useScreenState } from "../../experience/Navigation";
import {
  Button,
  Input,
  Toolbar,
  EmptyState,
  Card,
  Badge,
} from "../../ui/primitives";
import { response, State, Failure } from "../tables/shared";
import { r } from "./copy";
import { u } from "./ui-copy";
import {
  canEdit,
  reportKey,
  type Document,
  type Widget,
  type Kind,
} from "./model";
import {
  layoutColumns,
  layoutToWidgets,
  widgetsToLayout,
  widgetId,
} from "./dashboard-model";
import { loadDashboard } from "./dashboard-api";
import {
  periodSummary,
  rulePeriod,
  validPeriod,
  type Period,
} from "./period-model";
import PeriodControl from "./PeriodControl";
import ReportResult from "./ReportResult";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { ExportButton, PrintArea, PrintButton } from "./ExportPrint";

const icons = {
  table: Table2,
  pivot: Columns3,
  line: ChartLine,
  bar: ChartColumn,
  kpi: Hash,
  waterfall: ChartColumn,
};
function KindIcon({ kind }: { kind: string | null | undefined }) {
  const Icon = icons[kind as keyof typeof icons] ?? LayoutDashboard;
  return (
    <Icon
      size={20}
      aria-label={r.kinds[kind as keyof typeof r.kinds] ?? r.report}
    />
  );
}
export default function Dashboards({
  me,
  reports,
  go,
}: {
  me: Me;
  reports: Document[];
  go: (path: string) => void;
}) {
  const client = useQueryClient();
  const [id, setId] = useScreenState(
    "dashboard",
    (params) => params.get("dashboard") ?? "",
  );
  const [newName, setNewName] = useState(u.newDashboardName as string);
  const [creating, setCreating] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const list = useQuery({
    queryKey: [...reportKey, "dashboards"],
    queryFn: () => response(api.GET("/v3/dashboards")),
    staleTime: 30_000,
  });
  const starters = useQuery({
    queryKey: [...reportKey, "dashboard-starters"],
    queryFn: () => response(api.GET("/v3/dashboards/starters")),
    staleTime: 30_000,
  });
  const selected = list.data?.items.find((doc) => doc.id === id);
  async function create(key?: string) {
    setBusy(true);
    setError("");
    try {
      const saved = key
        ? await response(
            api.POST("/v3/dashboards/starters/{key}", {
              params: { path: { key } },
            }),
          )
        : await response(
            api.POST("/v3/dashboards", {
              body: {
                name: newName,
                widgets: [],
                period: rulePeriod("last_30_days"),
                acl: { read: [], write: [] },
              },
            }),
          );
      await client.invalidateQueries({ queryKey: reportKey });
      setId(saved.id);
      setCreating(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : r.empty);
    } finally {
      setBusy(false);
    }
  }
  if (selected)
    return (
      <Dashboard
        key={selected.id}
        document={selected}
        reports={reports}
        writable={canEdit(selected, me)}
        owner={selected.owner === me.id || effectiveRoles(me).includes("admin")}
        back={() => setId("")}
        go={go}
      />
    );
  return (
    <div className="stack r3-dashboard-list">
      <Toolbar>
        <h2>{r.dashboards}</h2>
        <span className="grow" />
        {me.permissions.includes("reports.write") && (
          <Button onClick={() => setCreating(!creating)}>
            {u.newDashboard}
          </Button>
        )}
      </Toolbar>
      {creating && (
        <div className="row">
          <Input
            label={r.dashboardName}
            maxLength={200}
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <Button
            variant="primary"
            disabled={busy || !newName.trim()}
            onClick={() => void create()}
          >
            {r.createDashboard}
          </Button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <State query={list} />
      {list.data?.items.length === 0 && (
        <EmptyState title={u.emptyDashboards} reason={u.noWidgets} />
      )}
      <div className="p89-report-list">
        {list.data?.items.map((doc) => (
          <Card key={doc.id}>
            <button className="p89-report-open" onClick={() => setId(doc.id)}>
              <strong>{doc.name}</strong>
              <span className="small muted">
                {periodSummary(doc.period)} · {u.widgets}:{" "}
                {doc.widgets?.length ?? 0}
              </span>
              <span className="r3-preview-icons">
                {doc.widgets?.slice(0, 8).map((widget, i) => (
                  <KindIcon
                    key={i}
                    kind={
                      widget.kind ??
                      reports.find((report) => report.id === widget.report_id)
                        ?.kind
                    }
                  />
                ))}
              </span>
            </button>
            <p className="small muted r3-author" title={doc.owner}>
              {u.author}: {doc.owner === me.id ? u.you : doc.owner}
            </p>
          </Card>
        ))}
      </div>
      <h2>{u.starters}</h2>
      <State query={starters} />
      <div className="p89-report-list">
        {starters.data?.items.map((starter) => (
          <Card key={starter.key} title={starter.name}>
            <div className="stack">
              <p className="muted small">{starter.description}</p>
              <span className="small">
                {u.widgets}: {starter.widgets}
              </span>
              {me.permissions.includes("reports.write") && (
                <Button
                  variant="primary"
                  disabled={busy}
                  onClick={() => void create(starter.key)}
                >
                  {r.createDashboard}
                </Button>
              )}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
export function Dashboard({
  document,
  reports,
  writable,
  owner,
  back,
  go,
}: {
  document: Document;
  reports: Document[];
  writable: boolean;
  owner: boolean;
  back: () => void;
  go: (path: string) => void;
}) {
  const client = useQueryClient();
  const [base, setBase] = useState(document);
  const [widgets, setWidgets] = useState<Widget[]>(document.widgets ?? []);
  const [blocks, setBlocks] = useState(() =>
    widgetsToLayout(document.widgets ?? []),
  );
  const [name, setName] = useState(document.name);
  const [period, setPeriod] = useState<Period | null>(document.period ?? null);
  const [access, setAccess] = useState(
    document.acl.read?.length ? "team" : "private",
  );
  const [reportId, setReportId] = useState("");
  const [editing, setEditing] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [conflict, setConflict] = useState(false);
  const data = useQuery({
    queryKey: [...reportKey, "dashboard-data", base.id, base.version, period],
    queryFn: () => loadDashboard(base.id, period),
    enabled: validPeriod(period),
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const sources = [
    ...new Set(
      data.data?.widgets.flatMap((widget) =>
        widget.result ? [widget.result.source] : [],
      ) ?? [],
    ),
  ];
  const catalogs = useQueries({
    queries: sources.map((source) => ({
      queryKey: [...reportKey, "catalog", source],
      queryFn: () =>
        response(
          api.GET("/v3/reports/catalog", { params: { query: { source } } }),
        ),
      staleTime: 60_000,
    })),
  });
  const dirty =
    name !== base.name ||
    JSON.stringify(widgets) !== JSON.stringify(base.widgets ?? []) ||
    JSON.stringify(blocks) !==
      JSON.stringify(widgetsToLayout(base.widgets ?? [])) ||
    JSON.stringify(period) !== JSON.stringify(base.period ?? null) ||
    access !== (base.acl.read?.length ? "team" : "private");
  function apply(saved: Document) {
    setBase(saved);
    setName(saved.name);
    setWidgets(saved.widgets ?? []);
    setBlocks(widgetsToLayout(saved.widgets ?? []));
    setPeriod(saved.period ?? null);
    setAccess(saved.acl.read?.length ? "team" : "private");
    setConflict(false);
    setError("");
  }
  const update = (index: number, patch: Partial<Widget>) =>
    setWidgets((old) =>
      old.map((widget, i) => (i === index ? { ...widget, ...patch } : widget)),
    );
  async function save() {
    setBusy(true);
    setError("");
    try {
      const saved = await response(
        api.PUT("/v3/dashboards/{identity}", {
          params: { path: { identity: base.id } },
          body: {
            name,
            widgets: layoutToWidgets(widgets, blocks),
            period,
            version: base.version,
            acl: owner
              ? access === "team"
                ? {
                    read: ["head", "marketplace_manager", "designer"],
                    write: ["head"],
                  }
                : { read: [], write: [] }
              : base.acl,
          },
        }),
      );
      apply(saved);
      setEditing(false);
      await client.invalidateQueries({
        queryKey: [...reportKey, "dashboards"],
      });
    } catch (e) {
      if (e instanceof Failure && e.status === 409) {
        setConflict(true);
        setError(u.conflict);
      } else setError(e instanceof Error ? e.message : r.empty);
    } finally {
      setBusy(false);
    }
  }
  async function reload() {
    setBusy(true);
    try {
      apply(
        await response(
          api.GET("/v3/dashboards/{identity}", {
            params: { path: { identity: base.id } },
          }),
        ),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : r.empty);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack r3-dashboard" data-dashboard-id={base.id}>
      <Toolbar>
        <Button
          onClick={() => {
            if (!dirty || window.confirm(u.discarded)) back();
          }}
        >
          {u.backDashboards}
        </Button>
        <h2>{base.name}</h2>
        <span className="grow" />
        {writable && !editing && (
          <Button onClick={() => setEditing(true)}>{u.edit}</Button>
        )}
        {writable && (editing || dirty) && (
          <Button
            variant="primary"
            disabled={
              busy ||
              !name.trim() ||
              !validPeriod(period) ||
              widgets.some((w) => !validPeriod(w.period)) ||
              conflict
            }
            onClick={() => void save()}
          >
            {r.saveDashboard}
          </Button>
        )}
        {editing && (
          <Button
            disabled={busy}
            onClick={() => {
              apply(base);
              setEditing(false);
            }}
          >
            {u.cancel}
          </Button>
        )}
        <ExportButton
          label={u.export}
          disabled={dirty || !widgets.length}
          run={() =>
            response(
              api.POST("/v3/dashboards/{identity}/export", {
                params: {
                  path: { identity: base.id },
                  query: { view: "visible" },
                },
              }),
            )
          }
        />
        <PrintButton disabled={!widgets.length} />
      </Toolbar>
      <PeriodControl
        value={period}
        label={r.dashboardPeriod}
        inherit={u.reportPeriods}
        onChange={setPeriod}
      />
      {editing && (
        <Card>
          <div className="stack">
            <Input
              label={r.dashboardName}
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            {owner && (
              <Select
                label={r.access}
                value={access}
                onChange={setAccess}
                options={[
                  { value: "private", label: r.private },
                  { value: "team", label: r.team },
                ]}
              />
            )}
            <Toolbar>
              <Select
                label={r.report}
                value={reportId || "none"}
                onChange={(value) => setReportId(value === "none" ? "" : value)}
                options={[
                  { value: "none", label: r.report },
                  ...reports
                    .filter((doc) => !!doc.query)
                    .map((doc) => ({ value: doc.id, label: doc.name })),
                ]}
              />
              <Button
                disabled={!reportId || widgets.length >= 24}
                onClick={() => {
                  const index = widgets.length;
                  setWidgets((old) => [
                    ...old,
                    { report_id: reportId, x: 0, y: 0, width: 6, height: 4 },
                  ]);
                  setBlocks((old) => [
                    ...old,
                    {
                      id: widgetId(index),
                      width: "half",
                      hidden: false,
                      collapsed: false,
                    },
                  ]);
                }}
              >
                {r.addWidget}
              </Button>
              <Button
                onClick={() => {
                  if (!dirty || window.confirm(u.discarded))
                    go("/reports?tab=builder");
                }}
              >
                {r.new}
              </Button>
            </Toolbar>
            <p className="small muted">{u.limitWidgets}</p>
            <Button
              variant="danger"
              disabled={busy}
              onClick={async () => {
                if (!window.confirm(u.confirmDashboard)) return;
                setBusy(true);
                try {
                  await response(
                    api.DELETE("/v3/dashboards/{identity}", {
                      params: { path: { identity: base.id } },
                      body: { version: base.version },
                    }),
                  );
                  await client.invalidateQueries({
                    queryKey: [...reportKey, "dashboards"],
                  });
                  back();
                } catch (e) {
                  setError(e instanceof Error ? e.message : r.empty);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {r.remove}
            </Button>
          </div>
        </Card>
      )}
      {dirty && (
        <p role="status" className="small muted">
          {u.savePreview}
        </p>
      )}
      {error && (
        <div role="alert">
          <p>{error}</p>
          {conflict && (
            <Button disabled={busy} onClick={() => void reload()}>
              {u.reload}
            </Button>
          )}
        </div>
      )}
      <State query={data} />
      {!widgets.length && (
        <EmptyState title={r.addWidget} reason={u.noWidgets} />
      )}
      <PrintArea
        title={name}
        period={periodSummary(period)}
        calculatedAt={data.dataUpdatedAt}
      >
        <ScreenLayout
          page={`dashboard:${base.id}`}
          layout={{
            blocks,
            onChange: setBlocks,
            editing,
            columns: layoutColumns(widgets, blocks),
            SelectComponent: Select,
            widthOptions: u.columnWidths.map((label, index) => ({
              value: String(index + 1),
              label,
            })),
            onWidthChange: (id, width) => {
              const index = Number(id.split(":")[1]);
              const next = widgets.map((widget, i) =>
                i === index ? { ...widget, width } : widget,
              );
              setWidgets(next);
              const block = widgetsToLayout(next).find(
                (block) => block.id === id,
              )!;
              setBlocks((old) =>
                old.map((item) =>
                  item.id === id ? { ...item, width: block.width } : item,
                ),
              );
            },
          }}
        >
          {widgets.map((widget, i) => {
            const result = data.data?.widgets.find(
              (item) => item.index === i && item.report_id === widget.report_id,
            );
            const title =
              widget.title ||
              result?.name ||
              reports.find((doc) => doc.id === widget.report_id)?.name ||
              r.report;
            const sourceIndex = sources.indexOf(result?.result?.source ?? "");
            const catalog = catalogs[sourceIndex];
            return (
              <ScreenBlock key={widgetId(i)} id={widgetId(i)} title={title}
                href={`/reports/${encodeURIComponent(widget.report_id)}`}
                evidence={responseEvidence(result?.result, result?.period ? periodSummary(result.period) : periodSummary(period))}>
                <article className="p89-widget stack" data-widget-index={i}>
                  <Toolbar>
                    <KindIcon kind={widget.kind ?? result?.kind} />
                    <h3>{title}</h3>
                    {widget.period &&
                      widget.period.relative !== "dashboard" && (
                        <Badge>{u.ownPeriod}</Badge>
                      )}
                  </Toolbar>
                  {editing && (
                    <div className="stack r3-widget-settings">
                      <Input
                        label={u.title}
                        maxLength={200}
                        value={widget.title ?? ""}
                        onChange={(e) =>
                          update(i, { title: e.target.value || null })
                        }
                      />
                      <Select
                        label={r.view}
                        value={widget.kind ?? "inherit"}
                        onChange={(value) =>
                          update(i, {
                            kind: value === "inherit" ? null : (value as Kind),
                          })
                        }
                        options={[
                          { value: "inherit", label: u.inheritedKind },
                          ...Object.entries(r.kinds).map(([value, label]) => ({
                            value,
                            label,
                          })),
                        ]}
                      />
                      <PeriodControl
                        label={r.period}
                        value={widget.period ?? null}
                        inherit={u.inherited}
                        onChange={(period) => update(i, { period })}
                      />
                      <Button
                        onClick={() => {
                          setWidgets((old) =>
                            old.filter((_, index) => index !== i),
                          );
                          setBlocks((old) =>
                            old
                              .filter((b) => b.id !== widgetId(i))
                              .map((b) => {
                                const index = Number(b.id.split(":")[1]);
                                return {
                                  ...b,
                                  id: widgetId(index > i ? index - 1 : index),
                                };
                              }),
                          );
                        }}
                      >
                        {r.removeWidget}
                      </Button>
                    </div>
                  )}
                  {result?.period && (
                    <p className="small muted">
                      {periodSummary(result.period)}
                    </p>
                  )}
                  {result?.error ? (
                    <p role="alert">{result.error.detail}</p>
                  ) : result?.result ? (
                    <>
                      {result.result.source === "system" && <SourceFreshness kinds={["sales", "finance"]}
                        providers={reports.find((doc) => doc.id === widget.report_id)?.query?.filters?.provider?.map(String)} />}
                      {catalog && <State query={catalog} />}
                      {catalog?.data && (
                        <ReportResult
                          chartId={`dashboard.${base.id}.${i}.${widget.kind ?? result.kind}`}
                          data={result.result}
                          catalog={catalog.data}
                          kind={widget.kind ?? result.kind}
                          previewRows={5}
                          reportQuery={
                            reports.find((doc) => doc.id === widget.report_id)
                              ?.query ?? undefined
                          }
                        />
                      )}
                    </>
                  ) : (
                    <p className="small muted">{u.loadingWidget}</p>
                  )}
                  <Button asChild variant="ghost">
                    <a
                      href={`/reports/${encodeURIComponent(widget.report_id)}`}
                    >
                      {u.openReport}
                    </a>
                  </Button>
                </article>
              </ScreenBlock>
            );
          })}
        </ScreenLayout>
      </PrintArea>
    </div>
  );
}
