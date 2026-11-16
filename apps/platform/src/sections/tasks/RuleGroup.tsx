import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import type { Task } from "./model";
import { TaskRow } from "./TaskRow";
import { useTaskInteractions } from "./interactions";
import { todayMoscow, addDays } from "./quick-parser";
import { t1 as t } from "./t1-copy";
import { compactCopy } from "./copy";
import type { SearchItem } from "../../shell/model";

/** "1 задача", "2 задачи", "5 задач". */
function tasksWord(n: number): string {
  const form = new Intl.PluralRules("ru-RU").select(n);
  return `${n} ${form === "one" ? "задача" : form === "few" ? "задачи" : "задач"}`;
}


export function RuleGroup({
  name,
  tasks,
  open,
  select,
}: {
  name: string;
  tasks: Task[];
  open: (task: Task) => void;
  select: (item: SearchItem) => void;
}) {
  const [expanded, setExpanded] = useState(false),
    [command, setCommand] = useState(""),
    [assignee, setAssignee] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(false);
  const actions = useTaskInteractions(),
    editable = tasks.every((task) => task.can_update);
  const people = (actions.people.data?.items ?? []).filter(
    (person) =>
      person.active &&
      person.linked &&
      tasks.every((task) => person.roles.includes(task.role)),
  );
  const title =
    name === t.sourceStock
      ? `Склад: ${tasks.length} товаров требуют внимания`
      : `${name}: ${tasksWord(tasks.length)}`;
  async function execute() {
    setBusy(true);
    setError(false);
    try {
      const receipts = await result(
        api.POST("/v3/interaction/task-batches", {
          body: {
            items: tasks.map((task) => ({
              id: task.id,
              version: task.version,
              ...(command === "postpone"
                ? { due_on: addDays(todayMoscow(), 7) }
                : command === "assign"
                  ? { assignee_id: assignee }
                  : { status: "cancelled" as const }),
            })),
          },
        }),
      );
      actions.offerUndo([receipts]);
      setCommand("");
    } catch {
      setError(true);
    } finally {
      setBusy(false);
      await actions.refresh();
    }
  }
  return (
    <section className="t1-rule-group" aria-label={title}>
      <div className="t1-rule-heading">
        <button
          className="p31-group-heading"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          <ChevronDown size={14} className={expanded ? "" : "p31-folded"} />
          {title}
        </button>
        {expanded && (
          <div className="t1-buttons">
            {editable && (
              <Button size="compact" onClick={() => setCommand("postpone")}>
                {t.postpone}
              </Button>
            )}
            {tasks.every((task) =>
              task.allowed_transitions?.includes("cancelled"),
            ) && (
              <Button size="compact" onClick={() => setCommand("close")}>
                {t.irrelevant}
              </Button>
            )}
            {editable && actions.me?.permissions.includes("team.write") && (
              <Button
                size="compact"
                onClick={() => {
                  setAssignee(people[0]?.id ?? "");
                  setCommand("assign");
                }}
              >
                {t.assign}
              </Button>
            )}
          </div>
        )}
      </div>
      {expanded &&
        tasks.map((task) => (
          <TaskRow
            key={task.id}
            task={task}
            select={select}
            inspect={() => open(task)}
          />
        ))}
      <Dialog
        open={!!command}
        onOpenChange={(v) => {
          if (!v && !busy) {
            setCommand("");
            setError(false);
          }
        }}
        title={
          command === "postpone"
            ? t.postpone
            : command === "assign"
              ? t.assign
              : t.irrelevant
        }
        description={`${tasksWord(tasks.length)}`}
      >
        {command === "assign" && (
          <Select
            label={t.assign}
            value={assignee}
            onChange={setAssignee}
            options={people.map((p) => ({ value: p.id, label: p.name }))}
          />
        )}
        {error && <p role="alert">{compactCopy.failed}</p>}
        <Button
          disabled={busy || (command === "assign" && !assignee)}
          onClick={() => void execute()}
        >
          {t.save}
        </Button>
      </Dialog>
    </section>
  );
}
