import { AttentionLabel } from "../../explain/AttentionLabel";
import { t15 } from "./t15-copy";
import { TaskChildren } from "./TaskChildren";
import { TaskCustomValues } from "./CustomTaskFields";
import { v6 } from "../../i18n/v6";
import { useEffect, useRef, useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import { Check, Circle, Clock3, Flag, ArrowUpRight } from "lucide-react";
import { Button, Checkbox } from "../../ui/primitives";
import type { SearchItem } from "../../shell/model";
import { taskRef, type Task } from "./model";
import { f3 } from "../autopilot/f3-copy";
import { p24 } from "../../i18n/p24";
import { p3 } from "../../i18n/p3";
import { compactCopy as t } from "./copy";
import { useTaskInteractions } from "./interactions";
import { taskDrag, useObjectFileDrop } from "../../ui/DragDrop";
import { TaskChips } from "./TaskChips";
export function TaskRow({
  task,
  select,
  inspect,
  checked,
  toggle,
  focused,
  onFocus,
  assign,
  selectionMode,
}: {
  task: Task;
  select: (item: SearchItem) => void;
  inspect?: (item: SearchItem) => void;
  checked?: boolean;
  toggle?: (checked: boolean, shift: boolean) => void;
  focused?: boolean;
  onFocus?: () => void;
  assign?: () => void;
  selectionMode?: boolean;
}) {
  const actions = useTaskInteractions(),
    files = useObjectFileDrop("task", task.id);
  const [confirm, setConfirm] = useState<Task["status"]>(),
    [menu, setMenu] = useState(false),
    [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined),
    long = useRef(false),
    shift = useRef(false);
  useEffect(() => () => clearTimeout(timer.current), []);
  const closed = ["done", "cancelled"].includes(task.status),
    transitions = task.allowed_transitions ?? [];
  const change = async (status: Task["status"]) => {
    setBusy(true);
    try {
      await actions.save(
        task,
        status === "done" && task.status === "open"
          ? { complete: true }
          : {
              status,
              ...(status === "in_progress" && task.blocked_by?.length
                ? { start_blocked: true }
                : {}),
            },
      );
    } finally {
      setBusy(false);
    }
  };
  const request = (status: Task["status"]) => {
    setMenu(false);
    if (
      ["done", "cancelled"].includes(status) ||
      (status === "in_progress" && !!task.blocked_by?.length)
    )
      setConfirm(status);
    else void change(status).catch(() => {});
  };
  return (
    <>
      {" "}
      <div
        className="p24-task p31-task"
        data-task-id={task.id}
        data-interaction-row
        data-selected={checked}
        data-selection={checked || selectionMode}
        data-priority={task.priority}
        data-focused={focused}
        data-closed={closed}
        tabIndex={focused ? 0 : -1}
        onFocus={onFocus}
        draggable={!busy && task.can_update}
        onDragStart={(e) => taskDrag(e, task)}
        {...files.handlers}
      >
        {toggle && (
          <span
            className="p24-select"
            onClickCapture={(e) => {
              shift.current = e.shiftKey;
            }}
          >
            <Checkbox
              label={`${p24.select}: ${task.title}`}
              checked={checked ?? false}
              onChange={(v) => toggle(v, shift.current)}
            />
          </span>
        )}
        <Popover.Root open={menu} onOpenChange={setMenu}>
          <Popover.Trigger asChild>
            <button
              type="button"
              className="p31-status"
              data-action="complete"
              aria-label={`${t.complete}: ${task.title}`}
              title={`${p3.statuses[task.status]} · ${t.status}`}
              disabled={busy || !transitions.length}
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                long.current = false;
                timer.current = setTimeout(() => {
                  long.current = true;
                  setMenu(true);
                }, 450);
              }}
              onPointerUp={() => clearTimeout(timer.current)}
              onPointerCancel={() => clearTimeout(timer.current)}
              onPointerLeave={() => clearTimeout(timer.current)}
              onContextMenu={(e) => {
                e.preventDefault();
                setMenu(true);
              }}
              onClick={(e) => {
                e.preventDefault();
                if (long.current) return;
                if (task.can_complete || transitions.includes("done"))
                  setConfirm("done");
                else setMenu(true);
              }}
            >
              {task.status === "done" ? (
                <Check size={16} />
              ) : task.status === "waiting" ? (
                <Clock3 size={16} />
              ) : (
                <Circle size={16} />
              )}
            </button>
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content
              className="popover p31-status-menu"
              sideOffset={4}
              aria-label={t.status}
            >
              {transitions.map((status) => (
                <Button
                  key={status}
                  variant="ghost"
                  onClick={() => request(status)}
                >
                  {p3.statuses[status]}
                </Button>
              ))}
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
        <span
          className="v6-task-priority"
          title={
            task.priority === "high" ? v6.priorities.high : v6.priorities.normal
          }
          role="img"
          aria-label={`${v6.priority}: ${task.priority === "high" ? v6.priorities.high : v6.priorities.normal}`}
        >
          {task.priority === "high" ? (
            <Flag size={14} />
          ) : (
            <span aria-hidden="true">—</span>
          )}
        </span>
        <button
          className="p31-task-title"
          title={task.title}
          data-action="open"
          onClick={(e) =>
            (e.ctrlKey || e.metaKey ? select : (inspect ?? select))(
              taskRef(task),
            )
          }
        >
          {task.title}
        </button>
        <AttentionLabel signal={task.attention} compact />
        <TaskCustomValues id={task.id} typeCode={task.type_code} />
        <TaskChips
          task={task}
          assign={
            task.can_update
              ? (assign ?? (inspect ? () => inspect(taskRef(task)) : undefined))
              : undefined
          }
        />
        <button
          className="v6-task-open"
          title={v6.fullPage}
          aria-label={`${v6.fullPage}: ${task.title}`}
          onClick={() => select(taskRef(task))}
        >
          <ArrowUpRight size={16} />
        </button>
        {files.state}
        <TaskStatusConfirm
          value={confirm}
          message={
            confirm === "in_progress" && task.blocked_by?.length
              ? t15.blocked
              : undefined
          }
          confirmLabel={
            confirm === "in_progress" && task.blocked_by?.length
              ? t15.startAnyway
              : undefined
          }
          close={() => setConfirm(undefined)}
          save={async () => {
            await change(confirm!);
            setConfirm(undefined);
          }}
        />
      </div>
      {!!task.subtask_total && <TaskChildren task={task} select={select} />}
    </>
  );
}
import { Dialog } from "../../ui/overlays";
export function TaskStatusConfirm({
  value,
  close,
  save,
  message,
  confirmLabel,
}: {
  message?: string;
  confirmLabel?: string;
  value?: string;
  close: () => void;
  save: () => Promise<void>;
}) {
  const [error, setError] = useState<string>(),
    [busy, setBusy] = useState(false);
  return (
    <Dialog
      open={!!value}
      onOpenChange={(v) => {
        if (!v && !busy) close();
      }}
      title={p24.confirmTitle}
      description={message ?? f3.undoHint}
    >
      {value && <p>{p3.statuses[value as Task["status"]]}</p>}
      {error && <p role="alert">{error}</p>}
      <Button
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError(undefined);
          void save()
            .catch((error: unknown) =>
              setError(
                error instanceof Error && error.message !== "409"
                  ? error.message
                  : p24.failed,
              ),
            )
            .finally(() => setBusy(false));
        }}
      >
        {confirmLabel ?? p24.confirm}
      </Button>
    </Dialog>
  );
}
