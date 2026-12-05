import { p12 } from "../../i18n/p12";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { t15 } from "../tasks/t15-copy";
import "../tasks/t15.css";
import PersonRoles from "./PersonRoles";
import { responseEvidence } from "../../ui/BlockMenu-model";
import { system } from "../../i18n/system";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { DrillLink, useAddressTab, useScreenParams } from "../../experience/Navigation";
import { p23 as motionCopy } from "../../i18n/p23";
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import { effectiveRoles, result, type Me, type SearchItem } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Kpi,
  PageHeader,
  Select,
} from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { PurposeTabs, SectionPurpose, tabPurpose } from "../../experience/SectionPurpose";
import { teamGroups } from "./groups";
import { DataTable } from "../../ui/data";
import { DateValue, Failure, Missing, State } from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { date } from "../../lib/format";
import { filterPeople, monday, teamKey, type Person, type Tab } from "./model";
import { t } from "./copy";
import Processes from "./Processes";
import Chats from "./Chats";
import Knowledge from "./Knowledge";
import "./team.css";
import { TaskDrop, taskDrag } from "../../ui/DragDrop";
import { useTaskInteractions, writeTask } from "../tasks/interactions";

export default function Team({
  me,
  id,
  title = t.team,
  select,
  go,
}: {
  me: Me;
  id?: string;
  title?: string;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const allowed = (Object.keys(t.tabs) as Tab[])
    .filter((value) => value !== "chats" || me.can_read_chats);
  const [tab, setTab] = useAddressTab(allowed, "people");
  const params = useScreenParams();
  const chatsDenied = !id && params.get("tab") === "chats" && !me.can_read_chats;
  const active = id ? "knowledge" : tab;
  const canManageTeam = me.sections.includes("settings") && me.permissions.includes("team.write") &&
    effectiveRoles(me).some((role) => role === "head" || role === "admin");
  const pair = active === "people" && canManageTeam
    ? <DrillLink className="purpose-related" href="/settings?tab=users" title={p12.settingsTabs.users} />
    : active === "workload" && me.permissions.includes("tasks.write")
      ? <DrillLink className="purpose-related" href="/tasks?tab=list" title={t.open} />
      : undefined;
  return (
    <div className="stack dashboard-gap p13b-team" data-p13b-team={active}>
      <PageHeader
        title={title}
        subtitle=""
        action={<SectionPurpose purpose={chatsDenied ? undefined : tabPurpose<Tab>(teamGroups, active)} />}
      />
      <PurposeTabs
        groups={teamGroups}
        labels={t.tabs}
        allowed={allowed}
        label={t.team}
        tab={chatsDenied ? "" : active}
        onChange={(value) => {
          if (id) go(`/team?tab=${value}`);
          else setTab(value);
        }}
        afterList={!chatsDenied && pair}
      >
        {chatsDenied ? (
          <EmptyState title={t.tabs.chats} reason={t.chatsUnavailable} />
        ) : active === "people" || active === "workload" ? (
          <People key={active} me={me} workload={active === "workload"} select={select} />
        ) : active === "knowledge" ? (
          <Knowledge key={id ?? "list"} id={id} me={me} />
        ) : active === "processes" ? (
          <Processes me={me} select={select} />
        ) : (
          <Chats me={me} select={select} />
        )}
      </PurposeTabs>
    </div>
  );
}

function People({
  me,
  workload,
  select,
}: {
  me: Me;
  workload: boolean;
  select: (item: SearchItem) => void;
}) {
  const interactions = useTaskInteractions();
  const [q, setQ] = useState(""),
    [week, setWeek] = useState(() =>
      monday(new Date().toISOString().slice(0, 10)),
    );
  const [activeOnly, setActiveOnly] = useState(true);
  const [person, setPerson] = useState<Person>();
  const [roleDrafts, setRoleDrafts] = useState<Record<string, string[]>>({});
  const query = useQuery({
    queryKey: [...teamKey, "people", week, workload],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/people", {
          params: { query: { week, workload } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const team = workload ? "workload" : "people";
  const count = (options: Record<string, unknown> = {}) => countRequest("tasks", { team, ...options });
  const filtered = useAttentionFilter(filterPeople(query.data?.items ?? [], q)
    .filter((person) => !activeOnly || person.active), (person) => !!person.attention);
  const columns: ColumnDef<Person>[] = [
    {
      accessorKey: "name",
      size: 240,
      minSize: 180,
      header: t.name,
      cell: ({ row }) => (
        <TaskDrop
          hint={false}
          roles={row.original.effective_roles ?? row.original.roles}
          disabled={
            !workload ||
            !me.permissions.includes("team.write") ||
            !row.original.active ||
            !row.original.linked
          }
          accept={async (task) => {
            const receipt = await writeTask(task.id, {
              version: task.version,
              assignee_id: row.original.id,
            });
            interactions.offerUndo([receipt]);
            await interactions.refresh();
          }}
        >
          <Button
            className="p13b-person-name"
            title={row.original.name}
            variant="ghost"
            onClick={() => setPerson(row.original)}
          >
            {row.original.name}
          </Button>
          {!row.original.active && (
            <small className="muted">{t.inactive}</small>
          )}
        </TaskDrop>
      ),
    },
    {
      id: "role",
      header: t.role,
      cell: ({ row }) => row.original.role_names.join(", "),
    },
    ...(workload
      ? (query.data?.items[0]?.weeks ?? [])
          .slice(0, 2)
          .map((w, index): ColumnDef<Person> => ({
            id: w.start,
            header: `${index === 0 ? t15.thisWeek : t15.nextWeek} · ${date(w.start)}`,
            meta: { numeric: true },
            cell: ({ row }) => row.original.weeks[index]?.tasks ?? <Missing />,
          }))
      : [
          {
            id: "area",
            header: t.area,
            cell: ({ row }: { row: { original: Person } }) => (
              <span
                className="p13b-person-area"
                title={row.original.responsibilities.join(", ")}
              >
                {row.original.responsibilities.join(", ") || (
                  <Missing reason={t.noArea} />
                )}
              </span>
            ),
          },
        ]),
    ...(workload
      ? [
          {
            accessorKey: "awaiting_decision",
            header: t15.decision,
            meta: { numeric: true },
          },
          {
            accessorKey: "done_7d",
            header: t15.done7,
            meta: { numeric: true },
          },
          {
            id: "load",
            header: t.workloadRatio,
            cell: ({ row }: { row: { original: Person } }) => (
              <div
                className="t15-load"
                title={row.original.team_median == null ? t.noTypicalLoad : `${t.typicalTasks}: ${row.original.team_median}`}
              >
                <span>
                  {row.original.load_ratio == null
                    ? t.noTypicalLoad
                    : `${row.original.load_ratio} ×`}
                </span>
                <progress
                  aria-label={`${t15.load}: ${row.original.name}`}
                  max={2}
                  value={Math.min(row.original.load_ratio ?? 0, 2)}
                />
              </div>
            ),
          },
        ]
      : []),
    { accessorKey: "open_tasks", header: t.open, meta: { numeric: true },
      cell: ({ row }) => <ExplainValue request={count({ assignee_id: row.original.id })} attention={row.original.attention}>
        {row.original.open_tasks}
      </ExplainValue> },
    {
      accessorKey: "overdue",
      meta: { numeric: true },
      header: t.overdue,
      cell: ({ row }) => (
        <Badge tone={row.original.overdue ? "warning" : "neutral"}>
          {row.original.overdue}
        </Badge>
      ),
    },
  ];
  return (
    <ScreenLayout
      page={workload ? "team:workload" : "team:people"}
      evidence={responseEvidence(query.data)}
    >
      <Toolbar
        search={
          <Input
            label={t.search}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        }
      >
        <label className="check-label">
          <Checkbox
            label={system.activeOnly}
            checked={activeOnly}
            onChange={setActiveOnly}
          />
          {system.activeOnly}
        </label>
        {workload && (
          <PeriodPicker
            mode="date"
            label={t.week}
            value={week}
            onChange={(v) => {
              if (v) setWeek(monday(v));
            }}
          />
        )}
        <span className="grow" />
        <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
      </Toolbar>
      <State query={query} />
      {query.data && (
        <>
          <ScreenBlock id="summary" title={motionCopy.blockTitles.summary}>
            <div className="p13b-kpis">
              <Kpi
                label={t.active}
                hint={t.team}
                value={query.data.items.filter((p) => p.active).length}
              />
              <Kpi
                label={t.open}
                value={<ExplainValue request={count()}>{query.data.open_tasks}</ExplainValue>}
              />
              <Kpi
                label={t.overdue}
                value={<ExplainValue request={count({ overdue: true })}>{query.data.overdue}</ExplainValue>}
              />
              <Kpi
                label={t.unassigned}
                value={<ExplainValue request={count({ unassigned: true })}>{query.data.unassigned}</ExplainValue>}
              />
            </div>
          </ScreenBlock>
          <ScreenBlock id="people" title={motionCopy.blockTitles.people}>
            <Card title={workload ? t.tabs.workload : t.tabs.people}>
              <p className="small muted">
                {workload
                  ? t.visible + ". " + t.reassignTask
                  : t.visible}
              </p>
              <AttentionFilter {...filtered.controls} />
              {query.data.items.length ? (
                <DataTable
                  defaultVisible={(ids) => (workload ? ids : ids.slice(0, 6))}
                  tableId={workload ? "team.workload.t15" : "team.team.1"}
                  caption={workload ? t.tabs.workload : t.tabs.people}
                  data={filtered.rows}
                  columns={columns}
                />
              ) : (
                <EmptyState title={t.noData} reason={t.noPeople} />
              )}
            </Card>
          </ScreenBlock>
          {workload && (
            <TaskList
              me={me}
              select={select}
              people={query.data.items}
              employee={
                me.roles.some((r) => ["head", "admin"].includes(r))
                  ? undefined
                  : query.data.items.find((p) => p.is_self)?.id
              }
            />
          )}
        </>
      )}
      <Inspector
        open={!!person}
        onOpenChange={(open) => {
          if (!open) setPerson(undefined);
        }}
        title={person?.name ?? t.person}
      >
        {person && (
          <div className="stack">
            <Badge>{person.active ? t.active : t.inactive}</Badge>
            <p>{person.role_names.join(", ")}</p>
            <DrillLink
              href={`/tasks?assignee_id=${encodeURIComponent(person.id)}`}
              title={`${t.open}: ${person.name}`}
            />
            <p>{person.responsibilities.join(", ") || t.noArea}</p>
            {person.can_assign_roles && (
              <PersonRoles
                person={person}
                roles={roleDrafts[person.id] ?? person.roles}
                changed={(roles) =>
                  setRoleDrafts((drafts) => ({ ...drafts, [person.id]: roles }))
                }
                saved={() => {
                  setRoleDrafts({});
                  setPerson(undefined);
                }}
              />
            )}
            <TaskList
              key={person.id}
              me={me}
              select={select}
              people={query.data?.items ?? []}
              employee={person.id}
            />
          </div>
        )}
      </Inspector>
    </ScreenLayout>
  );
}

function TaskList({
  me,
  select,
  people,
  employee,
}: {
  me: Me;
  select: (item: SearchItem) => void;
  people: Person[];
  employee?: string;
}) {
  const [cursor, setCursor] = useState<string>();
  const [assignments, setAssignments] = useState<Record<string, string>>({});
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...teamKey, "tasks", employee, cursor],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/tasks", {
          params: {
            query: {
              assignee_id: employee ?? "",
              status: "active",
              limit: 50,
              cursor,
            },
          },
          signal,
        }),
      ),
  });
  const mutation = useMutation({
    mutationFn: ({
      id,
      version,
      assignee_id,
    }: {
      id: string;
      version: number;
      assignee_id: string | null;
    }) =>
      result(
        api.PATCH("/v3/tasks/{identity}", {
          params: { path: { identity: id } },
          body: { version, assignee_id },
        }),
      ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: teamKey }),
        client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <section className="stack p13b-tasks">
      <h3>{t.open}</h3>
      <State query={query} />
      <Failure error={mutation.error} />
      {query.data?.items.map((task) => (
        <div
          className="p13b-task"
          key={task.id}
          data-p24-drag-task={task.id}
          draggable={me.permissions.includes("team.write")}
          onDragStart={(e) => taskDrag(e, task)}
        >
          <div>
            <Button
              variant="ghost"
              title={task.title}
              onClick={() =>
                select({ kind: "task", id: task.id, title: task.title })
              }
            >
              {task.title}
            </Button>
            <p className="small muted">
              <DateValue value={task.due_at} />
            </p>
          </div>
          {me.permissions.includes("team.write") && (
            <div className="p13b-task-actions">
              <Select
                label={t.assignee}
                accessibleLabel={`${t.assignee} · ${task.title}`}
                value={assignments[task.id] ?? task.assignee_id ?? "none"}
                onChange={(v) =>
                  setAssignments({ ...assignments, [task.id]: v })
                }
                options={[
                  { value: "none", label: t.unassigned },
                  ...people
                    .filter(
                      (p) =>
                        p.active &&
                        p.linked &&
                        (p.effective_roles ?? p.roles).includes(task.role),
                    )
                    .map((p) => ({ value: p.id, label: p.name })),
                ]}
              />
              <Button
                disabled={
                  mutation.isPending ||
                  !assignments[task.id] ||
                  assignments[task.id] === (task.assignee_id ?? "none")
                }
                onClick={() =>
                  mutation.mutate({
                    id: task.id,
                    version: task.version,
                    assignee_id:
                      assignments[task.id] === "none"
                        ? null
                        : assignments[task.id],
                  })
                }
              >
                {t.reassign}
              </Button>
            </div>
          )}
        </div>
      ))}
      {query.data?.items.length === 0 && <p className="muted">{t.noTasks}</p>}
      {query.data?.next_cursor && (
        <Button onClick={() => setCursor(query.data?.next_cursor ?? undefined)}>
          {t.more}
        </Button>
      )}
    </section>
  );
}
