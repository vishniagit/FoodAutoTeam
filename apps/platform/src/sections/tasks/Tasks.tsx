import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { ak3 } from "../../i18n/ak3";
import { localDate } from "../new-products/committee/model";
import { SavedViews } from "../../ui/SavedViews";
import {
  CustomFieldFilters,
  useCustomFields,
  useCustomValues,
  matchesCustomFilters,
} from "../../ui/CustomFields";
import { CustomTaskFields } from "./CustomTaskFields";
import { useRegistryTableState } from "../../ui/table-preferences";
import { SidePanel } from "../../ui/SidePanel";
import { copy3 } from "../../i18n/iteration3";
import { toast } from "sonner";
import { v6 } from "../../i18n/v6";
import TaskInspector from "./TaskInspector";
import { createdTaskVisible, type CreatedTaskEvent } from "./created";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Ellipsis,
  Plus,
} from "lucide-react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import {
  result,
  type Me,
  type Prefs,
  type SearchItem,
} from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Button,
  EmptyState,
  IconButton,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Tabs, Popover } from "../../ui/overlays";
import { ExportButton } from "../../ui/WorkbookExport";
import { useScreenState } from "../../experience/Navigation";
import { useScreenActive, useScreenAddress } from "../../experience/address";
import { useMotionDisabled } from "../../experience/Motion";
import { p3 as t } from "../../i18n/p3";
import { compactCopy as c } from "./copy";
import { tt } from "./tools-copy";
import {
  defaultFilters,
  exportTaskQuery,
  monthDays,
  shiftMonth,
  taskQuery,
  type Filters,
  type Task,
} from "./model";
import {
  dueDay,
  groupTasks,
  nextTask,
  taskKey,
  ruleGroups,
  type Grouping,
  type TaskView,
} from "./compact-model";
import { addDays, todayMoscow } from "./quick-parser";
import { tasksKey, readFilters } from "./queries";
import {
  useTaskInteractions,
  useTaskSelection,
  TaskBulkActions,
  SelectAllTasks,
} from "./interactions";
import { TaskRow, TaskStatusConfirm } from "./TaskRow";
import { QuickCreate } from "./QuickCreate";
import { RuleGroup } from "./RuleGroup";
import { t1 } from "./t1-copy";
import { taskDrag } from "../../ui/DragDrop";
import { TaskChips } from "./TaskChips";
import AssignOverdue from "./AssignOverdue";
import TaskTools from "./TaskTools";
import "./tasks.css";
import "./compact.css";
import { useCompanyTypes, useTaskStage, stageGroups } from "../automation/data";
import { k10 } from "../automation/copy";
import { K10Failure } from "../automation/Failure";
type Patch = Omit<components["schemas"]["TaskPatch"], "version">;
export default function Tasks({
  me,
  update,
  select,
  create,
  inspect,
}: {
  me: Me;
  update: (patch: Partial<Prefs>) => void;
  select: (item: SearchItem) => void;
  inspect: (item: SearchItem) => void;
  create: () => void;
}) {
  const active = useScreenActive(),
    reduced = useMotionDisabled(),
    address = useScreenAddress(),
    router = useRouter({ warn: false });
  const params = new URL(address, "https://platform.invalid").searchParams;
  const requestedPreset = (
    Object.keys(c.views).includes(params.get("view") || "")
      ? params.get("view")
      : params.get("scope") === "mine" ||
          (!params.has("scope") &&
            !params.has("overdue") &&
            !params.has("assignee_id") &&
            me.prefs.tasks.scope === "mine")
        ? "mine"
        : "all"
  ) as TaskView;
  const [savedPreset, setSavedPreset] = useScreenState<TaskView | null>(
    "saved-preset",
    null,
  );
  const preset = savedPreset ?? requestedPreset;
  const customFields = useCustomFields("task");
  const customPrefs = useRegistryTableState("tasks.registry");
  const panelId = params.get("task") || undefined;
  const [viewOptions, setViewOptions] = useState(false);
  const sort: "due" | "newest" | "priority" = ["due", "newest"].includes(
    String(me.prefs.task_sort),
  )
    ? (me.prefs.task_sort as "due" | "newest")
    : "priority";
  const fields = Array.isArray(me.prefs.task_fields)
    ? me.prefs.task_fields.filter((v): v is string => typeof v === "string")
    : ["labels", "product", "due", "assignee"];
  const [tools, setTools] = useState(false),
    [advanced, setAdvanced] = useState(false),
    [help, setHelp] = useState(false);
  const [month, setMonth] = useScreenState("month", todayMoscow().slice(0, 7));
  const [filters, setFilters] = useScreenState<Filters>(
    "filters",
    (p) => ({
      ...defaultFilters,
      ...me.prefs.tasks,
      ...(p.get("scope")
        ? {
            scope: p.get("scope") as Filters["scope"],
            status: "active" as const,
            assignee_id: "",
            source: "",
            overdue: false,
            view: "list" as const,
          }
        : {}),
      ...(p.has("overdue")
        ? {
            overdue: p.get("overdue") === "true",
            scope: "team" as const,
            status: "active" as const,
          }
        : {}),
      ...(p.get("assignee_id")
        ? { assignee_id: p.get("assignee_id")!, scope: "team" as const }
        : {}),
      // V1: legacy deep links /tasks?tab=list|kanban|calendar select the board view.
      ...(["list", "kanban", "calendar"].includes(p.get("tab") ?? "")
        ? { view: p.get("tab") as Filters["view"] }
        : {}),
    }),
    true,
  );
  const [grouping, setGrouping] = useScreenState<Grouping>(
    "grouping",
    (params) => (params.get("view") === "team" ? "assignee" : "due"),
  );
  const [collapsed, setCollapsed] = useScreenState<string[]>("collapsed", []);
  const [typeCode, setTypeCode] = useScreenState("task-type", "");
  const types = useCompanyTypes(true),
    stageMutation = useTaskStage();
  const selectedType = types.data?.items.find((type) => type.code === typeCode);
  const [search, setSearch] = useScreenState("search", "");
  const [focused, setFocused] = useScreenState<string | undefined>(
    "focused",
    undefined,
  );
  const [dragging, setDragging] = useState(false);
  const [editField, setEditField] = useState<string>();
  const [confirm, setConfirm] = useState<{
      task: Task;
      patch: Patch;
      label: string;
    }>(),
    [busy, setBusy] = useState(false);
  const root = useRef<HTMLDivElement>(null),
    actions = useTaskInteractions();
  const filterOptions = useQuery({
    queryKey: [...tasksKey, "filters"],
    queryFn: readFilters,
  });
  const calendar = filters.view === "calendar";
  const filterCount =
    Number(!!filters.source) +
    Number(!!filters.assignee_id) +
    Number(filters.overdue) +
    Number(!!typeCode) +
    Number(filters.status !== "active");
  const effectiveFilters = {
    ...filters,
    scope: (["mine", "inbox"].includes(preset)
      ? "mine"
      : "team") as Filters["scope"],
  };
  const query = {
    ...taskQuery(effectiveFilters),
    type_code: typeCode,
    q: search,
    preset: ["mine", "approvals_mine", "approvals_sent"].includes(preset)
      ? ("all" as const)
      : (preset as "inbox" | "today" | "upcoming" | "undated" | "all" | "team"),
    view: ["mine", "approvals_mine", "approvals_sent"].includes(preset)
      ? (preset as "mine" | "approvals_mine" | "approvals_sent")
      : ("all" as const),
    sort,
    ...(calendar
      ? { due_from: month + "-01", due_until: monthDays(month).at(-1) }
      : {}),
  };
  const data = useInfiniteQuery({
    queryKey: [...tasksKey, "compact", filters.view, month, query],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        calendar && !pageParam
          ? api.GET("/v3/tasks/calendar", {
              params: { query: { ...query, month, limit: 200 } },
              signal,
            })
          : api.GET("/v3/tasks", {
              params: { query: { ...query, cursor: pageParam, limit: 200 } },
              signal,
            }),
      ),
    getNextPageParam: (last) => last.next_cursor || undefined,
  });
  const calendarPage = data.data?.pages[0];
  const meetings = calendar ? (calendarPage as { events?: components["schemas"]["CommitteeCalendarEvent"][] } | undefined)?.events ?? [] : [];
  useEffect(() => {
    if (!active) return;
    const created = (event: Event) => {
      const detail = (event as CustomEvent<CreatedTaskEvent>).detail;
      detail.handled = true;
      const item = {
        kind: "task" as const,
        id: detail.task.id,
        title: detail.task.title,
      };
      inspect(item);
      void createdTaskVisible(detail.task, query)
        .then((visible) =>
          toast.success(visible ? v6.created : v6.outside(c.views[preset]), {
            action: { label: v6.open, onClick: () => inspect(item) },
          }),
        )
        .catch(() => toast.success(v6.created));
    };
    window.addEventListener("platform:task-created", created);
    return () => window.removeEventListener("platform:task-created", created);
  });
  const loadedItems = data.data?.pages.flatMap((p) => p.items) ?? [];
  const customValues = useCustomValues(
    "task",
    loadedItems.map((t) => t.id),
    !!customFields.data?.items.length,
  );
  const attention = useAttentionFilter(loadedItems.filter((task) =>
    matchesCustomFilters(
      customValues.items[task.id] ?? {},
      customFields.data?.items ?? [],
      customPrefs.state.customFilters ?? [],
    ),
  ), (task) => !!task.attention);
  const items = attention.rows;
  const explainFilters = Object.fromEntries(Object.entries(query).filter(([key]) => key !== "sort"));
  const totalRequest = countRequest("tasks", explainFilters);
  const stageBoard =
    filters.view === "kanban" &&
    grouping === "stage" &&
    !!selectedType?.stages.length;
  const effectiveGroup =
    grouping === "stage"
      ? "status"
      : preset === "upcoming" && grouping === "status"
        ? "due"
        : grouping;
  const groups = stageBoard
    ? stageGroups(items, selectedType!)
    : groupTasks(items, filters.view === "kanban" ? "status" : effectiveGroup);
  const today = todayMoscow();
  // Keep empty destinations reachable; no drop can invent a past deadline.
  if (!stageBoard && (filters.view === "kanban" || effectiveGroup === "status"))
    for (const [key, label] of Object.entries(t.statuses))
      if (!groups.some((g) => g.key === key))
        groups.push({ key, label, items: [] });
  if (effectiveGroup === "due" && !calendar && dragging)
    for (const [key, label] of [
      [today, c.today],
      [addDays(today, 1), c.tomorrow],
      ["undated", c.noDue],
    ])
      if (!groups.some((g) => g.key === key))
        groups.push({ key, label, items: [] });
  if (effectiveGroup === "assignee" && dragging) {
    for (const person of [
      { id: "none", name: c.unassigned },
      ...(filterOptions.data?.people ?? []),
    ])
      if (!groups.some((g) => g.key === person.id))
        groups.push({ key: person.id, label: person.name, items: [] });
  }
  const rules = filters.view === "list" ? ruleGroups(items) : [];
  const ruleIds = new Set(rules.flatMap((g) => g.items.map((t) => t.id)));
  const [expandedDays, setExpandedDays] = useState<string[]>([]);
  const ordered = groups
    .filter((g) => !collapsed.includes(`${effectiveGroup}:${g.key}`))
    .flatMap((g) => g.items)
    .filter((task) => !ruleIds.has(task.id));
  const selection = useTaskSelection(ordered, JSON.stringify(query));
  function set(patch: Partial<Filters>) {
    const next = { ...filters, ...patch };
    setFilters(next);
    update({ tasks: next });
  }
  function navigate(
    patch: Record<string, string | undefined>,
    replace = false,
  ) {
    const url = new URL(address, "https://platform.invalid");
    for (const [key, value] of Object.entries(patch)) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    const next = url.pathname + url.search;
    if (router) {
      if (replace) router.history.replace(next);
      else router.history.push(next);
    } else {
      history.replaceState(history.state, "", next);
    }
  }
  function open(task: Task, field?: string) {
    setFocused(task.id);
    setEditField(field);
    navigate({ task: task.id }, !!panelId);
  }
  function close() {
    navigate({ task: undefined }, true);
    setEditField(undefined);
    requestAnimationFrame(() =>
      root.current
        ?.querySelector<HTMLElement>(`[data-task-id="${panelId}"]`)
        ?.focus(),
    );
  }
  function request(task: Task, patch: Patch, label = c.archive as string) {
    if (patch.status && !task.allowed_transitions?.includes(patch.status))
      return;
    if (patch.status && ["done", "cancelled"].includes(patch.status)) {
      setConfirm({ task, patch, label });
      return;
    }
    void actions.save(task, patch).catch(() => {});
  }
  function drop(event: DragEvent, key: string, kind: Grouping) {
    event.preventDefault();
    const raw = event.dataTransfer.getData("application/x-slimteam-task");
    let id: string | undefined;
    try {
      id = JSON.parse(raw).id;
    } catch {
      return;
    }
    const task = items.find((t) => t.id === id);
    if (!task) return;
    if (kind === "stage" && task.can_update && selectedType?.active)
      stageMutation.mutate({ task, stage: key || null });
    if (kind === "status")
      request(
        task,
        { status: key as Task["status"] },
        t.statuses[key as Task["status"]],
      );
    if (kind === "assignee" && actions.me?.permissions.includes("team.write"))
      request(task, { assignee_id: key === "none" ? null : key });
    if (
      kind === "due" &&
      task.can_update &&
      ["undated", ...monthDays(month)].includes(key)
    )
      request(task, { due_on: key === "undated" ? null : key });
  }
  useEffect(() => {
    if (!panelId || !editField || !active) return;
    const tryFocus = () => {
      const element = document.querySelector<HTMLElement>(
        `.task-inspector [data-field="${editField}"] button`,
      );
      if (element) {
        element.click();
        setEditField(undefined);
        return true;
      }
      return false;
    };
    if (tryFocus()) return;
    const observer = new MutationObserver(tryFocus);
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [panelId, editField, active]);
  useEffect(() => {
    if (!active || tools) return;
    function key(event: KeyboardEvent) {
      if (
        event.defaultPrevented ||
        document.querySelector('.dialog[data-state="open"]')
      )
        return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      const editing = !!target?.closest(
        'input,textarea,select,[contenteditable="true"],[role="combobox"],[role="menu"],[cmdk-root],.popover',
      );
      const action = taskKey(event, editing);
      if (!action) return;
      if (
        ["Enter", " "].includes(event.key) &&
        target?.closest("button,a,[role=checkbox]")
      )
        return;
      const current =
        items.find((t) => t.id === (panelId || focused)) ?? ordered[0];
      if (action === "new") {
        event.preventDefault();
        root.current
          ?.querySelector<HTMLInputElement>("[data-task-quick]")
          ?.focus();
        return;
      }
      if (action === "help") {
        event.preventDefault();
        setHelp(true);
        return;
      }
      if (action === "close") {
        if (panelId) {
          event.preventDefault();
          close();
        }
        return;
      }
      if (!current) return;
      event.preventDefault();
      if (action === "next" || action === "previous") {
        const id = nextTask(
          ordered.map((t) => t.id),
          panelId || focused,
          action === "next" ? 1 : -1,
        );
        if (!id) return;
        setFocused(id);
        if (panelId) navigate({ task: id }, true);
        else
          root.current
            ?.querySelector<HTMLElement>(`[data-task-id="${id}"]`)
            ?.focus();
      } else if (action === "open") open(current);
      else if (action === "select")
        selection.toggle(
          current.id,
          !selection.ids.includes(current.id),
          event.shiftKey,
        );
      else if (action === "complete")
        root.current
          ?.querySelector<HTMLButtonElement>(
            `[data-task-id="${current.id}"] [data-action="complete"]`,
          )
          ?.click();
      else if (action === "archive")
        request(current, { status: "cancelled" }, c.archive);
      else open(current, action);
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  });
  async function exportTasks() {
    const response = await api.POST("/v3/tasks/tools/export", {
      params: {
        query: {
          ...exportTaskQuery(effectiveFilters, month),
          view: query.view,
          preset: query.preset,
          q: search,
        },
      },
      parseAs: "blob",
    });
    if (!response.response.ok || !response.data)
      throw new Error(tt.exportFailed);
    return { blob: response.data, response: response.response };
  }
  if (tools)
    return (
      <div className="stack p3-tasks">
        <Button onClick={() => setTools(false)}>{t.list}</Button>
        <TaskTools />
      </div>
    );
  return (
    <CustomTaskFields.Provider
      value={{
        fields: customFields.data?.items ?? [],
        values: customValues.items,
        visible: fields,
      }}
    >
      <div
        className="p3-tasks p31-tasks"
        ref={root}
        onDragStartCapture={() => setDragging(true)}
        onDragEndCapture={() => setDragging(false)}
        data-fields={fields.join(" ")}
        data-reduced-motion={reduced}
      >
        <div className="v6-task-toolbar">
          <div className="v6-task-views" role="group" aria-label={t1.savedView}>
            {(
              [
                "inbox",
                "mine",
                "today",
                "upcoming",
                "all",
                "approvals_mine",
              ] as const
            ).map((view) => (
              <button
                key={view}
                aria-pressed={preset === view}
                onClick={() => {
                  set({
                    ...defaultFilters,
                    view: filters.view,
                    scope: ["mine", "inbox"].includes(view) ? "mine" : "team",
                  });
                  setSearch("");
                  setTypeCode("");
                  setSavedPreset(null);
                  navigate({ view, task: undefined });
                }}
              >
                {view === "approvals_mine" ? v6.approvals : c.views[view]}
              </button>
            ))}
          </div>
          <div className="v6-task-actions">
            <SavedViews
              me={me}
              registry="tasks"
              tableIds={["tasks.registry"]}
              state={{
                filters,
                preset,
                search,
                sort,
                fields,
                grouping,
                typeCode,
              }}
              defaults={{
                filters: defaultFilters,
                preset: "all",
                search: "",
                sort: "priority",
                fields: ["labels", "product", "due", "assignee"],
                grouping: "due",
                typeCode: "",
              }}
              onChange={(state) => {
                setFilters((state.filters ?? defaultFilters) as Filters);
                setSavedPreset((state.preset ?? "all") as TaskView);
                setSearch(String(state.search ?? ""));
                setGrouping((state.grouping ?? "due") as Grouping);
                setTypeCode(String(state.typeCode ?? ""));
                setCollapsed([]);
                update({
                  tasks: (state.filters ?? defaultFilters) as Filters,
                  task_sort: state.sort ?? "priority",
                  task_fields: state.fields ?? [
                    "labels",
                    "product",
                    "due",
                    "assignee",
                  ],
                } as Partial<Prefs>);
              }}
            />
            <CustomFieldFilters
              fields={customFields.data?.items ?? []}
              filters={customPrefs.state.customFilters ?? []}
              change={(customFilters) => customPrefs.save({ customFilters })}
            />
            {(customFields.error || customValues.error) && (
              <span role="alert">
                {(customFields.error || customValues.error)?.message}
              </span>
            )}
            <input
              type="search"
              className="input v6-task-search"
              aria-label={c.search}
              placeholder={c.search}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <Button
              variant="ghost"
              aria-expanded={advanced}
              onClick={() => setAdvanced(!advanced)}
            >
              {c.filters}
              {filterCount > 0 ? ` · ${filterCount}` : ""}
            </Button>
            <Button
              variant="ghost"
              aria-expanded={viewOptions}
              onClick={() => setViewOptions(!viewOptions)}
            >
              {v6.view}
            </Button>
            {me.permissions.includes("tasks.write") && (
              <Button variant="primary" onClick={create}>
                <Plus size={16} />
                {v6.newTask}
              </Button>
            )}
            <Popover
              title={c.more}
              trigger={
                <IconButton label={c.more}>
                  <Ellipsis size={16} />
                </IconButton>
              }
            >
              <Button variant="ghost" onClick={() => setTools(true)}>
                {t1.settings}
              </Button>
              <ExportButton
                run={exportTasks}
                label={tt.export}
                disabled={!!typeCode}
              />
              {!!typeCode && <p className="muted">{k10.exportHint}</p>}
            </Popover>
          </div>
        </div>
        {viewOptions && (
          <div className="v6-task-view-options">
            <Tabs
              label={t1.layout}
              value={filters.view}
              onChange={(view) => set({ view: view as Filters["view"] })}
              items={[
                { value: "list", label: t.list },
                { value: "kanban", label: t1.board },
                { value: "calendar", label: t.calendar },
              ]}
            />
            <Select
              label={c.group}
              value={grouping === "stage" && !stageBoard ? "status" : grouping}
              onChange={(value) => setGrouping(value as Grouping)}
              options={[
                ...Object.entries(c.groups).map(([value, label]) => ({
                  value,
                  label,
                })),
                ...(filters.view === "kanban" && selectedType?.stages.length
                  ? [{ value: "stage", label: k10.byStages }]
                  : []),
              ]}
            />
            <Select
              label={v6.sort}
              value={sort}
              onChange={(value) => update({ task_sort: value })}
              options={[
                { value: "priority", label: v6.sorts.priority },
                { value: "due", label: v6.sorts.due },
                { value: "newest", label: v6.sorts.created },
              ]}
            />
            <Select
              label={v6.fields}
              value="fields"
              onChange={(value) =>
                update({
                  task_fields: fields.includes(value)
                    ? fields.filter((f) => f !== value)
                    : [...fields, value],
                })
              }
              options={[
                { value: "fields", label: v6.fields },
                ...(customFields.data?.items ?? []).map((field) => ({
                  value: `cf_${field.key}`,
                  label: `${fields.includes(`cf_${field.key}`) ? "✓ " : ""}${field.label}`,
                })),
                ...(["labels", "product", "due", "assignee"] as const).map(
                  (value) => ({
                    value,
                    label: `${fields.includes(value) ? "✓ " : ""}${v6[value]}`,
                  }),
                ),
              ]}
            />
            <Select
              label={copy3.density}
              value={me.prefs.density || "comfort"}
              onChange={(density) =>
                update({ density: density as Prefs["density"] })
              }
              options={[
                { value: "compact", label: copy3.densities.compact },
                { value: "comfort", label: copy3.densities.comfort },
                { value: "spacious", label: copy3.densities.spacious },
              ]}
            />
          </div>
        )}
        {me.permissions.includes("tasks.write") && (
          <QuickCreate
            me={me}
            people={filterOptions.data?.people ?? []}
            pending={filterOptions.isPending || filterOptions.isError}
          />
        )}
        <SidePanel
          open={advanced}
          close={() => setAdvanced(false)}
          title={c.filters}
          description={c.noMatchHint}
          className="task-filters"
          footer={
            <Button variant="primary" onClick={() => setAdvanced(false)}>
              {v6.apply}
            </Button>
          }
        >
          <div className="stack">
            <AssignOverdue />
            <Select
              label={k10.type}
              value={typeCode || "any"}
              onChange={(code) => setTypeCode(code === "any" ? "" : code)}
              options={[
                { value: "any", label: k10.allTypes },
                ...(types.data?.items ?? []).map((type) => ({
                  value: type.code,
                  label: type.name,
                })),
              ]}
            />
            <Select
              label={t.assignee}
              value={filters.assignee_id || "any"}
              onChange={(value) =>
                set({ assignee_id: value === "any" ? "" : value })
              }
              options={[
                { value: "any", label: t.allAssignees },
                ...(filterOptions.data?.assignees ?? []),
              ]}
            />
            <Select
              label={t.type}
              value={filters.source || "any"}
              onChange={(value) =>
                set({ source: value === "any" ? "" : value })
              }
              options={[
                { value: "any", label: t.allTypes },
                ...(filterOptions.data?.sources ?? []),
              ]}
            />
            <Select
              label={t.status}
              value={filters.status}
              onChange={(status) =>
                set({ status: status as Filters["status"] })
              }
              options={[
                { value: "active", label: t.active },
                { value: "all", label: t.all },
                ...Object.entries(t.statuses).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <Button
              onClick={() => set({ overdue: !filters.overdue })}
              aria-pressed={filters.overdue}
            >
              {t.overdue}
            </Button>
            <Button
              onClick={() => {
                set(defaultFilters);
                setTypeCode("");
              }}
            >
              {t.reset}
            </Button>
            <Button
              disabled={!ordered.length}
              onClick={() => selection.select(ordered)}
            >
              {c.selected}
            </Button>
            {!typeCode && (
              <SelectAllTasks
                filters={effectiveFilters}
                q={search}
                preset={query.preset}
                view={query.view}
                period={
                  calendar
                    ? {
                        due_from: month + "-01",
                        due_until: monthDays(month).at(-1)!,
                      }
                    : undefined
                }
                select={selection.select}
                count={data.data?.pages[0].total ?? 0}
              />
            )}
          </div>
        </SidePanel>
        <QueryState
          pending={data.isPending}
          error={data.error || filterOptions.error}
          retry={() => {
            void data.refetch();
            void filterOptions.refetch();
          }}
        />
        <AttentionFilter {...attention.controls} />
        {filters.view === "kanban" &&
        selectedType?.stages.length &&
        !stageBoard ? (
          <Button onClick={() => setGrouping("stage")}>{k10.byStages}</Button>
        ) : null}
        <K10Failure error={stageMutation.error || types.error} />
        {calendar && (
          <Toolbar>
            <IconButton
              label={t.previous}
              onClick={() => setMonth(shiftMonth(month, -1))}
            >
              <ChevronLeft size={16} />
            </IconButton>
            <strong>
              {new Intl.DateTimeFormat("ru-RU", {
                month: "long",
                year: "numeric",
                timeZone: "UTC",
              }).format(new Date(month + "-01"))}
            </strong>
            <IconButton
              label={t.next}
              onClick={() => setMonth(shiftMonth(month, 1))}
            >
              <ChevronRight size={16} />
            </IconButton>
          </Toolbar>
        )}
        {data.data && !items.length && !["all", "team"].includes(preset) && (
          <p className="t1-empty-view" role="status">
            {t1.emptyView(c.views[preset as keyof typeof c.views] ?? preset)}{" "}
            <Button
              size="compact"
              onClick={() => {
                set({ ...defaultFilters, view: filters.view, scope: "team" });
                navigate({ view: "all", task: undefined });
              }}
            >
              {t1.showAll}
            </Button>
          </p>
        )}
        {data.data &&
          (calendar ? (
            <div className="p3-calendar">
              {monthDays(month).map((day) => {
                const tasks = items.filter((task) => dueDay(task) === day);
                const events = meetings.filter(event => localDate(event.starts_at, event.timezone).startsWith(day));
                const expanded = expandedDays.includes(day);
                return (
                  <section
                    className="p3-calendar-day"
                    style={
                      day.endsWith("-01")
                        ? {
                            gridColumnStart:
                              ((new Date(month + "-01T12:00:00Z").getUTCDay() +
                                6) %
                                7) +
                              1,
                          }
                        : undefined
                    }
                    key={day}
                    aria-label={day}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => drop(e, day, "due")}
                  >
                    <h3>
                      {day.slice(8)} ·{" "}
                      {new Intl.DateTimeFormat("ru-RU", {
                        weekday: "short",
                        timeZone: "UTC",
                      }).format(new Date(day + "T12:00:00Z"))}
                    </h3>
                    {events.map(event => {
                      const time = (value: string) => localDate(value, event.timezone).slice(11);
                      const status = ak3.state[event.status as keyof typeof ak3.state] ?? event.status;
                      return <a key={event.id} href={event.href} className="t1-calendar-chip t1-calendar-meeting">
                        <strong>Комитет</strong>
                        <span>{time(event.starts_at)}–{time(event.ends_at)}</span>
                        <small title={event.timezone}>{status} · {event.timezone === "Europe/Moscow" ? "МСК" : event.timezone}</small>
                      </a>;
                    })}
                    {(expanded ? tasks : tasks.slice(0, 3)).map((task) => (
                      <button
                        key={task.id}
                        className="t1-calendar-chip"
                        data-priority={task.priority}
                        title={task.title}
                        draggable={task.can_update}
                        onDragStart={(e) => taskDrag(e, task)}
                        onClick={() => open(task)}
                      >
                        <span className="t1-calendar-chip-text">{task.title}</span>
                      </button>
                    ))}
                    {!expanded && tasks.length > 3 && (
                      <button
                        className="t1-calendar-more"
                        aria-label={`${t1.moreDays}: ${day}`}
                        onClick={() => setExpandedDays([...expandedDays, day])}
                      >
                        {v6.moreTasks(tasks.length - 3)}
                      </button>
                    )}
                  </section>
                );
              })}
            </div>
          ) : (
            <div
              className={filters.view === "kanban" ? "p31-board" : "p31-list"}
              role="group"
              aria-label={t.tasks}
            >
              {rules.map((group) => (
                <RuleGroup
                  key={group.key}
                  name={group.key}
                  tasks={group.items}
                  open={open}
                  select={select}
                />
              ))}
              {groups.map((originalGroup) => {
                const group = {
                  ...originalGroup,
                  items: originalGroup.items.filter(
                    (task) => !ruleIds.has(task.id),
                  ),
                };
                if (!group.items.length && filters.view === "list") return null;
                const kind = stageBoard
                    ? "stage"
                    : filters.view === "kanban"
                      ? "status"
                      : effectiveGroup,
                  collapseKey = `${kind}:${group.key}`,
                  folded = collapsed.includes(collapseKey);
                return (
                  <section
                    key={group.key}
                    className="p31-group"
                    data-group={group.key}
                    aria-label={group.label || k10.noStage}
                    onDragOver={(e) => {
                      if (["status", "assignee", "due", "stage"].includes(kind))
                        e.preventDefault();
                    }}
                    onDrop={(e) => drop(e, group.key, kind)}
                  >
                    {kind !== "none" && (
                      <button
                        className="p31-group-heading"
                        aria-expanded={!folded}
                        onClick={() =>
                          setCollapsed(
                            folded
                              ? collapsed.filter((k) => k !== collapseKey)
                              : [...collapsed, collapseKey],
                          )
                        }
                      >
                        <ChevronDown
                          size={14}
                          className={folded ? "p31-folded" : ""}
                        />
                        {group.label || k10.noStage}
                        <span className="muted">{group.items.length}</span>
                      </button>
                    )}
                    {filters.view === "kanban" &&
                      me.permissions.includes("tasks.write") && (
                        <IconButton
                          label={`${v6.add}: ${group.label}`}
                          className="v6-board-add"
                          onClick={create}
                        >
                          <Plus size={14} />
                        </IconButton>
                      )}
                    {!folded &&
                      group.items.map((task) =>
                        filters.view === "kanban" ? (
                          <div className="p31-board-card" key={task.id}>
                            <TaskRow
                              task={task}
                              select={select}
                              inspect={() => open(task)}
                              selectionMode={selection.ids.length > 0}
                              checked={selection.ids.includes(task.id)}
                              toggle={(v, shift) =>
                                selection.toggle(task.id, v, shift)
                              }
                              focused={focused === task.id}
                              onFocus={() => setFocused(task.id)}
                            />
                            <TaskChips task={task} />
                          </div>
                        ) : (
                          <TaskRow
                            key={task.id}
                            assign={() => open(task, "assign")}
                            task={task}
                            select={select}
                            inspect={() => open(task)}
                            selectionMode={selection.ids.length > 0}
                            checked={selection.ids.includes(task.id)}
                            toggle={(v, shift) =>
                              selection.toggle(task.id, v, shift)
                            }
                            focused={focused === task.id}
                            onFocus={() => setFocused(task.id)}
                          />
                        ),
                      )}
                  </section>
                );
              })}
            </div>
          ))}
        {data.data && !items.length && (
          <div>
            <EmptyState title={c.noMatch} reason={c.noMatchHint} />
            {(filterCount > 0 || !!search) && (
              <Button
                onClick={() => {
                  set(defaultFilters);
                  setTypeCode("");
                  setSearch("");
                }}
              >
                {t.reset}
              </Button>
            )}
          </div>
        )}
        {data.data && (
          <div className="row-between p31-pagination">
            <span className="muted small">
              {t.loaded}: {items.length} / <ExplainValue request={totalRequest}>{data.data.pages[0].total}</ExplainValue>
            </span>
            {data.hasNextPage && (
              <Button
                disabled={data.isFetchingNextPage}
                onClick={() => void data.fetchNextPage()}
              >
                {t.loadMore}
              </Button>
            )}
          </div>
        )}
        <TaskBulkActions selected={selection.items} clear={selection.clear} />
        <TaskInspector
          id={panelId}
          title={items.find((task) => task.id === panelId)?.title || t.tasks}
          close={close}
          select={select}
          actions={
            <>
              <IconButton
                label={c.previous}
                disabled={
                  !panelId || ordered[0]?.id === panelId || !ordered.length
                }
                onClick={() =>
                  navigate(
                    {
                      task: nextTask(
                        ordered.map((t) => t.id),
                        panelId,
                        -1,
                      ),
                    },
                    true,
                  )
                }
              >
                <ChevronLeft size={16} />
              </IconButton>
              <IconButton
                label={c.next}
                disabled={
                  !panelId || ordered.at(-1)?.id === panelId || !ordered.length
                }
                onClick={() =>
                  navigate(
                    {
                      task: nextTask(
                        ordered.map((t) => t.id),
                        panelId,
                        1,
                      ),
                    },
                    true,
                  )
                }
              >
                <ChevronRight size={16} />
              </IconButton>
            </>
          }
        />
        <TaskStatusConfirm
          value={confirm?.patch.status || undefined}
          close={() => {
            if (!busy) setConfirm(undefined);
          }}
          save={async () => {
            if (!confirm) return;
            setBusy(true);
            try {
              await actions.save(confirm.task, confirm.patch);
              setConfirm(undefined);
            } finally {
              setBusy(false);
            }
          }}
        />
        <Dialog
          open={help}
          onOpenChange={setHelp}
          title={c.help}
          description={c.quickHint}
        >
          <dl className="p24-shortcuts">
            {c.shortcuts.map(([key, label]) => (
              <div key={key}>
                <dt>
                  <kbd>{key}</kbd>
                </dt>
                <dd>{label}</dd>
              </div>
            ))}
          </dl>
        </Dialog>
      </div>
    </CustomTaskFields.Provider>
  );
}
