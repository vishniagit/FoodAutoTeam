import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Kpi,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Inspector, Tabs } from "../../ui/overlays";
import { DataTable } from "../../ui/data";
import {
  DateValue,
  Failure,
  Missing,
  State,
  record,
  rows,
  text,
} from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { date } from "../../lib/format";
import { filterPeople, monday, teamKey, type Person, type Tab } from "./model";
import { t } from "./copy";
import Processes from "./Processes";
import Chats from "./Chats";
import "./team.css";

export default function Team({
  me,
  id,
  select,
  go,
}: {
  me: Me;
  id?: string;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("people");
  const active = id ? "knowledge" : tab;
  return (
    <div className="stack dashboard-gap p13b-team" data-p13b-team={active}>
      <Tabs
        label={t.team}
        value={active}
        onChange={(value) => {
          if (id) go("/team");
          setTab(value as Tab);
        }}
        items={Object.entries(t.tabs).map(([value, label]) => ({
          value,
          label,
        }))}
      />
      {active === "people" || active === "workload" ? (
        <People
          key={active}
          me={me}
          workload={active === "workload"}
          select={select}
        />
      ) : active === "knowledge" ? (
        <Knowledge key={id ?? "list"} id={id} />
      ) : active === "processes" ? (
        <Processes me={me} select={select} />
      ) : (
        <Chats me={me} select={select} />
      )}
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
  const [q, setQ] = useState(""),
    [week, setWeek] = useState(() =>
      monday(new Date().toISOString().slice(0, 10)),
    );
  const [person, setPerson] = useState<Person>();
  const query = useQuery({
    queryKey: [...teamKey, "people", week],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/people", { params: { query: { week } }, signal }),
      ),
    staleTime: 60_000,
  });
  const columns: ColumnDef<Person>[] = [
    {
      accessorKey: "name",
      header: t.name,
      cell: ({ row }) => (
        <>
          <Button className="p13b-person-name" title={row.original.name} variant="ghost" onClick={() => setPerson(row.original)}>
            {row.original.name}
          </Button>
          {!row.original.active && (
            <small className="muted">{t.inactive}</small>
          )}
        </>
      ),
    },
    {
      id: "role",
      header: t.role,
      cell: ({ row }) => row.original.role_names.join(", "),
    },
    ...(workload
      ? (query.data?.items[0]?.weeks ?? []).map(
          (w, index): ColumnDef<Person> => ({
            id: w.start,
            header: date(w.start),
            cell: ({ row }) => row.original.weeks[index]?.tasks ?? <Missing />,
          }),
        )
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
    { accessorKey: "open_tasks", header: t.open },
    {
      accessorKey: "overdue",
      header: t.overdue,
      cell: ({ row }) => (
        <Badge tone={row.original.overdue ? "warning" : "neutral"}>
          {row.original.overdue}
        </Badge>
      ),
    },
  ];
  return (
    <>
      <Toolbar>
        <Input
          label={t.search}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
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
          <div className="p13b-kpis">
            <Kpi
              label={t.active}
              hint={t.team}
              value={query.data.items.filter((p) => p.active).length}
            />
            <Kpi
              label={t.open}
              hint={t.visible}
              value={query.data.open_tasks}
            />
            <Kpi
              label={t.overdue}
              hint={t.visible}
              value={query.data.overdue}
            />
            <Kpi
              label={t.unassigned}
              value={query.data.unassigned}
              hint={t.visible}
            />
          </div>
          <Card title={workload ? t.tabs.workload : t.tabs.people}>
            <p className="small muted">{t.visible}</p>
            {query.data.items.length ? (
              <DataTable
                caption={workload ? t.tabs.workload : t.tabs.people}
                data={filterPeople(query.data.items, q)}
                columns={columns}
              />
            ) : (
              <EmptyState title={t.noData} reason={t.noPeople} />
            )}
          </Card>
          {workload && (
            <TaskList me={me} select={select} people={query.data.items} />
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
            <p>{person.responsibilities.join(", ") || t.noArea}</p>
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
    </>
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
    <section className="stack">
      <h3>{t.open}</h3>
      <State query={query} />
      <Failure error={mutation.error} />
      {query.data?.items.map((task) => (
        <div className="p13b-task" key={task.id}>
          <div>
            <Button
              variant="ghost"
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
            <>
              <Select
                label={`${t.assignee} · ${task.title}`}
                value={assignments[task.id] ?? task.assignee_id ?? "none"}
                onChange={(v) =>
                  setAssignments({ ...assignments, [task.id]: v })
                }
                options={[
                  { value: "none", label: t.unassigned },
                  ...people
                    .filter(
                      (p) =>
                        p.active && p.linked && p.roles.includes(task.role),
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
            </>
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

function Knowledge({ id }: { id?: string }) {
  const [q, setQ] = useState(""),
    [selected, setSelected] = useState<string>();
  const identity = selected ?? id;
  const list = useQuery({
    queryKey: [...teamKey, "knowledge", q],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/knowledge", { params: { query: { q } }, signal }),
      ),
    staleTime: 60_000,
  });
  const detail = useQuery({
    queryKey: [...teamKey, "knowledge-detail", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/knowledge/{identity}", {
          params: { path: { identity: identity! } },
          signal,
        }),
      ),
    enabled: !!identity,
  });
  const articles = rows(list.data?.data.items);
  const content = record(detail.data?.data.content);
  return (
    <>
      <Toolbar>
        <Input
          label={t.articleSearch}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </Toolbar>
      <State query={list} />
      <div className="p13b-knowledge">
        <Card title={t.tabs.knowledge}>
          {articles.length
            ? articles.map((a) => {
                const d = record(a.document);
                return (
                  <div key={text(d.id)} className="p13b-article">
                    <Button
                      variant="ghost"
                      onClick={() => setSelected(text(d.id))}
                    >
                      {text(d.title)}
                    </Button>
                    <small className="muted">
                      {text(d.owner)} · <DateValue value={d.review_on} />
                    </small>
                  </div>
                );
              })
            : !list.isPending && (
                <EmptyState title={t.noArticles} reason={t.noArticlesReason} />
              )}
        </Card>
        {identity && (
          <Card>
            <State query={detail} />
            {detail.data && (
              <article className="stack">
                <h2>{text(content.title)}</h2>
                <p className="small muted">
                  {t.revision} {text(content.revision)} · {text(content.owner)}{" "}
                  · <DateValue value={content.review_on} />
                </p>
                {rows(content.sections).map((s) => (
                  <section key={text(s.key)}>
                    <h3>{text(s.title)}</h3>
                    <p className="p13b-text">{text(s.text)}</p>
                  </section>
                ))}
              </article>
            )}
          </Card>
        )}
      </div>
    </>
  );
}
