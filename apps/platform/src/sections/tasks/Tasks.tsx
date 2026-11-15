<<<<<<< HEAD
<<<<<<< HEAD
<<<<<<< HEAD
||||||| d70083f
=======
import { Toolbar } from "../../ui/primitives";
import { readable } from "../../i18n/readable";
import { FilterBar } from "../../ui/FilterBar";
>>>>>>> platform/F6a
import { useScreenState } from "../../experience/Navigation";
import { p23 } from "../../i18n/p23";
||||||| 241cff4
=======
import { ExportButton } from "../../ui/WorkbookExport";
>>>>>>> platform/F5
||||||| 241cff4
=======
import AssignOverdue from "./AssignOverdue";
>>>>>>> platform/F3
import TaskTools from "./TaskTools";
import { tt as taskCopy } from "./tools-copy";
import { useRef, useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { api } from "../../api/client";
import { p3 as t } from "../../i18n/p3";
import {
  result,
  type Me,
  type Prefs,
  type SearchItem,
} from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  FilterChip,
  IconButton,
  Input,
  Select,
} from "../../ui/primitives";
import { VirtualTaskList } from "../../ui/data";
import { Tabs } from "../../ui/overlays";
import { date } from "../../lib/format";
import {
  defaultFilters,
  monthDays,
  moscowDate,
  shiftMonth,
  taskQuery,
  exportTaskQuery,
  taskRef,
  type Board,
  type Filters,
  type Task,
  type TaskStatus,
} from "./model";
import { TaskStatusConfirm } from "./TaskRow";
import { readFilters, tasksKey, useTaskMutation } from "./queries";
import { TaskRow } from "./TaskRow";
import {
  SelectAllTasks,
  TaskBulkActions,
  useTaskSelection,
} from "./interactions";
import { useListKeyboard } from "../../ui/useShortcuts";
import { p24 } from "../../i18n/p24";
import "./tasks.css";
type Navigation = {
  select: (item: SearchItem) => void;
  inspect: (item: SearchItem) => void;
};
export default function Tasks({
  me,
  update,
  select,
  inspect,
  create,
}: Navigation & {
  me: Me;
  update: (patch: Partial<Prefs>) => void;
  create: () => void;
}) {
  const [toolsView, setToolsView] = useState(false);
  const [month, setMonth] = useState(() =>
    moscowDate(new Date().toISOString()).slice(0, 7),
  );
  const [filters, setFilters] = useScreenState<Filters>("filters", (params) => { return { ...defaultFilters, ...me.prefs.tasks, ...(["mine", "team"].includes(params.get("scope") ?? "") ? {scope: params.get("scope") as Filters["scope"], status: "active" as const, assignee_id: "", source: "", overdue: false, view: "list" as const} : {}), ...(params.has("overdue") ? { overdue: params.get("overdue") === "true", status: "active" as const, scope: "team" as const, assignee_id: "", source: "", view: "list" as const } : {}), ...(params.get("assignee_id") ? { assignee_id: params.get("assignee_id")!, scope: "team" as const } : {}) }; });
  const set = (patch: Partial<Filters>) =>
    { const next = { ...filters, ...patch }; setFilters(next); update({ tasks: next }); };
  const options = useQuery({
    queryKey: [...tasksKey, "filters"],
    queryFn: readFilters,
  });
  const exportTasks = async () => {
    const response = await api.POST("/v3/tasks/tools/export", {
      params: { query: exportTaskQuery(filters, month) },
      parseAs: "blob",
    });
    if (!response.response.ok || !response.data) {
      const error = response.error as { detail?: unknown } | undefined;
      throw new Error(
        typeof error?.detail === "string"
          ? error.detail
          : taskCopy.exportFailed,
      );
    }
    return { blob: response.data, response: response.response };
  };

  if (toolsView)
    return (
      <div className="stack p3-tasks">
        <Button onClick={() => setToolsView(false)}>{t.list}</Button>
        <TaskTools />
      </div>
    );
  return (
    <div className="stack p3-tasks">
      <Toolbar>
        <Tabs
          value={filters.view}
          onChange={(view) => set({ view: view as Filters["view"] })}
          items={[
            { value: "list", label: t.list },
            { value: "kanban", label: t.kanban },
            { value: "calendar", label: t.calendar },
          ]}
        />
        <span className="grow" />
        <AssignOverdue />
        <Button onClick={() => setToolsView(true)}>{taskCopy.templates}</Button>
        <ExportButton run={exportTasks} label={taskCopy.export} />
        {me.permissions.includes("tasks.write") && (
          <Button variant="primary" icon={<Plus size={16} />} onClick={create}>
            {t.newTask}
          </Button>
        )}
      </Toolbar>
      <FilterBar>
        <FilterChip
          active={filters.scope === "mine"}
          onClick={() => set({ scope: "mine" })}
        >
          {t.myTasks}
        </FilterChip>
        <FilterChip
          active={filters.scope === "team"}
          onClick={() => set({ scope: "team" })}
        >
          {t.teamTasks}
        </FilterChip>
        <FilterChip
          active={filters.overdue}
          onClick={() => set({ overdue: !filters.overdue })}
        >
          {t.overdue}
        </FilterChip>
        <Select
          label={t.assignee}
          value={filters.assignee_id || "any"}
          onChange={(value) =>
            set({ assignee_id: value === "any" ? "" : value })
          }
          options={[
            { value: "any", label: t.allAssignees },
            ...(options.data?.assignees || []),
            ...(filters.assignee_id &&
            !options.data?.assignees.some(
              (o) => o.value === filters.assignee_id,
            )
              ? [{ value: filters.assignee_id, label: t.noData }]
              : []),
          ]}
        />
        <Select
          label={t.type}
          value={filters.source || "any"}
          onChange={(value) => set({ source: value === "any" ? "" : value })}
          options={[
            { value: "any", label: t.allTypes },
            ...(options.data?.sources || []).map(option => ({...option, label: readable(option.label)})),
            ...(filters.source &&
            !options.data?.sources.some((o) => o.value === filters.source)
              ? [{ value: filters.source, label: t.noData }]
              : []),
          ]}
        />
        <Select
          label={t.status}
          value={filters.status}
          onChange={(status) => set({ status: status as Filters["status"] })}
          options={[
            { value: "active", label: t.active },
            { value: "all", label: t.all },
            ...Object.entries(t.statuses).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
        />
        <Button variant="ghost" onClick={() => set(defaultFilters)}>
          {t.reset}
        </Button>
      </FilterBar>
      <QueryState
        pending={false}
        error={options.error}
        retry={() => void options.refetch()}
      />
      {filters.view === "kanban" ? (
        <TaskBoard filters={filters} select={select} inspect={inspect} />
      ) : (
        <TaskList
          filters={filters}
          select={select}
          inspect={inspect}
          month={month}
          setMonth={setMonth}
        />
      )}
    </div>
  );
}
function TaskList({
  filters,
  select,
  inspect,
  month,
  setMonth,
}: Navigation & {
  filters: Filters;
  month: string;
  setMonth: (value: string) => void;
}) {
  const calendar = filters.view === "calendar";
  const [search, setSearch] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const keyboard = useListKeyboard(root);
  const query = { ...taskQuery(filters), q: search };
  const data = useInfiniteQuery({
    queryKey: [
      ...tasksKey,
      calendar ? "calendar" : "list",
      query,
      calendar ? month : "",
    ],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      calendar
        ? result(
            api.GET("/v3/tasks/calendar", {
              params: {
                query: { ...query, month, cursor: pageParam, limit: 200 },
              },
              signal,
            }),
          )
        : result(
            api.GET("/v3/tasks", {
              params: { query: { ...query, cursor: pageParam, limit: 200 } },
              signal,
            }),
          ),
    getNextPageParam: (last) => last.next_cursor || undefined,
  });
  const items = data.data?.pages.flatMap((p) => p.items) || [];
  const selection = useTaskSelection(items, JSON.stringify(query));
  return (
    <div ref={root} tabIndex={-1} className="stack" data-p24-tasks>
      <Card>
        <h2 className="sr-only">{t.list}</h2>
        {!calendar && (
          <Toolbar>
            <Input
              label={p24.search}
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {keyboard}
            <Button
              disabled={!items.length}
              onClick={() => selection.select(items)}
            >
              {p24.loaded}
            </Button>
            <SelectAllTasks
              filters={filters}
              q={search}
              count={data.data?.pages[0].total ?? 0}
              select={selection.select}
            />
          </Toolbar>
        )}
        {calendar && (
          <Toolbar>
            <IconButton
              label={t.previous}
              onClick={() => setMonth(shiftMonth(month, -1))}
            >
              <ChevronLeft size={16} />
            </IconButton>
            <strong aria-label={t.month}>
              {new Intl.DateTimeFormat("ru-RU", {
                month: "long",
                year: "numeric",
                timeZone: "UTC",
              }).format(new Date(`${month}-01`))}
            </strong>
            <IconButton
              label={t.next}
              onClick={() => setMonth(shiftMonth(month, 1))}
            >
              <ChevronRight size={16} />
            </IconButton>
            <span className="muted small">{t.monthHint}</span>
          </Toolbar>
        )}
        <QueryState
          pending={data.isPending}
          error={data.error}
          retry={() => void data.refetch()}
        />
        {data.data &&
          (calendar ? (
            <div className="p3-calendar">
              {monthDays(month).map((day) => {
                const rows = items.filter(
                  (task) => moscowDate(task.due_at) === day,
                );
                return (
                  <section
                    key={day}
                    className="p3-calendar-day"
                    aria-label={date(day)}
                  >
                    <h3>
                      <CalendarDays size={14} />
                      <time dateTime={day}>{date(day)}</time>
                    </h3>
                    {rows.map((task) => (
                      <button
                        key={task.id}
                        className="task-card"
                        onClick={() => inspect(taskRef(task))}
                      >
                        {task.title}
                        <small>
                          {task.assignee_name || t.unassigned} ·{" "}
                          {t.statuses[task.status]}
                        </small>
                      </button>
                    ))}
                    {!rows.length && (
                      <span className="muted small">{t.noDue}</span>
                    )}
                  </section>
                );
              })}
            </div>
          ) : items.length ? (
            <VirtualTaskList
              items={items}
              label={t.tasks}
              renderItem={(task) => (
                <TaskRow
                  task={task}
                  select={select}
                  inspect={inspect}
                  checked={selection.ids.includes(task.id)}
                  toggle={(v, shift) => selection.toggle(task.id, v, shift)}
                />
              )}
            />
          ) : (
            <EmptyState title={t.noTasks} reason={t.noTasksHint} />
          ))}
        {data.data && (
          <div className="row-between p3-pagination">
            <span className="muted small">
              {t.loaded}: {items.length} / {data.data.pages[0].total}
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
      </Card>
      {!calendar && (
        <TaskBulkActions selected={selection.items} clear={selection.clear} />
      )}
    </div>
  );
}
function TaskBoard({
  filters,
  select,
  inspect,
}: Navigation & { filters: Filters }) {
  const query = taskQuery(filters);
  const key = [...tasksKey, "board", query];
  const client = useQueryClient();
  const data = useQuery({
    queryKey: key,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/tasks/board", {
          params: { query: { ...query, limit: 100 } },
          signal,
        }),
      ),
  });
  const mutation = useTaskMutation();
  const [dragged, setDragged] = useState<Task | null>(null);
  const [confirmMove, setConfirmMove] = useState<{
    task: Task;
    status: TaskStatus;
  }>();
  const [loading, setLoading] = useState(false);
  const [pageError, setPageError] = useState(false);
  function move(task: Task, status: TaskStatus) {
<<<<<<< HEAD
    if (mutation.isPending) return;
    if (!task.allowed_transitions?.includes(status)) { toast.info(p23.unavailable); return; }
||||||| 241cff4
    if (mutation.isPending || !task.allowed_transitions?.includes(status))
      return;
=======
    if (mutation.isPending || !task.allowed_transitions?.includes(status))
      return;
    if (["done", "cancelled"].includes(status)) {
      setConfirmMove({ task, status });
      return;
    }
>>>>>>> platform/F3
    mutation.mutate({ id: task.id, body: { version: task.version, status } });
  }
  async function load(status: TaskStatus, cursor: string) {
    setLoading(true);
    setPageError(false);
    try {
      const page = await result(
        api.GET("/v3/tasks", {
          params: { query: { ...query, status, cursor, limit: 100 } },
        }),
      );
      client.setQueryData<Board>(key, (old) =>
        old
          ? {
              columns: old.columns.map((c) =>
                c.status === status
                  ? {
                      ...c,
                      ...page,
                      items: [
                        ...c.items,
                        ...page.items.filter(
                          (item) => !c.items.some((t) => t.id === item.id),
                        ),
                      ],
                    }
                  : c,
              ),
            }
          : old,
      );
    } catch {
      setPageError(true);
    } finally {
      setLoading(false);
    }
  }
  return (
    <>
      <QueryState
        pending={data.isPending}
        error={data.error || (pageError ? new Error() : null)}
        retry={() => {
          setPageError(false);
          void data.refetch();
        }}
      />
      <TaskStatusConfirm
        value={confirmMove?.status}
        close={() => setConfirmMove(undefined)}
        save={async () => {
          if (!confirmMove) return;
          await mutation.mutateAsync({
            id: confirmMove.task.id,
            body: {
              version: confirmMove.task.version,
              status: confirmMove.status,
            },
          });
          setConfirmMove(undefined);
        }}
      />
      <h2 className="sr-only">{t.kanban}</h2>
      <div className="kanban p3-board" aria-busy={mutation.isPending}>
        {data.data?.columns.map((column) => (
          <section
            key={column.status}
            className={`kanban-column ${dragged?.allowed_transitions?.includes(column.status) ? "p3-drop-allowed" : ""}`}
            aria-label={t.statuses[column.status]}
            data-status={column.status}
            onDragOver={(event) => {
              if (dragged) event.preventDefault();
            }}
            onDrop={(event) => {
              event.preventDefault();
              if (dragged) move(dragged, column.status);
              setDragged(null);
            }}
          >
            <div className="row-between">
              <h3>{t.statuses[column.status]}</h3>
              <Badge>{column.total}</Badge>
            </div>
            {column.items.map((task) => (
              <div
                key={task.id}
                className="kanban-item"
                draggable={
                  !mutation.isPending && !!task.allowed_transitions?.length
                }
                onDragStart={() => setDragged(task)}
                onDragEnd={() => setDragged(null)}
              >
                <button
                  className="task-card"
                  onClick={() => inspect(taskRef(task))}
                >
                  <Badge
                    tone={task.priority === "high" ? "warning" : "neutral"}
                  >
                    {readable(task.source_name)}
                  </Badge>
                  <h3>{task.title}</h3>
                  <div className="row-between">
                    <small>{task.assignee_name || t.unassigned}</small>
                    <time dateTime={task.due_at}>{date(task.due_at)}</time>
                  </div>
                </button>
                <div className="p3-card-actions">
                  <Button variant="ghost" onClick={() => select(taskRef(task))}>
                    {t.tasks}
                  </Button>
                  {!!task.allowed_transitions?.length && (
                    <Select
                      label={`${t.move}: ${task.title}`}
                      value={task.status}
                      options={[task.status, ...task.allowed_transitions].map(
                        (value) => ({ value, label: t.statuses[value] }),
                      )}
                      onChange={(status) => move(task, status as TaskStatus)}
                    />
                  )}
                </div>
              </div>
            ))}
            {column.next_cursor && (
              <Button
                disabled={loading || mutation.isPending}
                onClick={() => void load(column.status, column.next_cursor!)}
              >
                {t.loadMore}
              </Button>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
