import { useExplain } from "../../explain/context";
import { snapshotPeriod } from "../../explain/operational";
import type { ExplainRequest } from "../../explain/model";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { Select } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { t, t21 } from "./copy";
import { charts as chartCopy } from "../../i18n/charts";
import { canWrite, tableKey, type Column, type Detail, type Edit, type Filter, type Row, type Sort } from "./model";
import { detailMessage, Failure, response, useAction } from "./shared";
import { type Decision } from "./AIReview";
import { FRESH_KEY } from "./TemplateGallery";
import LayoutTools from "./LayoutTools";
import { gridEntries, orderedColumns, type Summary } from "./adaptive";
import { useView } from "./useView";
import { useWorkspace } from "./useWorkspace";

type Rows = components["schemas"]["RowsPage"];

export function useTableContent({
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
  return {
    table,
    me,
    workspace,
    id,
    writable,
    client,
    action,
    viewsWritable,
    savedView,
    fresh,
    screen,
    setScreen,
    template,
    draft,
    layout,
    viewId,
    kind,
    viewName,
    filters,
    sorts,
    group,
    setViewName,
    setFilters,
    setSorts,
    setGroup,
    photo,
    setPhoto,
    autoSize,
    advanced,
    setAdvanced,
    extra,
    setExtra,
    column,
    setColumn,
    selected,
    setSelected,
    setAiColumn,
    aiSelection,
    setAiSelection,
    aiScope,
    setAiScope,
    launch,
    setLaunch,
    deciding,
    aiEstimate,
    setAiEstimate,
    removeOpen,
    setRemoveOpen,
    mobileTools,
    setMobileTools,
    history,
    setHistory,
    cell,
    setCell,
    cellOnly,
    setCellOnly,
    settings,
    setSettings,
    saving,
    writeError,
    loadTarget,
    onlyAttention,
    setOnlyAttention,
    rowsQuery,
    runs,
    historyQuery,
    rows,
    showExplain,
    aggregateRequest,
    runItems,
    pendingCells,
    view,
    columns,
    summary,
    entries,
    toggleGroup,
    options,
    aiColumns,
    aiKey,
    aiRule,
    aiInputs,
    loadMore,
    chooseView,
    write,
    saveView,
    resize,
    launchRuns,
    launchFinished,
    undo,
    decide,
    viewControls,
    layoutTools,
  };
}
