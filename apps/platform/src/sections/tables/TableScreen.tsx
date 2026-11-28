import { ExplainValue } from "../../explain/ExplainValue";
import { useExplain } from "../../explain/context";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { snapshotPeriod } from "../../explain/operational";
import type { ExplainRequest } from "../../explain/model";
import { effectiveRoles } from "../../shell/model";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { downloadBlockWorkbook } from "../../ui/BlockMenu-export";
import { BlockMenu } from "../../ui/BlockMenu";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { FormSection } from "../../ui/primitives";
import { a9 } from "../../i18n/a9";
import { AIError, AIState, aiResponse } from "../ai-data/job";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { MoreHorizontal } from "lucide-react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Input,
  Select,
  Skeleton,
  Toolbar,
  Badge,
  EmptyState,
} from "../../ui/primitives";
import { Dialog, Menu } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { Kanban } from "../../ui/data";
import { date } from "../../lib/format";
import { t, t21 } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import { BulkBar, BulkConfirm } from "../../ui/BulkBar";
import { p24 } from "../../i18n/p24";
import {
  canWrite,
  display,
  parseCell,
  photoUrl,
  tableKey,
  type Column,
  type Detail,
  type Edit,
  type Filter,
  type Row,
  type Sort,
  valueType,
} from "./model";
import {
  Data,
  detailMessage,
  Failure,
  response,
  State,
  useAction,
} from "./shared";
import ColumnDialog from "./ColumnDialog";
import AIReview, { type Decision } from "./AIReview";
import SourceBar from "./SourceBar";
import CoachMarks from "./CoachMarks";
import { FRESH_KEY } from "./TemplateGallery";
import { t24 } from "../../i18n/t24";
import AIConfirmation from "../reports/AIConfirmation";
import LayoutTools from "./LayoutTools";
import RowCards from "./RowCards";
import { gridEntries, orderedColumns, type Summary } from "./adaptive";
import { useView } from "./useView";
import { useWorkspace } from "./useWorkspace";
const TableChart = lazy(() => import("./TableChart"));
const Grid = lazy(() => import("./LiveGrid"));
type Rows = components["schemas"]["RowsPage"];
const roles = ["head", "marketplace_manager", "designer", "viewer"];
export default function TableScreen({
  id,
  me,
  go,
}: {
  id: string;
  me: Me;
  go: (path: string) => void;
}) {
  const workspace = useWorkspace();
  const query = useQuery({
    queryKey: [...tableKey, id, "detail"],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    staleTime: 30_000,
  });
  return (
    <BlockMenu kind="table">
      <div
        ref={workspace.ref}
        className={`stack p89-tables p26-screen ${workspace.fullscreen ? "p26-fullscreen" : ""}`}
        data-testid="table-screen"
      >
        <Toolbar>
          <Button onClick={() => go("/tables")}>{t.back}</Button>
        </Toolbar>
        <State query={query} />
        {query.data && (
          <Content key={id} table={query.data} me={me} workspace={workspace} />
        )}
      </div>
    </BlockMenu>
  );
}
function Content({
  table,
  me,
  workspace,
}: {
  table: Detail;
  me: Me;
  workspace: ReturnType<typeof useWorkspace>;
}) {
  const id = table.id,
    writable = canWrite(table, me),
    client = useQueryClient();
  const action = useAction([...tableKey, id]);
  // T24: a read-only system source keeps personal views for anyone who may write tables.
  const viewsWritable =
    writable || (table.source_kind === "system" && me.permissions.includes("tables.write"));
  const savedView = useView(table, me.id, viewsWritable);
  const [fresh] = useState(() => {
    try {
      const value = sessionStorage.getItem(FRESH_KEY) === id;
      if (value) sessionStorage.removeItem(FRESH_KEY);
      return value;
    } catch {
      return false;
    }
  });
  const [screen, setScreen] = useState<HTMLDivElement | null>(null);
  const template = (table.binding as { template?: string } | null)?.template;
  const { draft, layout, viewId } = savedView;
  const {
    kind = "grid",
    name: viewName,
    filters = [],
    sorts = [],
    group_by: groupValue,
  } = draft;
  const group = groupValue ?? "";
  const setKind = (kind: string) =>
    savedView.update({
      kind: kind as typeof draft.kind,
      ...(kind === "grid"
        ? { layout: { ...layout, narrow_kind: "grid" } }
        : {}),
    });
  const setViewName = (name: string) => savedView.update({ name });
  const setFilters = (filters: Filter[]) => {
    loadTarget.current = 0;
    savedView.update({ filters });
  };
  const setSorts = (sorts: Sort[]) => {
    loadTarget.current = 0;
    savedView.update({ sorts });
  };
  const setGroup = (group_by: string) =>
    savedView.update({
      group_by: group_by || null,
      layout: { ...layout, collapsed_groups: [] },
    });
  const photo = layout.photo_column ?? "";
  const setPhoto = (photo_column: string) =>
    savedView.updateLayout({ photo_column: photo_column || null });
  const [autoSize, setAutoSize] = useState(0);
  const [advanced, setAdvanced] = useState(false),
    [extra, setExtra] = useState(false);
  const [column, setColumn] = useState<Column | null | undefined>(undefined),
    [selected, setSelected] = useState<string[]>([]),
    [aiColumn, setAiColumn] = useState("");
  const [aiSelection, setAiSelection] = useState<
    components["schemas"]["AIRun"] | null
  >(null);
  const [aiScope, setAiScope] = useState<
      "sample" | "empty" | "stale" | "selected"
    >("sample"),
    [launch, setLaunch] = useState(""),
    [deciding, setDeciding] = useState(false);
  const [aiEstimate, setAiEstimate] = useState<
    components["schemas"]["TableAIEstimate"] | null
  >(null);
  const [removeOpen, setRemoveOpen] = useState(false);
  const [mobileTools, setMobileTools] = useState(false);
  const [history, setHistory] = useState(false),
    [cell, setCell] = useState<{ row: Row; column: Column } | null>(null),
    [cellOnly, setCellOnly] = useState(false),
    [settings, setSettings] = useState(false);
  const [saving, setSaving] = useState(0),
    [writeError, setWriteError] = useState("");
  const queue = useRef<Promise<void>>(Promise.resolve());
  const loadTarget = useRef(0);
  const [onlyAttention, setOnlyAttention] = useState(false);
  const rowsKey = [...tableKey, id, "rows", filters, sorts, onlyAttention];
  const rowsQuery = useInfiniteQuery({
    queryKey: rowsKey,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      response(
        api.GET("/v3/tables/{identity}/rows", {
          params: {
            path: { identity: id },
            query: {
              limit: 500,
              cursor: pageParam,
              filters: JSON.stringify(filters),
              sorts: JSON.stringify(sorts),
              only_attention: onlyAttention,
            },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 30_000,
    // The shell invalidates this query on table_changed. Polling every loaded
    // cursor page would repeatedly transfer all 10k rows while the user edits.
    retry: false,
  });
  useEffect(() => {
    if (rowsQuery.error instanceof Failure && rowsQuery.error.status === 409)
      void client.resetQueries({ queryKey: [...tableKey, id, "rows"] });
  }, [client, id, rowsQuery.error]);
  const runs = useInfiniteQuery({
    enabled: table.columns.some((column) => column.type === "ai"),
    queryKey: [...tableKey, id, "runs"],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      response(
        api.GET("/v3/tables/{identity}/ai-runs", {
          params: {
            path: { identity: id },
            query: { limit: 500, cursor: pageParam },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // Poll only while cells are queued or running; otherwise table events refresh it.
    refetchInterval: (query) =>
      query.state.data?.pages.some((p) =>
        p.items.some((r) => ["queued", "running"].includes(r.status)),
      )
        ? 4000
        : false,
  });
  const historyQuery = useQuery({
    queryKey: [...tableKey, id, "history", cellOnly ? cell?.row.id : null],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}/history", {
          params: {
            path: { identity: id },
            query: { row_id: cellOnly ? cell?.row.id : undefined, limit: 500 },
          },
        }),
      ),
    enabled: history,
  });
  const rows = useMemo(
    () => rowsQuery.data?.pages.flatMap((p) => p.items) ?? [],
    [rowsQuery.data],
  );
  const showExplain = useExplain();
  const aggregateRequest = (operation: "count" | "sum" | "avg", column?: string, groupKey?: string): ExplainRequest => ({
    source: "ai_table", metric: "aggregate", period: snapshotPeriod(),
    filters: { table_id: id, view_id: view?.id, filters, group_by: group ? [group] : [], column, operation },
    path: group && groupKey !== undefined ? [{ dimension: group, key: groupKey }] : [],
  });
  const runItems = useMemo(
    () => runs.data?.pages.flatMap((p) => p.items) ?? [],
    [runs.data],
  );
  const pendingCells = useMemo(
    () =>
      new Map(
        runItems
          .filter((r) => ["queued", "running", "deferred"].includes(r.status))
          .map((r) => [`${r.row_id}:${r.column_id}`, r.status]),
      ),
    [runItems],
  );
  const view = table.views.find((v) => v.id === viewId);
  const columns = useMemo(() => {
    const hidden = new Set(
      draft.hidden_columns ??
        table.columns.filter((c) => c.hidden).map((c) => c.key),
    );
    return orderedColumns(table.columns, layout.column_order)
      .filter((c) => !hidden.has(c.key))
      .map((c) => ({ ...c, width: draft.column_widths?.[c.key] ?? c.width }));
  }, [
    table.columns,
    draft.hidden_columns,
    draft.column_widths,
    layout.column_order,
  ]);
  const summary = useQuery<Summary>({
    queryKey: [...tableKey, id, "summary", filters, group],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}/summary", {
          params: {
            path: { identity: id },
            query: {
              filters: JSON.stringify(filters),
              group_by: group || undefined,
            },
          },
        }),
      ),
    enabled: kind !== "chart" || layout.summary !== "none" || !!group,
    staleTime: 30_000,
  });
  const entries = useMemo(
    () => gridEntries(rows, group, summary.data, layout.collapsed_groups),
    [rows, group, summary.data, layout.collapsed_groups],
  );
  const toggleGroup = (key: string) =>
    savedView.updateLayout({
      collapsed_groups: layout.collapsed_groups.includes(key)
        ? layout.collapsed_groups.filter((v) => v !== key)
        : [...layout.collapsed_groups, key],
    });
  const options = table.columns.map((c) => ({ value: c.key, label: c.title }));
  const aiColumns = table.columns.filter((c) => c.type === "ai"),
    aiKey = aiColumn || aiColumns[0]?.key;
  const aiConfig = (aiColumns.find((c) => c.key === aiKey)?.config ?? {}) as {
    instruction?: string;
    prompt?: string;
    inputs?: string[];
  };
  const aiRule = aiConfig.instruction || aiConfig.prompt || "";
  const aiInputs = (aiConfig.inputs ?? [])
    .map((key) => table.columns.find((c) => c.key === key)?.title ?? key)
    .join(", ");
  const loadMore = () => {
    if (rowsQuery.hasNextPage) {
      loadTarget.current = Math.max(loadTarget.current, rows.length + 1);
      if (!rowsQuery.isFetching)
        void rowsQuery.fetchNextPage({ cancelRefetch: false });
    }
  };
  // A view autosave or concurrent edit can invalidate the cursor while a page
  // is in flight. Keep the user's load intent through that reset/refetch.
  const {
    hasNextPage: moreRows,
    isPending: rowsPending,
    isFetching: rowsFetching,
    isError: rowsFailed,
    fetchNextPage,
  } = rowsQuery;
  useEffect(() => {
    if (rows.length >= loadTarget.current || (!moreRows && !rowsPending))
      loadTarget.current = 0;
    else if (!rowsFetching && !rowsFailed && moreRows)
      void fetchNextPage({ cancelRefetch: false });
  }, [
    rows.length,
    moreRows,
    rowsPending,
    rowsFetching,
    rowsFailed,
    fetchNextPage,
  ]);
  function chooseView(identity: string) {
    loadTarget.current = 0;
    setSelected([]);
    savedView.choose(identity);
  }
  function write(edits: Edit[]) {
    if (!edits.length || !writable) return;
    setSaving((v) => v + 1);
    setWriteError("");
    queue.current = queue.current.then(async () => {
      const current =
        client
          .getQueryData<InfiniteData<Rows>>(rowsKey)
          ?.pages.flatMap((p) => p.items) ?? [];
      try {
        if (edits.length > 2000) throw new Error(t.blockLimit);
        const result = await response(
          api.PATCH("/v3/tables/{identity}/cells", {
            params: { path: { identity: table.id } },
            body: {
              edits: edits.map((edit) => ({
                ...edit,
                version:
                  current.find((r) => r.id === edit.row_id)?.version ?? 1,
              })),
            },
          }),
        );
        const changed = new Map(result.items.map((r) => [r.id, r]));
        client.setQueryData<InfiniteData<Rows>>(rowsKey, (old) =>
          old
            ? {
                ...old,
                pages: old.pages.map((p) => ({
                  ...p,
                  version: result.version,
                  items: p.items.map((r) => changed.get(r.id) ?? r),
                })),
              }
            : old,
        );
        await client.invalidateQueries({ queryKey: [...tableKey, id] });
        const change = result.change_id;
        if (edits.length > 1 && change)
          toast.success(t21.saved, {
            action: { label: t21.undo, onClick: () => void undo(change) },
          });
      } catch (e) {
        const message = e instanceof Error ? e.message : t.failed;
        setWriteError(message);
        toast.error(message);
        if (e instanceof Failure && e.status === 409) {
          await client.resetQueries({ queryKey: [...tableKey, id, "rows"] });
          await client.invalidateQueries({ queryKey: [...tableKey, id] });
        }
      } finally {
        setSaving((v) => v - 1);
      }
    });
  }
  const saveView = savedView.save;
  function resize(col: Column, width: number) {
    savedView.update({
      column_widths: { ...draft.column_widths, [col.key]: Math.round(width) },
      layout: { ...layout, width_mode: "manual" },
    });
  }
  const launchRuns = runItems.filter((r) => launch && r.launch_id === launch),
    launchFinished = launchRuns.filter(
      (r) => !["queued", "running", "deferred"].includes(r.status),
    ).length;
  async function undo(change_id: string) {
    const result = await api.POST("/v3/tables/{identity}/undo", {
      params: { path: { identity: id } },
      body: { change_id },
    });
    if (!result.response.ok || !result.data) {
      toast.error(detailMessage(result.error));
      return;
    }
    const data = result.data;
    toast.success(
      t21.undone(data.reverted + data.restored_rows + data.removed_rows) +
        (data.conflicts?.length
          ? ". " + t21.undoConflicts(data.conflicts.length)
          : ""),
    );
    await client.invalidateQueries({ queryKey: [...tableKey, id] });
  }
  async function decide(target: Decision, decision: "accepted" | "rejected") {
    setDeciding(true);
    try {
      const result = await api.POST("/v3/tables/{identity}/ai-runs/accept", {
        params: { path: { identity: id } },
        body: { ...target, decision },
      });
      if (!result.response.ok || !result.data) {
        toast.error(detailMessage(result.error));
        return;
      }
      const data = result.data;
      const text =
        (decision === "accepted" ? t21.accepted : t21.rejected)(
          data.items.length,
        ) +
        (data.conflicts?.length
          ? ". " + t21.conflicts(data.conflicts.length)
          : "");
      const change = data.change_id;
      if (decision === "accepted" && change && data.items.length)
        toast.success(text, {
          action: { label: t21.undo, onClick: () => void undo(change) },
        });
      else toast.success(text);
      await client.invalidateQueries({ queryKey: [...tableKey, id] });
    } finally {
      setDeciding(false);
    }
  }
  const viewControls = (
    <>
      <Select
        label={t.view}
        value={viewId || "default"}
        onChange={(v) => chooseView(v === "default" ? "" : v)}
        options={[
          { value: "default", label: t.newView },
          ...table.views.map((v) => ({ value: v.id, label: v.name })),
        ]}
      />
      <Tabs
        value={kind}
        onChange={setKind}
        items={[
          { value: "grid", label: t.grid },
          { value: "kanban", label: t.kanban },
          { value: "gallery", label: t.gallery },
          { value: "chart", label: chartCopy.chartsTab },
        ]}
      />
    </>
  );
  const layoutTools = (
    <LayoutTools
      columns={table.columns}
      draft={draft}
      layout={layout}
      update={savedView.update}
      change={savedView.updateLayout}
      fullscreen={workspace.fullscreen}
      toggle={workspace.toggle}
      narrow={workspace.narrow}
      autoSize={() => {
        savedView.updateLayout({ width_mode: "content" });
        setAutoSize((n) => n + 1);
      }}
    />
  );
  return (
    <BlockMenu
      title={table.name}
      kind="table"
      evidence={responseEvidence({ columns })}
      download={() => downloadBlockWorkbook(id, table.name)}
      copyTable={() =>
        [
          columns.map((column) => column.title).join("\t"),
          ...rows.map((row) =>
            columns
              .map((column) =>
                display(column, row.cells[column.key]).replace(
                  /[\t\r\n]+/g,
                  " ",
                ),
              )
              .join("\t"),
          ),
        ].join("\n")
      }
    >
      <div ref={setScreen}>
        <div className="toolbar p1089-table-toolbar">
          {!workspace.narrow && viewControls}
          <span className="grow" />
          {!writable && <Badge>{t.readonly}</Badge>}
          {writable && (
            <Button onClick={() => setColumn(null)}>{t.addColumn}</Button>
          )}
          {writable && (
            <Button
              variant="primary"
              disabled={action.busy}
              onClick={() =>
                void action.run(() =>
                  response(
                    api.POST("/v3/tables/{identity}/rows", {
                      params: { path: { identity: id } },
                      body: { rows: [{ cells: {} }] },
                    }),
                  ),
                )
              }
            >
              {t.addRow}
            </Button>
          )}
          <Menu
            trigger={
              <Button>
                <MoreHorizontal size={16} />
                {t.actions}
              </Button>
            }
            items={[
              ...(workspace.narrow
                ? [
                    {
                      label: t.adapt,
                      action: () =>
                        requestAnimationFrame(() => setMobileTools(true)),
                    },
                  ]
                : []),
              {
                label: t.rename,
                action: () => requestAnimationFrame(() => setSettings(true)),
              },
              {
                label: t.history,
                action: () =>
                  requestAnimationFrame(() => {
                    setCellOnly(false);
                    setHistory(true);
                  }),
              },
              {
                label: t.finance,
                action: () => {
                  location.href = "/finance?tab=costs";
                },
              },
              {
                label: t.export,
                action: () =>
                  void action.run(() => downloadBlockWorkbook(id, table.name)),
              },
            ]}
          />
        </div>
        {!workspace.narrow && layoutTools}
        <SourceBar table={table} writable={writable} />
        {writable && template && aiColumns.length > 0 && <CoachMarks root={screen} />}
        {writable && aiColumns.length > 0 && (
          <div className="stack a9-ai-tools" role="group" aria-label={t.ai}>
            {aiRule && (
              <p className="t24-rule small" data-coach="rule">
                <strong>
                  {t24.ai.rule} «{aiColumns.find((c) => c.key === aiKey)?.title}»:
                </strong>{" "}
                {aiRule}
                {aiInputs ? <span className="muted"> · {t24.ai.inputs}: {aiInputs}</span> : null}
              </p>
            )}
            <div className="p89-controls">
              <Select
                label={t.column}
                value={aiKey}
                onChange={setAiColumn}
                options={aiColumns.map((c) => ({
                  value: c.key,
                  label: c.title,
                }))}
              />
              <Button
                variant="primary"
                data-coach="sample"
                className={fresh && !aiEstimate && !launch ? "t24-highlight" : undefined}
                title={t24.ai.sampleHint}
                busy={action.busy && aiSelection?.scope === "sample"}
                disabled={action.busy}
                onClick={() => {
                  const body = { column: aiKey, all_empty: false, scope: "sample" as const, filters, sorts };
                  setAiSelection(body);
                  void action.run(
                    () =>
                      aiResponse(
                        api.POST("/v3/tables/{identity}/ai-estimate", {
                          params: { path: { identity: id } },
                          body,
                        }),
                      ),
                    setAiEstimate,
                  );
                }}
              >
                {t24.ai.sample}
              </Button>
              <Select
                label={t21.scope}
                value={aiScope}
                onChange={(v) => setAiScope(v as typeof aiScope)}
                options={Object.entries(t21.scopes).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <Button
                busy={action.busy && aiSelection?.scope !== "sample"}
                disabled={
                  action.busy || (aiScope === "selected" && !selected.length)
                }
                onClick={() => {
                  const body = {
                    column: aiKey,
                    all_empty: false,
                    scope: aiScope,
                    filters,
                    ...(aiScope === "selected"
                      ? { row_ids: [...selected] }
                      : {}),
                  };
                  setAiSelection(body);
                  void action.run(
                    () =>
                      aiResponse(
                        api.POST("/v3/tables/{identity}/ai-estimate", {
                          params: { path: { identity: id } },
                          body,
                        }),
                      ),
                    setAiEstimate,
                  );
                }}
              >
                {t21.run}
              </Button>
            </div>
            {!launchRuns.length && runItems.some((r) => ["queued", "running"].includes(r.status)) && (
              <AiProgress
                phase={runItems.some((r) => r.status === "running") ? "running" : "queued"}
                label={`${t21.running}: ${u22.tables.active(runItems.filter((r) => ["queued", "running"].includes(r.status)).length)}`}
                since={runItems.filter((r) => ["queued", "running"].includes(r.status)).reduce((min, r) => (r.created_at < min ? r.created_at : min), "9999")}
                detail={runItems.some((r) => r.status === "deferred") ? u22.tables.deferredCount(runItems.filter((r) => r.status === "deferred").length) : undefined}
                expected={u22.ai.typicalLong}
              />
            )}
            {!!launchRuns.length && (() => {
              const deferred = launchRuns.filter((r) => r.status === "deferred").length,
                failed = launchRuns.filter((r) => r.status === "failed").length,
                active = launchRuns.filter((r) => ["queued", "running"].includes(r.status)).length;
              const phase = active
                ? launchRuns.some((r) => r.status === "running") ? "running" : "queued"
                : deferred
                  ? "deferred"
                  : failed
                    ? "error"
                    : "done";
              return (
                <AiProgress
                  phase={phase}
                  compact={phase === "done"}
                  since={launchRuns.reduce((min, r) => (r.created_at < min ? r.created_at : min), launchRuns[0].created_at)}
                  label={phase === "running" || phase === "queued" ? `${t21.running}: ${u22.tables.progress(launchFinished - deferred, launchRuns.length)}` : undefined}
                  detail={
                    phase === "deferred"
                      ? `${u22.ai.deferredDetail} · ${u22.tables.deferredCount(deferred)}`
                      : phase === "done"
                        ? u22.tables.reviewHint
                        : deferred
                          ? u22.tables.deferredCount(deferred)
                          : undefined
                  }
                  error={u22.tables.failed(failed)}
                  expected={u22.ai.typicalLong}
                />
              );
            })()}
            <AIState
              me={me}
              error={
                action.error
                  ? new AIError(
                      action.error.includes("выключена") ? 409 : 400,
                      action.error,
                    )
                  : runs.error
              }
            />
          </div>
        )}
        {mobileTools && (
          <Dialog
            open
            onOpenChange={setMobileTools}
            title={t.adapt}
            description={t.autoSaveHint}
          >
            <div className="stack p26-layout-dialog">
              {viewControls}
              {layoutTools}
            </div>
          </Dialog>
        )}
        <details
          className="p89-view-settings"
          onToggle={(e) => setAdvanced(e.currentTarget.open)}
        >
          <summary>{t.advanced}</summary>
          {advanced && (
            <>
              <div className="p89-controls">
                <Input
                  label={t.viewName}
                  value={viewName}
                  onChange={(e) => setViewName(e.target.value)}
                />
                <Select
                  label={t.group}
                  value={group || "none"}
                  onChange={(v) => setGroup(v === "none" ? "" : v)}
                  options={[{ value: "none", label: t.noGroup }, ...options]}
                />
                {kind === "gallery" && (
                  <Select
                    label={t.photoColumn}
                    value={photo || "none"}
                    onChange={(v) => setPhoto(v === "none" ? "" : v)}
                    options={[{ value: "none", label: t.noPhoto }, ...options]}
                  />
                )}{" "}
                {viewsWritable && (
                  <>
                    <Button
                      disabled={action.busy || !viewName}
                      onClick={saveView}
                    >
                      {t.saveView}
                    </Button>
                    {view && (
                      <Button
                        disabled={action.busy}
                        onClick={() =>
                          void action.run(
                            () =>
                              response(
                                api.DELETE(
                                  "/v3/tables/{identity}/views/{view_id}",
                                  {
                                    params: {
                                      path: { identity: id, view_id: view.id },
                                    },
                                    body: { version: view.version },
                                  },
                                ),
                              ),
                            () => chooseView(""),
                          )
                        }
                      >
                        {t.deleteView}
                      </Button>
                    )}
                  </>
                )}
              </div>
              <Filters
                columns={table.columns}
                filters={filters}
                sorts={sorts}
                change={(value) => {
                  setFilters(value);
                  setSelected([]);
                }}
                sort={(value) => {
                  setSorts(value);
                  setSelected([]);
                }}
              />
            </>
          )}
        </details>
        <div className="row-between">
          <span className="muted small">
            {t.loaded}: {rows.length} · {t.selected}: {selected.length}
          </span>
          <span role="status">
            {saving || savedView.state === "saving"
              ? t.saving
              : writeError ||
                (savedView.state === "error"
                  ? t.saveFailed
                  : viewsWritable
                    ? t.saved
                    : t.localView)}
          </span>
        </div>
        {savedView.state === "error" && (
          <Button onClick={() => chooseView(viewId)}>{t.reloadView}</Button>
        )}
        <State query={rowsQuery} />
        {rowsQuery.error instanceof Failure &&
          rowsQuery.error.status === 409 && (
            <Button
              onClick={() =>
                void client.resetQueries({
                  queryKey: [...tableKey, id, "rows"],
                })
              }
            >
              {t.retry}
            </Button>
          )}
        <div
          className="p26-viewport"
          data-testid="table-viewport"
          data-coach="data"
          data-kind={kind === "grid" && !(workspace.narrow && layout.narrow_kind !== "grid") ? "grid" : "other"}
          data-group-count={group ? (summary.data?.groups?.length ?? 0) : 0}
        >
          {summary.error && <p role="alert">{t.summaryUnavailable}</p>}
          <AttentionFilter count={rowsQuery.data?.pages[0]?.attention_total} only={onlyAttention}
            onChange={(only) => {
              loadTarget.current = 0;
              setSelected([]);
              setOnlyAttention(only);
            }} />
          {kind === "chart" ? (
            <Suspense fallback={<Skeleton rows={5} />}>
              <TableChart
                id={id}
                name={table.name}
                columns={columns}
                rows={rows}
                partial={!!rowsQuery.hasNextPage}
              />
            </Suspense>
          ) : columns.length === 0 ? (
            <EmptyState reason={t.noColumns} />
          ) : kind === "grid" &&
            workspace.narrow &&
            layout.narrow_kind !== "grid" ? (
            <RowCards
              entries={entries}
              columns={columns}
              list={layout.narrow_kind === "list"}
              writable={writable}
              write={write}
              more={rowsQuery.hasNextPage}
              loadMore={loadMore}
              toggleGroup={toggleGroup}
              collapsed={layout.collapsed_groups}
              select={setSelected}
              selected={selected}
              pending={pendingCells}
              explainGroup={(key) => aggregateRequest("count", undefined, key)}
            />
          ) : kind === "grid" ? (
            <Suspense fallback={<Skeleton rows={6} />}>
              <Grid
                columns={columns}
                rows={rows}
                entries={entries}
                layout={layout}
                summary={summary.data}
                explainAggregate={(column, key) => {
                  const operation = layout.summary === "none" ? "sum" : layout.summary;
                  showExplain?.(aggregateRequest(column ? operation : "count", column, key));
                }}
                toggleGroup={toggleGroup}
                autoSize={autoSize}
                widths={(column_widths) =>
                  savedView.update({
                    column_widths: { ...draft.column_widths, ...column_widths },
                  })
                }
                reorder={(column_order) =>
                  savedView.updateLayout({ column_order })
                }
                writable={writable}
                write={write}
                more={rowsQuery.hasNextPage}
                loadMore={loadMore}
                selection={selected}
                setSelection={setSelected}
                inspect={(row, column) => setCell({ row, column })}
                resize={resize}
                runs={runItems}
                name={table.name}
                fill={workspace.fullscreen}
                remove={
                  writable
                    ? (row) => {
                        setSelected([row.id]);
                        setRemoveOpen(true);
                      }
                    : undefined
                }
              />
            </Suspense>
          ) : kind === "kanban" ? (
            table.columns.find((c) => c.key === group)?.type !== "select" ? (
              <EmptyState reason={t.kanbanHint} />
            ) : (
              <Kanban
                items={rows}
                columns={[
                  ...new Set([
                    ...((table.columns.find((c) => c.key === group)?.config
                      ?.choices as string[] | undefined) ?? []),
                    t.noValue,
                  ]),
                ]}
                groupBy={(r) => String(r.cells[group] ?? t.noValue)}
                count={(name, count) => {
                  const key = JSON.stringify(name === t.noValue ? null : name);
                  const totals = summary.data?.groups?.find((item) => item.key === key);
                  return <ExplainValue request={totals?.count ? aggregateRequest("count", undefined, key) : undefined} attention={totals?.attention}>
                    {totals?.count ?? count}
                  </ExplainValue>;
                }}
                render={(r) => (
                  <>
                    <strong>
                      {columns[0]
                        ? display(columns[0], r.cells[columns[0].key])
                        : t.empty}
                    </strong>
                    <AttentionLabel signal={r.attention} compact />
                    {writable && (
                      <Select
                        label={t.group}
                        value={String(r.cells[group] ?? "empty")}
                        options={[
                          { value: "empty", label: t.noValue },
                          ...(
                            (table.columns.find((c) => c.key === group)?.config
                              ?.choices as string[] | undefined) ?? []
                          ).map((value) => ({ value, label: value })),
                        ]}
                        onChange={(value) =>
                          write([
                            {
                              row_id: r.id,
                              key: group,
                              value: value === "empty" ? null : value,
                            },
                          ])
                        }
                      />
                    )}
                  </>
                )}
              />
            )
          ) : (
            <div className="p89-cards" role="region" aria-label={t.gallery} tabIndex={0}>
              {rows.map((row) => (
                <article className="product-tile" key={row.id}>
                  <AttentionLabel signal={row.attention} />
                  {photo && photoUrl(row.cells[photo]) ? (
                    <img
                      className="p89-photo"
                      src={photoUrl(row.cells[photo])!}
                      referrerPolicy="no-referrer"
                      alt=""
                      loading="lazy"
                    />
                  ) : (
                    <span className="muted">{t.noPhoto}</span>
                  )}
                  {columns.slice(0, 4).map((col) => (
                    <p key={col.key}>
                      <strong>{col.title}: </strong>
                      {display(col, row.cells[col.key])}
                    </p>
                  ))}
                </article>
              ))}
            </div>
          )}
          {!rows.length && !rowsQuery.isPending && (
            <EmptyState
              reason={rowsQuery.data?.pages[0]?.reason ?? t.emptyReason}
            />
          )}
          {rowsQuery.hasNextPage && (
            <Button disabled={rowsQuery.isFetching} onClick={loadMore}>
              {t.more}
            </Button>
          )}
          {summary.data && kind !== "chart" && (
            <div className="p26-mobile-summary">
              <span>{t.allRows} <ExplainValue request={aggregateRequest("count")} attention={summary.data.attention}>
                {summary.data.count}
              </ExplainValue></span>
              {layout.summary !== "none" && columns.map((column) => {
                const totals = summary.data?.columns[column.key];
                const operation = layout.summary;
                return totals && operation !== "none" && (
                  <span key={column.key}>{column.title}{" "}
                    <ExplainValue request={totals.count ? aggregateRequest(operation, column.key) : undefined}>
                      {operation === "count" ? totals.count : display(column, totals[operation])}
                    </ExplainValue>
                  </span>
                );
              })}
            </div>
          )}
        </div>
        {writable && (
          <BulkBar count={selected.length} clear={() => setSelected([])}>
            <Button
              variant="danger"
              disabled={action.busy}
              onClick={() => setRemoveOpen(true)}
            >
              {t.deleteRows}
            </Button>
          </BulkBar>
        )}
        <BulkConfirm
          open={removeOpen}
          close={() => setRemoveOpen(false)}
          label={t.deleteRows}
          fields={<p>{p24.irreversible}</p>}
          items={rows.filter((row) => selected.includes(row.id))}
          run={(row) =>
            response(
              api.DELETE("/v3/tables/{identity}/rows/{row_id}", {
                params: { path: { identity: id, row_id: row.id } },
                body: { version: row.version },
              }),
            )
          }
          done={async (outcome) => {
            setSelected(outcome.failed.map((r) => r.id));
            await client.invalidateQueries({ queryKey: [...tableKey, id] });
          }}
        />
        {aiEstimate && (
          <AIConfirmation
            estimate={aiEstimate}
            help={
              <>
                <AIState
                  me={me}
                  error={
                    action.error
                      ? new AIError(
                          action.error.includes("выключена") ? 409 : 400,
                          action.error,
                        )
                      : null
                  }
                />
                {aiEstimate.reason?.includes("выключена") &&
                  effectiveRoles(me).includes("admin") && (
                    <a href="/settings?tab=ai">{a9.settings}</a>
                  )}
                <dl className="p89-ai-estimate" data-testid="ai-estimate-t21">
                  <dt>{t21.jobsNow}</dt>
                  <dd>{aiEstimate.jobs_now ?? 0}</dd>
                  <dt>{t21.jobsDeferred}</dt>
                  <dd>{aiEstimate.jobs_deferred ?? 0}</dd>
                  <dt>{t21.skippedEmpty}</dt>
                  <dd>{aiEstimate.skipped_empty ?? 0}</dd>
                  <dt>{t21.skippedManual}</dt>
                  <dd>{aiEstimate.skipped_manual ?? 0}</dd>
                  {aiEstimate.eta_seconds != null && (
                    <>
                      <dt>{t21.eta}</dt>
                      <dd>
                        {Math.max(1, Math.round(aiEstimate.eta_seconds / 60))}
                      </dd>
                    </>
                  )}
                </dl>
              </>
            }
            title={aiSelection?.scope === "sample" ? t24.ai.sample : a9.fill}
            close={() => setAiEstimate(null)}
            busy={action.busy}
            confirm={() =>
              void action.run(
                () =>
                  aiResponse(
                    api.POST("/v3/tables/{identity}/ai-run", {
                      params: { path: { identity: id } },
                      body: aiSelection ?? {
                        column: aiKey,
                        all_empty: false,
                        scope: "empty",
                      },
                    }),
                  ),
                (result) => {
                  setAiEstimate(null);
                  setLaunch(result.items[0]?.launch_id ?? "");
                  if (result.deferred)
                    toast.info(t21.deferred(result.deferred));
                  void client.invalidateQueries({
                    queryKey: [...tableKey, id, "runs"],
                  });
                },
              )
            }
          />
        )}
        {aiColumns.length > 0 && (
          <AIReview
            columns={table.columns}
            runs={runItems}
            rows={rows}
            writable={writable}
            busy={deciding}
            decide={decide}
            narrow={workspace.narrow}
          />
        )}
        <details
          className="p26-extra"
          onToggle={(e) => setExtra(e.currentTarget.open)}
        >
          <summary>{t.extra}</summary>
          {extra && (
            <>
              <Toolbar>
                {writable && (
                  <>
                    <Button onClick={() => setColumn(null)}>
                      {t.addColumn}
                    </Button>
                  </>
                )}
                <Button
                  disabled={!cell}
                  onClick={() => {
                    setCellOnly(true);
                    setHistory(true);
                  }}
                >
                  {t.cellHistory}
                </Button>
              </Toolbar>
              {writable && (
                <details>
                  <summary>{t.columns}</summary>
                  <div className="p89-column-list">
                    {table.columns.map((c) => (
                      <Button
                        key={c.id}
                        size="compact"
                        onClick={() => setColumn(c)}
                      >
                        {c.title}
                        {c.hidden ? ` · ${t.hidden}` : ""}
                      </Button>
                    ))}
                  </div>
                </details>
              )}
              {table.binding?.target === "product_costs" && (
                <Card title={t.binding}>
                  <p>{t.bindingHint}</p>
                  <Button asChild>
                    <a href="/finance?tab=costs">{t.finance}</a>
                  </Button>
                </Card>
              )}
            </>
          )}
        </details>
        {column !== undefined && (
          <ColumnDialog
            table={table}
            column={column ?? undefined}
            close={() => setColumn(undefined)}
          />
        )}
        <Dialog
          open={history}
          onOpenChange={setHistory}
          title={cellOnly ? t.cellHistory : t.history}
          description={cellOnly ? (cell?.column.title ?? t.column) : table.name}
        >
          <State query={historyQuery} />
          <div className="p89-history">
            <Data
              tableId="tables.table-screen.1"
              caption={t.history}
              headings={[
                t.when,
                t.actor,
                t.column,
                t.before,
                t.after,
                ...(writable ? [t21.undo] : []),
              ]}
            >
              {historyQuery.data?.items
                .filter((h) => !cellOnly || h.column_key === cell?.column.key)
                .map((h) => (
                  <tr key={h.id}>
                    <td>
                      {date(h.created_at.slice(0, 10))}{" "}
                      {h.created_at.slice(11, 19)}
                    </td>
                    <td>{h.actor}</td>
                    <td>
                      {h.column_key === "__row__"
                        ? t21.rowEvent
                        : (table.columns.find((c) => c.key === h.column_key)
                            ?.title ?? h.column_key)}
                    </td>
                    <td>
                      {display(
                        table.columns.find((c) => c.key === h.column_key) ?? {},
                        h.before?.value,
                      )}
                    </td>
                    <td>
                      {display(
                        table.columns.find((c) => c.key === h.column_key) ?? {},
                        h.after?.value,
                      )}
                    </td>
                    {writable && (
                      <td>
                        {h.change_id && (
                          <Button
                            size="compact"
                            onClick={() => void undo(h.change_id!)}
                          >
                            {t21.undo}
                          </Button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
            </Data>
          </div>
        </Dialog>
        {settings && (
          <TableSettings
            table={table}
            me={me}
            close={() => setSettings(false)}
          />
        )}
      </div>
    </BlockMenu>
  );
}
function Filters({
  columns,
  filters,
  sorts,
  change,
  sort,
}: {
  columns: Column[];
  filters: Filter[];
  sorts: Sort[];
  change: (value: Filter[]) => void;
  sort: (value: Sort[]) => void;
}) {
  const [key, setKey] = useState(""),
    [chosen, setOp] = useState<Filter["op"] | null>(null),
    [value, setValue] = useState("");
  const column = columns.find((c) => c.key === (key || columns[0]?.key));
  if (!column) return null;
  // «Содержит» works for text only; numbers, dates and choices start with «Равно».
  const op = chosen ?? (valueType(column) === "text" ? "contains" : "eq");
  return (
    <div className="stack">
      <div className="p89-controls">
        <Select
          label={t.filterColumn}
          value={column.key}
          onChange={(v) => {
            setKey(v);
            setOp(null);
          }}
          options={columns.map((c) => ({ value: c.key, label: c.title }))}
        />
        <Select
          label={t.filter}
          value={op ?? "contains"}
          onChange={(v) => setOp(v as Filter["op"])}
          options={Object.entries(t.ops).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <Input
          label={t.filterValue}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <Button
          disabled={filters.length >= 20}
          onClick={() => {
            try {
              change([
                ...filters,
                {
                  key: column.key,
                  op,
                  value:
                    op === "empty" || op === "not_empty"
                      ? null
                      : op === "in"
                        ? value
                            .split(",")
                            .map((v) => parseCell(column, v.trim()))
                        : parseCell(column, value),
                },
              ]);
            } catch (e) {
              toast.error(e instanceof Error ? e.message : t.inputError);
            }
          }}
        >
          {t.addFilter}
        </Button>
        <Button
          disabled={sorts.length >= 5}
          onClick={() =>
            sort([
              ...sorts.filter((s) => s.key !== column.key),
              { key: column.key, direction: "asc" },
            ])
          }
        >
          {t.sort}
        </Button>
        <Button
          onClick={() => {
            change([]);
            sort([]);
          }}
        >
          {t.reset}
        </Button>
      </div>
      <div className="p89-column-list">
        {filters.map((f, i) => (
          <Button
            key={i}
            size="compact"
            onClick={() => change(filters.filter((_, n) => n !== i))}
          >
            {columns.find((c) => c.key === f.key)?.title} ·{" "}
            {t.ops[f.op ?? "eq"]} {String(f.value ?? "")} ×
          </Button>
        ))}
        {sorts.map((s, i) => (
          <Button
            key={i}
            size="compact"
            onClick={() =>
              sort(
                sorts.map((old, n) =>
                  n === i
                    ? {
                        ...old,
                        direction: s.direction === "asc" ? "desc" : "asc",
                      }
                    : old,
                ),
              )
            }
          >
            {columns.find((c) => c.key === s.key)?.title} ·{" "}
            {s.direction === "asc" ? t.asc : t.desc}
          </Button>
        ))}
      </div>
    </div>
  );
}
function TableSettings({
  table,
  me,
  close,
}: {
  table: Detail;
  me: Me;
  close: () => void;
}) {
  const [name, setName] = useState(table.name),
    [description, setDescription] = useState(table.description ?? ""),
    [access, setAccess] = useState(
      table.acl?.read?.length ? "team" : "private",
    );
  const action = useAction(tableKey),
    owner = table.owner === me.id || effectiveRoles(me).includes("admin");
  return (
    <Dialog
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.rename}
      description={table.name}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(
            () =>
              response(
                api.PATCH("/v3/tables/{identity}", {
                  params: { path: { identity: table.id } },
                  body: {
                    name,
                    description,
                    version: table.version,
                    acl: owner
                      ? access === "team"
                        ? {
                            read: roles,
                            write: roles.filter((r) => r !== "viewer"),
                          }
                        : { read: [], write: [] }
                      : table.acl,
                  },
                }),
              ),
            close,
          );
        }}
      >
        <FormSection>
          <Input
            label={t.name}
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={!canWrite(table, me)}
          />
          <Input
            label={t.description}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            disabled={!canWrite(table, me)}
          />
          {owner && (
            <Select
              label={t.access}
              hint="«Для команды» открывает таблицу доступным ролям компании. Ссылка сама по себе доступ не выдаёт."
              value={access}
              onChange={setAccess}
              options={[
                { value: "private", label: t.private },
                { value: "team", label: t.team },
              ]}
            />
          )}
          <Button disabled={action.busy || !canWrite(table, me)}>
            {t.save}
          </Button>
          {owner && table.source_kind !== "system" && (
            <Button
              type="button"
              variant="danger"
              disabled={action.busy}
              onClick={() => {
                if (window.confirm(t.confirmDelete))
                  void action.run(
                    () =>
                      response(
                        api.DELETE("/v3/tables/{identity}", {
                          params: { path: { identity: table.id } },
                          body: { version: table.version },
                        }),
                      ),
                    () => {
                      location.assign("/tables");
                    },
                  );
              }}
            >
              {t.remove}
            </Button>
          )}
        </FormSection>
      </form>
    </Dialog>
  );
}
