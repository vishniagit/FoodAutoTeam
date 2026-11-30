import { countRequest } from "../../explain/operational";
import { useCustomFields, useCustomValues } from "../../ui/CustomFields";
import { useRegistryTableState } from "../../ui/table-preferences";
import { toast } from "sonner";
import { v6 } from "../../i18n/v6";
import { createdTaskVisible, type CreatedTaskEvent } from "./created";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import {
  result,
  type Me,
  type Prefs,
  type SearchItem,
} from "../../shell/model";
import { useScreenState } from "../../experience/Navigation";
import { useScreenActive, useScreenAddress } from "../../experience/address";
import { useMotionDisabled } from "../../experience/Motion";
import { p3 as t } from "../../i18n/p3";
import { compactCopy as c } from "./copy";
import { tt } from "./tools-copy";
import { defaultFilters, exportTaskQuery, monthDays, taskQuery, type Filters, type Task } from "./model";
import { groupTasks, nextTask, taskKey, ruleGroups, type Grouping, type TaskView } from "./compact-model";
import { addDays, todayMoscow } from "./quick-parser";
import { tasksKey, readFilters } from "./queries";
import { useTaskInteractions, useTaskSelection } from "./interactions";
import { useCompanyTypes, useTaskStage, stageGroups } from "../automation/data";

type Patch = Omit<components["schemas"]["TaskPatch"], "version">;

export function useTasksScreen({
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
  const customFilters = customPrefs.state.customFilters ?? [];
  const [onlyAttention, setOnlyAttention] = useState(false);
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
    only_attention: onlyAttention,
    custom_filters: customFilters.length ? JSON.stringify(customFilters) : undefined,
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
              params: { query: { ...query, month, cursor: pageParam, limit: 200 } },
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
  const items = data.data?.pages.flatMap((p) => p.items) ?? [];
  const customValues = useCustomValues(
    "task",
    items.map((t) => t.id),
    !!customFields.data?.items.length,
  );
  const explainFilters = Object.fromEntries(Object.entries(query).filter(([key]) => key !== "sort"));
  const totalRequest = countRequest("tasks", { ...explainFilters, custom_filters: customFilters });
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
  return {
    me,
    update,
    select,
    create,
    reduced,
    setSavedPreset,
    preset,
    customFields,
    customPrefs,
    onlyAttention,
    setOnlyAttention,
    panelId,
    viewOptions,
    setViewOptions,
    sort,
    fields,
    tools,
    setTools,
    advanced,
    setAdvanced,
    help,
    setHelp,
    month,
    setMonth,
    filters,
    setFilters,
    grouping,
    setGrouping,
    collapsed,
    setCollapsed,
    typeCode,
    setTypeCode,
    types,
    stageMutation,
    selectedType,
    search,
    setSearch,
    focused,
    setFocused,
    setDragging,
    confirm,
    setConfirm,
    busy,
    setBusy,
    root,
    actions,
    filterOptions,
    calendar,
    filterCount,
    query,
    data,
    meetings,
    items,
    customValues,
    totalRequest,
    stageBoard,
    effectiveGroup,
    groups,
    rules,
    ruleIds,
    expandedDays,
    setExpandedDays,
    ordered,
    selection,
    set,
    navigate,
    open,
    close,
    drop,
    exportTasks,
  };
}
