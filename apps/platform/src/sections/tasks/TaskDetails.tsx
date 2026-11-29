import { TaskCollaboration, ConvertChecklist } from "./TaskCollaboration";
import { TaskComments } from "./TaskComments";
import { t15 } from "./t15-copy";
import { CustomFields } from "../../ui/CustomFields";
import { ApprovalChain } from "./ApprovalChain";
import { TaskStatusConfirm } from "./TaskRow";
import { f3 } from "../autopilot/f3-copy";
import { readable } from "../../i18n/readable";
import { TaskFields } from "./TaskFields";
import { TaskTypeFields } from "./TaskTypeFields";
import Attachments from "../../ui/Attachments";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { p3 as t } from "../../i18n/p3";
import { Button, Input, Select } from "../../ui/primitives";
import { date } from "../../lib/format";
import { detailKey, readTask, useTaskMutation } from "./queries";
import { type TaskStatus } from "./model";
import "./tasks.css";
import { ReorderList, useObjectFileDrop } from "../../ui/DragDrop";
import { useTaskInteractions } from "./interactions";
import { DrillLink } from "../../experience/Navigation";
import { n8 } from "../finance/n8-copy";
import { connections } from "../settings/connections-copy";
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
  const mutation = useTaskMutation();
  const [step, setStep] = useState("");
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [confirmStatus, setConfirmStatus] = useState<TaskStatus>();
  const task = query.data;
  const interactions = useTaskInteractions();
  const files = useObjectFileDrop("task", id);
  const busy = mutation.isPending;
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
              <TaskCollaboration task={task} select={select} />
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
                    if (
                      ["done", "cancelled"].includes(status) ||
                      (status === "in_progress" && !!task.blocked_by?.length)
                    )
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
                message={
                  confirmStatus === "in_progress" && task.blocked_by?.length
                    ? t15.blocked
                    : undefined
                }
                confirmLabel={
                  confirmStatus === "in_progress" && task.blocked_by?.length
                    ? t15.startAnyway
                    : undefined
                }
                close={() => setConfirmStatus(undefined)}
                save={async () => {
                  await mutation.mutateAsync({
                    id,
                    body: {
                      version: task.version,
                      status: confirmStatus!,
                      ...(confirmStatus === "in_progress" &&
                      task.blocked_by?.length
                        ? { start_blocked: true }
                        : {}),
                    },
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
                  <div className="stack" key={item.key || index}>
                    <label className="inline">
                      <input
                        type="checkbox"
                        checked={
                          checks[item.key || String(index)] ??
                          item.done ??
                          false
                        }
                        disabled={
                          !task.can_update ||
                          ["done", "cancelled"].includes(task.status) ||
                          busy
                        }
                        onChange={(event) => {
                          const done = event.target.checked;
                          const key = item.key || String(index);
                          setChecks((previous) => ({
                            ...previous,
                            [key]: done,
                          }));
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
                    {task.can_update &&
                      !task.parent_id &&
                      !item.done &&
                      !task.checklist_fixed &&
                      !["done", "cancelled"].includes(task.status) && (
                        <ConvertChecklist task={task} index={index} />
                      )}
                  </div>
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
                    className="button-wrap"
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
                ) : task.source === "integration.connection_request" && task.href ? (
                  <DrillLink href={task.href} title={connections.stream} />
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
                <TaskComments task={task} />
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
