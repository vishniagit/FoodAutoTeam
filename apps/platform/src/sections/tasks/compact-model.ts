import type { Task } from "./model";
import { compactCopy as t } from "./copy";
import { todayMoscow, addDays } from "./quick-parser";
import { p3 } from "../../i18n/p3";
const taskDateFormat = new Intl.DateTimeFormat("ru-RU", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "Europe/Moscow",
});
export type TaskView = keyof typeof t.views;
export type Grouping = keyof typeof t.groups;
export function dueDay(task: Task) {
  return task.due_at ? todayMoscow(new Date(task.due_at)) : "";
}
export function visibleTasks(
  tasks: Task[],
  view: TaskView,
  ownIds: string[],
  today = todayMoscow(),
) {
  return tasks.filter((task) => {
    const due = dueDay(task),
      active = !["done", "cancelled"].includes(task.status);
    switch (view) {
      case "inbox":
        return (
          active &&
          !!task.assignee_id &&
          ownIds.includes(task.assignee_id) &&
          (!due || task.status === "open")
        );
      case "today":
        return active && !!due && due <= today;
      case "upcoming":
        return active && !!due && due > today && due <= addDays(today, 14);
      case "undated":
        return !due;
      default:
        return true;
    }
  });
}
export function sortedTasks(tasks: Task[]) {
  return [...tasks].sort(
    (a, b) =>
      Number(b.priority === "high") - Number(a.priority === "high") ||
      (dueDay(a) || "9999").localeCompare(dueDay(b) || "9999") ||
      a.id.localeCompare(b.id),
  );
}
export function groupTasks(
  tasks: Task[],
  grouping: Grouping,
  today = todayMoscow(),
) {
  const groups = new Map<
    string,
    { key: string; label: string; items: Task[] }
  >();
  for (const task of sortedTasks(tasks)) {
    let key = "all",
      label: string = t.views.all;
    if (grouping === "status") {
      key = task.status;
      label = p3.statuses[task.status];
    }
    if (grouping === "assignee") {
      key = task.assignee_id || "none";
      label = task.assignee_name || t.unassigned;
    }
    if (grouping === "product") {
      key = task.product?.id || "none";
      label = task.product?.code || t.noProduct;
    }
    if (grouping === "due") {
      const due = dueDay(task);
      key = !due ? "undated" : due < today ? "overdue" : due;
      label = !due
        ? t.noDue
        : due < today
          ? t.overdue
          : due === today
            ? t.today
            : dueLabel(task.due_at);
    }
    if (!groups.has(key)) groups.set(key, { key, label, items: [] });
    groups.get(key)!.items.push(task);
  }
  return [...groups.values()].sort((a, b) =>
    grouping === "due"
      ? (a.key === "overdue"
          ? "0"
          : a.key === "undated"
            ? "z"
            : a.key
        ).localeCompare(
          b.key === "overdue" ? "0" : b.key === "undated" ? "z" : b.key,
        )
      : 0,
  );
}
export function dueLabel(value: string | null) {
  return value ? taskDateFormat.format(new Date(value)) : t.noDue;
}
export function nextTask(
  ids: string[],
  current: string | undefined,
  delta: number,
) {
  if (!ids.length) return undefined;
  const index = current ? ids.indexOf(current) : -1;
  return ids[
    Math.max(
      0,
      Math.min(
        ids.length - 1,
        index < 0 ? (delta < 0 ? ids.length - 1 : 0) : index + delta,
      ),
    )
  ];
}
export function taskKey(
  e: Pick<
    KeyboardEvent,
    "key" | "ctrlKey" | "metaKey" | "altKey" | "isComposing"
  >,
  editing: boolean,
) {
  if (e.isComposing || editing || e.altKey) return undefined;
  if (e.ctrlKey || e.metaKey)
    return e.key.toLowerCase() === "n" ? "new" : undefined;
  const map: Record<string, string> = {
    n: "new",
    ArrowDown: "next",
    j: "next",
    ArrowUp: "previous",
    k: "previous",
    Enter: "open",
    x: "select",
    " ": "complete",
    e: "title",
    a: "assign",
    d: "due",
    p: "priority",
    l: "labels",
    Delete: "archive",
    Escape: "close",
    "?": "help",
  };
  return map[e.key];
}
