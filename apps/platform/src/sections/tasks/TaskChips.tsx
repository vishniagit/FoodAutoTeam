import { MessageSquare, SignalHigh, SignalLow } from "lucide-react";
import { compactCopy as t } from "./copy";
import { dueLabel, dueDay } from "./compact-model";
import { todayMoscow } from "./quick-parser";
import type { Task } from "./model";
export function TaskChips({ task }: { task: Task }) {
  const day = dueDay(task),
    today = todayMoscow(),
    labels = task.labels ?? [];
  return (
    <span className="p31-chips">
      {labels.slice(0, 2).map((label) => (
        <span className="p31-chip p31-label" title={label} key={label}>
          {label}
        </span>
      ))}
      {labels.length > 2 && (
        <span className="p31-chip" title={labels.slice(2).join(", ")}>
          +{labels.length - 2}
        </span>
      )}
      {task.product && (
        <span className="p31-chip p31-product" title={task.product.name}>
          {task.product.code}
        </span>
      )}
      {day && (
        <time
          className="p31-chip p31-due"
          data-due={
            task.bucket === "overdue" || day < today
              ? "overdue"
              : day === today
                ? "today"
                : "later"
          }
          dateTime={task.due_at!}
          title={dueLabel(task.due_at)}
        >
          {day === today ? t.today : dueLabel(task.due_at)}
        </time>
      )}
      <span
        className="p31-priority"
        role="img"
        title={`${t.priority}: ${task.priority === "high" ? t.high : t.normal}`}
        aria-label={`${t.priority}: ${task.priority === "high" ? t.high : t.normal}`}
      >
        {task.priority === "high" ? (
          <SignalHigh size={15} />
        ) : (
          <SignalLow size={15} />
        )}
      </span>
      <span
        className="p31-avatar"
        role="img"
        title={task.assignee_name || t.unassigned}
        aria-label={task.assignee_name || t.unassigned}
      >
        {task.assignee_name
          ?.split(/\s+/)
          .filter((n) => /\p{L}/u.test(n))
          .slice(0, 2)
          .map((n) => n[0])
          .join("") || "—"}
      </span>
      {!!task.comment_count && (
        <span
          className="p31-comments"
          role="img"
          aria-label={`${task.comment_count} комментариев`}
        >
          <MessageSquare size={12} />
          {task.comment_count}
        </span>
      )}
    </span>
  );
}
