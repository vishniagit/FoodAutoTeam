import { Badge, Button } from "../../ui/primitives";
import { p3 as t } from "../../i18n/p3";
import { date } from "../../lib/format";
import type { SearchItem } from "../../shell/model";
import { moscowDate, taskRef, type Task } from "./model";
export function TaskRow({
  task,
  select,
  inspect,
}: {
  task: Task;
  select: (item: SearchItem) => void;
  inspect?: (item: SearchItem) => void;
}) {
  return (
    <div className="p3-task-row">
      <div className="p3-task-main">
        <button className="text-link" onClick={() => select(taskRef(task))}>
          {task.title}
        </button>
        <small className="muted">
          {task.source_name} · {task.assignee_name || t.unassigned}
        </small>
      </div>
      <Badge tone={task.priority === "high" ? "warning" : "neutral"}>
        {t.statuses[task.status]}
      </Badge>
      <time
        className={task.bucket === "overdue" ? "p3-overdue" : "muted"}
        dateTime={task.due_at}
      >
        {date(moscowDate(task.due_at))}
      </time>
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
  );
}
