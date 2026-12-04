import { t15 } from "./t15-copy";
import { Package } from "lucide-react";
import { compactCopy as t } from "./copy";
import { t1 } from "./t1-copy";
import { dueLabel, dueDay, sourceLabel } from "./compact-model";
import { todayMoscow } from "./quick-parser";
import type { Task } from "./model";
import { useCompanyTypes } from "../automation/data";
import "../automation/k10.css";
export function TaskChips({
  task,
  assign,
}: {
  task: Task;
  assign?: () => void;
}) {
  const types = useCompanyTypes(true);
  const type = types.data?.items.find((type) => type.code === task.type_code);
  const day = dueDay(task),
    today = todayMoscow(),
    closed = ["done", "cancelled"].includes(task.status);
  return (
    <span className="p31-chips">
      {!!task.blocked_by?.length && (
        <span
          className="p31-chip"
          title={`${t15.waits}: ${task.blocked_by.map((t) => t.title).join(", ")}`}
        >
          {t15.waits}: {task.blocked_by[0].title}
        </span>
      )}
      {type && (
        <span className="k10-chip" title={type.name}>
          {type.name}
        </span>
      )}
      {task.stage && (
        <span className="k10-chip" title={task.stage}>
          {task.stage}
        </span>
      )}
      {(task.labels ?? []).slice(0, 2).map((label) => (
        <span className="p31-chip v6-task-label" key={label} title={label}>
          {label}
        </span>
      ))}
      {task.approval_state && task.approval_state !== "none" && (
        <span
          className="p31-chip t1-review"
          title={t1.states[task.approval_state]}
        >
          {t1.states[task.approval_state]}
          {task.approval_state === "in_review" &&
            ` · ${task.approval_current}/${task.approval_total}`}
        </span>
      )}
      <span className="t1-source" title={sourceLabel(task)}>
        {sourceLabel(task)}
      </span>
      {task.product && (
        <span className="p31-product" title={task.product.name}>
          {task.photo_url ? (
            <img
              width="20"
              height="20"
              alt=""
              src={task.photo_url}
              loading="lazy"
            />
          ) : (
            <Package size={20} aria-hidden="true" />
          )}
          <span>{task.product.code}</span>
        </span>
      )}
      {day && (
        <time
          className="p31-chip p31-due"
          data-due={
            !closed && day < today
              ? "overdue"
              : !closed && day === today
                ? "today"
                : "later"
          }
          dateTime={task.due_at!}
          title={`${!closed && day < today ? t.overdue : t.groups.due} · ${dueLabel(task.due_at)}`}
        >
          {day === today ? t.today : dueLabel(task.due_at)}
        </time>
      )}
      {task.assignee_name ? (
        <span
          className="p31-avatar"
          role="img"
          title={task.assignee_name}
          aria-label={task.assignee_name}
        >
          {task.assignee_name
            .split(/\s+/)
            .filter((n) => /\p{L}/u.test(n))
            .slice(0, 2)
            .map((n) => n[0])
            .join("")}
        </span>
      ) : assign ? (
        <button className="t1-assign" onClick={assign}>{t1.assign}</button>
      ) : <span className="muted small">{t.unassigned}</span>}
    </span>
  );
}
