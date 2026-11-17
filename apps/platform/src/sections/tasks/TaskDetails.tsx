import { CustomFields } from "../../ui/CustomFields";
import { ApprovalChain } from "./ApprovalChain";
import { TaskStatusConfirm } from "./TaskRow";
import { f3 } from "../autopilot/f3-copy";
import { readable } from "../../i18n/readable";
import { TaskFields } from "./TaskFields";
import { TaskTypeFields } from "./TaskTypeFields";
import Attachments from "../../ui/Attachments";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { p3 as t } from "../../i18n/p3";
import { Button, Input, Select } from "../../ui/primitives";
import { date } from "../../lib/format";
import { detailKey, readTask, tasksKey, useTaskMutation } from "./queries";
import { type TaskStatus } from "./model";
import "./tasks.css";
import { ReorderList, useObjectFileDrop } from "../../ui/DragDrop";
import { useTaskInteractions } from "./interactions";
import { DrillLink } from "../../experience/Navigation";
import { n8 } from "../finance/n8-copy";
export default function TaskDetails({
  id,
  select,
  mode,
}: {
  mode?: "details" | "activity";
  id: string;
  select: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: detailKey(id),
    queryFn: () => readTask(id),
  });
  const client = useQueryClient();
  const mutation = useTaskMutation();
  const [comment, setComment] = useState(""),
    [step, setStep] = useState("");
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const comments = useMutation({
    mutationFn: ({ version, text }: { version: number; text: string }) =>
      result(
        api.POST("/v3/tasks/{identity}/comments", {
          params: { path: { identity: id } },
          body: { version, text },
        }),
      ),
    onSuccess: () => setComment(""),
    onError: (error) =>
      toast.error(
        error instanceof ApiError && error.status === 409
          ? t.conflict
          : t.failed,
      ),
    onSettled: () => client.invalidateQueries({ queryKey: tasksKey }),
  });
  const [confirmStatus, setConfirmStatus] = useState<TaskStatus>();
  const task = query.data;
  const interactions = useTaskInteractions();
  const files = useObjectFileDrop("task", id);
  const busy = mutation.isPending || comments.isPending;
  return (
    <div className="stack p3-task-detail" {...files.handlers}>
      {files.state}
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {task && (
        <>
          {mode !== "activity" && (
            <>
              <ApprovalChain task={task} />
              <TaskFields task={task} />
              <TaskTypeFields task={task} />
              <CustomFields
                entity="task"
                objectId={id}
                scope={task.type_code}
                canWrite={
                  task.can_update &&
                  !["done", "cancelled"].includes(task.status)
                }
              />
              <p className="muted small">{readable(task.source_name)}</p>
              {task.source === "finance.new_article" && (
                <DrillLink
                  href="/finance?tab=expenses&new_articles=1"
                  title={n8.mapping}
                />
              )}
              {!!task.allowed_transitions?.length && !busy && (
                <Select
                  label={t.move}
                  value={task.status}
                  options={[task.status, ...task.allowed_transitions].map(
                    (value) => ({ value, label: t.statuses[value] }),
                  )}
                  onChange={(status) => {
                    if (["done", "cancelled"].includes(status))
                      setConfirmStatus(status as TaskStatus);
                    else
                      mutation.mutate({
                        id,
                        body: {
                          version: task.version,
                          status: status as TaskStatus,
                        },
                      });
                  }}
                />
              )}
              <TaskStatusConfirm
                value={confirmStatus}
                close={() => setConfirmStatus(undefined)}
                save={async () => {
                  await mutation.mutateAsync({
                    id,
                    body: { version: task.version, status: confirmStatus! },
                  });
                  setConfirmStatus(undefined);
                }}
              />
              {["done", "cancelled"].includes(task.status) &&
                task.allowed_transitions?.includes("in_progress") && (
                  <Button
                    disabled={busy}
                    onClick={() =>
                      mutation.mutate({
                        id,
                        body: { version: task.version, status: "in_progress" },
                      })
                    }
                  >
                    {f3.reopen}
                  </Button>
                )}
              {!task.can_update && <p className="muted">{t.readonly}</p>}
              <section>
                <h3>{t.checklist}</h3>
                {task.can_update &&
                  !task.checklist_fixed &&
                  !["done", "cancelled"].includes(task.status) &&
                  task.checklist.length > 1 && (
                    <ReorderList
                      items={task.checklist}
                      label={t.checklist}
                      render={(item) => item.label}
                      disabled={busy}
                      onChange={(checklist) =>
                        interactions.save(task, { checklist })
                      }
                    />
                  )}
                {task.checklist.map((item, index) => (
                  <label className="inline" key={item.key || index}>
                    <input
                      type="checkbox"
                      checked={
                        checks[item.key || String(index)] ?? item.done ?? false
                      }
                      disabled={
                        !task.can_update ||
                        ["done", "cancelled"].includes(task.status) ||
                        busy
                      }
                      onChange={(event) => {
                        const done = event.target.checked;
                        const key = item.key || String(index);
                        setChecks((previous) => ({ ...previous, [key]: done }));
                        mutation.mutate(
                          {
                            id,
                            body: {
                              version: task.version,
                              checklist: task.checklist.map((row, i) =>
                                i === index ? { ...row, done } : row,
                              ),
                            },
                          },
                          {
                            onSettled: () =>
                              setChecks((previous) => {
                                const next = { ...previous };
                                delete next[key];
                                return next;
                              }),
                          },
                        );
                      }}
                    />
                    {item.label}
                  </label>
                ))}
                {!task.checklist.length && (
                  <p className="muted">{t.noChecklist}</p>
                )}
                {task.can_update &&
                  !["done", "cancelled"].includes(task.status) &&
                  !task.checklist_fixed && (
                    <form
                      className="p3-inline-form"
                      onSubmit={(event) => {
                        event.preventDefault();
                        if (!step.trim() || busy) return;
                        mutation.mutate(
                          {
                            id,
                            body: {
                              version: task.version,
                              checklist: [
                                ...task.checklist,
                                {
                                  key: "",
                                  label: step.trim(),
                                  done: false,
                                },
                              ],
                            },
                          },
                          { onSuccess: () => setStep("") },
                        );
                      }}
                    >
                      <Input
                        label={t.newStep}
                        value={step}
                        maxLength={300}
                        onChange={(event) => setStep(event.target.value)}
                      />
                      <Button type="submit" disabled={!step.trim() || busy}>
                        {t.addStep}
                      </Button>
                    </form>
                  )}
              </section>
              <section>
                <h3>{t.related}</h3>
                {task.product ? (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      select({
                        kind: "product",
                        id: task.product!.id,
                        title: task.product!.name,
                      })
                    }
                  >
                    {task.product.code} · {task.product.name}
                  </Button>
                ) : (
                  <p className="muted">{t.noRelated}</p>
                )}
              </section>
            </>
          )}
          {mode !== "details" && (
            <>
              <section>
                <Attachments
                  objectType="task"
                  objectId={task.id}
                  onChanged={() => {
                    void query.refetch();
                  }}
                />
                <h3>{t.comments}</h3>
                <ul className="p3-timeline" aria-label={t.comments}>
                  {task.comments.map((row) => (
                    <li key={row.id}>
                      <small className="muted">
                        {date(row.at)} · {row.author}
                      </small>
                      <p className="p3-description">{row.text}</p>
                    </li>
                  ))}
                </ul>
                {!task.comments.length && (
                  <p className="muted">{t.noComments}</p>
                )}
                {task.can_update && (
                  <form
                    className="stack"
                    onSubmit={(event) => {
                      event.preventDefault();
                      if (comment.trim() && !busy)
                        comments.mutate({
                          version: task.version,
                          text: comment.trim(),
                        });
                    }}
                  >
                    <label className="field-label">
                      {t.comment}
                      <textarea
                        className="input"
                        aria-label={t.comment}
                        value={comment}
                        maxLength={4000}
                        required
                        onChange={(event) => setComment(event.target.value)}
                      />
                    </label>
                    <Button type="submit" disabled={!comment.trim() || busy}>
                      {t.send}
                    </Button>
                  </form>
                )}
              </section>
              <section>
                <h3>{t.history}</h3>
                <ul className="p3-timeline" aria-label={t.history}>
                  {task.history.map((row, i) => (
                    <li key={`${row.at}:${i}`}>
                      <small className="muted">
                        {date(row.at)}
                        {row.actor ? ` · ${row.actor}` : ""}
                      </small>
                      <p>{row.text}</p>
                      {row.lines?.map((line, n) => (
                        <small className="muted" key={n}>
                          {line}
                        </small>
                      ))}
                    </li>
                  ))}
                </ul>
                {!task.history.length && <p className="muted">{t.noHistory}</p>}
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}
