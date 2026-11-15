import { statusTone } from "../../ui/status";
import { readable } from "../../i18n/readable";
import { Badge, Button, Checkbox } from "../../ui/primitives";
import { p3 as t } from "../../i18n/p3";
import { date } from "../../lib/format";
import type { SearchItem } from "../../shell/model";
import { moscowDate, taskRef, type Task } from "./model";
import { useRef, useState } from "react";
import { f3 } from "../autopilot/f3-copy";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { InlineEdit } from "../../ui/InlineEdit";
import { p24 } from "../../i18n/p24";
import { useTaskInteractions } from "./interactions";
import { taskDrag, useObjectFileDrop } from "../../ui/DragDrop";
export function TaskRow({
  task,
  select,
  inspect,
  checked,
  toggle,
}: {
  task: Task;
  select: (item: SearchItem) => void;
  inspect?: (item: SearchItem) => void;
  checked?: boolean;
  toggle?: (checked: boolean, shift: boolean) => void;
}) {
  const interaction = useTaskInteractions(),
    root = useRef<HTMLDivElement>(null);
  const selectionShift = useRef(false);
  const files = useObjectFileDrop("task", task.id);
  const [confirm, setConfirm] = useState<Task["status"]>();
  const closed = ["done", "cancelled"].includes(task.status);
  const transitions = task.allowed_transitions ?? [];
  const editable = task.can_update && !closed;
  const activate = (action: string) =>
    root.current
      ?.querySelector<HTMLButtonElement>(`[data-action="${action}"]`)
      ?.click();
  const status = async (value: string) => {
    if (["done", "cancelled"].includes(value)) {
      setConfirm(value as Task["status"]);
      return;
    }
    await interaction.save(task, { status: value as Task["status"] });
  };
  return (
    <ContextMenu
      label={task.title}
      actions={objectActions({
        open: () => select(taskRef(task)),
        tab: () => select(taskRef(task)),
        preview: inspect ? () => inspect(taskRef(task)) : undefined,
        edit: editable && inspect ? () => inspect(taskRef(task)) : undefined,
        assign:
          interaction.me?.permissions.includes("team.write") && !closed
            ? () => activate("assign")
            : undefined,
        status: transitions.length ? () => activate("status") : undefined,
        href: `/tasks/${encodeURIComponent(task.id)}`,
        code: task.id,
      })}
    >
      <div
        className="p24-task"
        ref={root}
        data-interaction-row
        data-task-id={task.id}
        data-selected={checked}
        draggable={
          !closed && !!interaction.me?.permissions.includes("team.write")
        }
        onDragStart={(e) => taskDrag(e, task)}
        {...files.handlers}
      >
        {toggle && (
          <span
            className="p24-select"
            onClickCapture={(e) => {
              selectionShift.current = e.shiftKey;
            }}
          >
            <Checkbox
              label={`${p24.select}: ${task.title}`}
              checked={checked ?? false}
              onChange={(v) => toggle(v, selectionShift.current)}
            />
          </span>
        )}
        <div className="p3-task-row">
          <div className="p3-task-main">
            <button
              className="text-link"
              data-action="open"
              onClick={() => select(taskRef(task))}
            >
              {task.title}
            </button>
            <small className="muted">
              {readable(task.source_name)} ·{" "}
              <InlineEdit
                action="assign"
                value={task.assignee_id ?? "none"}
                label={`${t.assignee}: ${task.title}`}
                disabled={
                  closed || !interaction.me?.permissions.includes("team.write")
                }
                options={interaction.assignees(task)}
                save={(v) =>
                  interaction.save(task, {
                    assignee_id: v === "none" ? null : v,
                  })
                }
                refresh={interaction.refresh}
              >
                {task.assignee_name || t.unassigned}
              </InlineEdit>
            </small>
          </div>
          <InlineEdit
            action="status"
            value={task.status}
            label={`${t.status}: ${task.title}`}
            disabled={!transitions.length}
            options={[task.status, ...transitions].map((value) => ({
              value,
              label:
                closed && value === "in_progress"
                  ? f3.reopen
                  : t.statuses[value],
            }))}
            save={status}
            refresh={interaction.refresh}
          >
            <Badge tone={statusTone(task.status)}>
              {t.statuses[task.status]}
            </Badge>
          </InlineEdit>
          <InlineEdit
            action="edit"
            type="date"
            value={moscowDate(task.due_at)}
            label={`${t.due}: ${task.title}`}
            disabled={!editable}
            save={(due_on) => interaction.save(task, { due_on })}
            refresh={interaction.refresh}
            required
          >
            <time
              className={task.bucket === "overdue" ? "p3-overdue" : "muted"}
              dateTime={task.due_at}
            >
              {date(moscowDate(task.due_at))}
            </time>
          </InlineEdit>
          {inspect && (
            <Button
              variant="ghost"
              aria-label={`${t.inspect}: ${task.title}`}
              onClick={() => inspect(taskRef(task))}
            >
              {t.inspect}
            </Button>
          )}
        </div>
        <ContextMenuButton label={`${p24.actions}: ${task.title}`} />
        {files.state}
        <TaskStatusConfirm
          value={confirm}
          close={() => setConfirm(undefined)}
          save={async () => {
            await interaction.save(task, { status: confirm! });
            setConfirm(undefined);
          }}
        />
      </div>
    </ContextMenu>
  );
}
import { Dialog } from "../../ui/overlays";
export function TaskStatusConfirm({
  value,
  close,
  save,
}: {
  value?: string;
  close: () => void;
  save: () => Promise<void>;
}) {
  const [error, setError] = useState(false),
    [busy, setBusy] = useState(false);
  return (
    <Dialog
      open={!!value}
      onOpenChange={(v) => {
        if (!v && !busy) close();
      }}
      title={p24.confirmTitle}
      description={f3.undoHint}
    >
      {error && <p role="alert">{p24.failed}</p>}
      <Button
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError(false);
          void save()
            .catch(() => setError(true))
            .finally(() => setBusy(false));
        }}
      >
        {p24.confirm}
      </Button>
    </Dialog>
  );
}
