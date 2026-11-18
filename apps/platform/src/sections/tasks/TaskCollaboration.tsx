import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type SearchItem } from "../../shell/model";
import { Button, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DateValue, State } from "../../ui/Operations";
import { type TaskDetail, taskRef } from "./model";
import { tasksKey, useTaskMutation } from "./queries";
import { RepeatFields, type Repeat } from "./RepeatFields";
import { t15 as t } from "./t15-copy";
import { taskResult } from "./t15-api";
import "./t15.css";
type Schedule = components["schemas"]["ScheduleInput"];
export function seriesBody(task: TaskDetail, repeat: Repeat): Schedule {
  const series = task.series;
  return {
    ...repeat,
    interval_days: repeat.interval_days ?? 1,
    title: series?.title ?? task.title,
    role: series?.role ?? task.role,
    priority: (series?.priority ?? task.priority) as "normal" | "high",
    assignee_id: series?.assignee_id ?? task.assignee_id,
    sku_id: (series?.product?.id as string | undefined) ?? task.product?.id,
    active: true,
    due_days: series?.due_days ?? 0,
    move_to_workday: series?.move_to_workday ?? false,
    steps: series?.steps ?? [],
  };
}
export function TaskCollaboration({
  task,
  select,
}: {
  task: TaskDetail;
  select: (item: SearchItem) => void;
}) {
  const client = useQueryClient();
  const [title, setTitle] = useState(""),
    [search, setSearch] = useState(""),
    [edit, setEdit] = useState(false),
    [repeat, setRepeat] = useState<Repeat | null>(null);
  const mutation = useMutation({
    mutationFn: (run: () => Promise<unknown>) => run(),
    onSuccess: async () => {
      setTitle("");
      setSearch("");
      setEdit(false);
      await client.invalidateQueries({ queryKey: tasksKey });
      await client.invalidateQueries({
        queryKey: ["platform", "task-schedules"],
      });
    },
  });
  const tasks = useQuery({
    queryKey: [...tasksKey, "dependencies", search],
    enabled: search.trim().length >= 2,
    queryFn: () =>
      result(
        api.GET("/v3/tasks", {
          params: { query: { q: search, status: "all", limit: 15 } },
        }),
      ),
  });
  const canWrite = task.can_update,
    canAdd =
      canWrite &&
      !task.parent_id &&
      !["done", "cancelled"].includes(task.status);
  const saveSeries = (value: Schedule) =>
    mutation.mutate(() =>
      taskResult(
        api.PUT("/v3/tasks/{identity}/repeat", {
          params: {
            path: { identity: task.id },
            query: {
              version: task.version,
              schedule_version: task.series?.version,
            },
          },
          body: value,
        }),
      ),
    );
  return (
    <>
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      {task.parent_id && (
        <Button
          variant="ghost"
          onClick={() =>
            select({ kind: "task", id: task.parent_id!, title: t.subtasks })
          }
        >
          {t.subtasks}
        </Button>
      )}
      <section className="stack">
        <h3>{t.repeat}</h3>
        {task.series && (
          <p>
            {task.series.described} ·{" "}
            {task.series.active ? (
              <>
                {t.next}: <DateValue value={task.series.next_on} />
              </>
            ) : (
              t.paused
            )}
          </p>
        )}
        {canWrite && !task.parent_id && (
          <div className="row t15-wrap">
            <Button
              onClick={() => {
                setRepeat(
                  task.series
                    ? {
                        every: task.series.every as Repeat["every"],
                        weekday: task.series.weekday,
                        weekdays: task.series.weekdays,
                        monthday: task.series.monthday,
                        interval_days: task.series.interval_days,
                        anchor_on: task.series.anchor_on,
                      }
                    : { every: "week", weekday: 0, weekdays: [0] },
                );
                setEdit(true);
              }}
            >
              {t.editSeries}
            </Button>
            {task.series?.active && (
              <Button
                disabled={mutation.isPending}
                onClick={() =>
                  saveSeries({
                    ...seriesBody(task, {
                      every: task.series!.every as Repeat["every"],
                      weekday: task.series!.weekday,
                      weekdays: task.series!.weekdays,
                      monthday: task.series!.monthday,
                      interval_days: task.series!.interval_days,
                      anchor_on: task.series!.anchor_on,
                    }),
                    active: false,
                  })
                }
              >
                {t.stopSeries}
              </Button>
            )}
          </div>
        )}
      </section>
      {!task.parent_id && (
        <section className="stack">
          <h3>
            {t.subtasks} ·{" "}
            {t.progress(task.subtask_done ?? 0, task.subtask_total ?? 0)}
          </h3>
          {(task.subtasks ?? []).map((child) => (
            <div key={child.id} className="row t15-wrap">
              <SubtaskComplete child={child} />
              <Button variant="ghost" onClick={() => select(taskRef(child))}>
                {child.title}
              </Button>
            </div>
          ))}
          {canAdd && (
            <>
              <form
                className="p3-inline-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (title.trim().length >= 3)
                    mutation.mutate(() =>
                      taskResult(
                        api.POST("/v3/tasks", {
                          body: {
                            title: title.trim(),
                            role: task.role,
                            priority: "normal",
                            parent_id: task.id,
                            assignee_id: task.assignee_id,
                          },
                        }),
                      ),
                    );
                }}
              >
                <Input
                  label={t.subtask}
                  value={title}
                  minLength={3}
                  maxLength={200}
                  onChange={(e) => setTitle(e.target.value)}
                />
                <Button
                  type="submit"
                  disabled={
                    mutation.isPending ||
                    title.trim().length < 3 ||
                    (task.subtask_total ?? 0) >= 50
                  }
                >
                  {t.add}
                </Button>
              </form>
              {(task.subtask_done ?? 0) < (task.subtask_total ?? 0) && (
                <>
                  <p className="muted">{t.parentBlocked}</p>
                  <Button
                    disabled={mutation.isPending}
                    onClick={() =>
                      mutation.mutate(() =>
                        taskResult(
                          api.POST("/v3/tasks/{identity}/subtasks/close-all", {
                            params: { path: { identity: task.id } },
                            body: { version: task.version },
                          }),
                        ),
                      )
                    }
                  >
                    {t.closeAll}
                  </Button>
                </>
              )}
            </>
          )}
        </section>
      )}
      <section className="stack">
        <h3>{t.dependency}</h3>
        {(
          [
            [t.waits, task.blocked_by, true],
            [t.blocks, task.blocks, false],
          ] as const
        ).map(([label, links, waits]) => (
          <div key={label}>
            <h4>{label}</h4>
            {(links ?? []).map((link) => (
              <div className="row t15-wrap" key={link.id}>
                <Button variant="ghost" onClick={() => select(taskRef(link))}>
                  {link.title}
                </Button>
                {(waits ? canWrite : link.can_update) && (
                  <Button
                    variant="ghost"
                    aria-label={`${t.remove}: ${link.title}`}
                    disabled={mutation.isPending}
                    onClick={() =>
                      mutation.mutate(() =>
                        taskResult(
                          api.POST("/v3/tasks/{identity}/dependencies/remove", {
                            params: {
                              path: { identity: waits ? task.id : link.id },
                            },
                            body: {
                              version: waits ? task.version : link.version,
                              blocked_by_id: waits ? link.id : task.id,
                            },
                          }),
                        ),
                      )
                    }
                  >
                    {t.remove}
                  </Button>
                )}
              </div>
            ))}
          </div>
        ))}
        {canWrite && (
          <>
            <Input
              label={t.search}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {search.trim().length >= 2 && <State query={tasks} />}
            <ul className="t15-options">
              {(tasks.data?.items ?? [])
                .filter((item) => item.id !== task.id)
                .map((item) => (
                  <li key={item.id}>
                    <span>{item.title}</span>
                    <div className="row t15-wrap">
                      <Button
                        disabled={mutation.isPending}
                        onClick={() =>
                          mutation.mutate(() =>
                            taskResult(
                              api.POST("/v3/tasks/{identity}/dependencies", {
                                params: { path: { identity: task.id } },
                                body: {
                                  version: task.version,
                                  blocked_by_id: item.id,
                                },
                              }),
                            ),
                          )
                        }
                      >
                        {t.addWait}
                      </Button>
                      {item.can_update && (
                        <Button
                          disabled={mutation.isPending}
                          onClick={() =>
                            mutation.mutate(() =>
                              taskResult(
                                api.POST("/v3/tasks/{identity}/dependencies", {
                                  params: { path: { identity: item.id } },
                                  body: {
                                    version: item.version,
                                    blocked_by_id: task.id,
                                  },
                                }),
                              ),
                            )
                          }
                        >
                          {t.addBlock}
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
            </ul>
          </>
        )}
      </section>
      <Dialog
        open={edit}
        onOpenChange={setEdit}
        title={t.editSeries}
        description={t.repeat}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (repeat) saveSeries(seriesBody(task, repeat));
          }}
        >
          <RepeatFields value={repeat} change={setRepeat} allowNone={false} />
          {mutation.error && <p role="alert">{mutation.error.message}</p>}
          <Button type="submit" disabled={!repeat || mutation.isPending}>
            {t.save}
          </Button>
        </form>
      </Dialog>
    </>
  );
}
function SubtaskComplete({
  child,
}: {
  child: components["schemas"]["TaskLink"];
}) {
  const mutation = useTaskMutation();
  return (
    <>
      <input
        type="checkbox"
        aria-label={child.title}
        checked={["done", "cancelled"].includes(child.status)}
        disabled={
          !child.can_update ||
          ["done", "cancelled"].includes(child.status) ||
          mutation.isPending
        }
        onChange={() =>
          mutation.mutate({
            id: child.id,
            body: { version: child.version, complete: true },
          })
        }
      />
      {mutation.error && <span role="alert">{mutation.error.message}</span>}
    </>
  );
}
export function ConvertChecklist({
  task,
  index,
}: {
  task: TaskDetail;
  index: number;
}) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      taskResult(
        api.POST("/v3/tasks/{identity}/checklist/convert", {
          params: { path: { identity: task.id } },
          body: { version: task.version, index },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: tasksKey }),
  });
  return (
    <>
      <Button
        variant="ghost"
        disabled={mutation.isPending}
        onClick={() => mutation.mutate()}
      >
        {t.convert}
      </Button>
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
    </>
  );
}
