import { expect, it } from "vitest";
import { groupTasks, nextTask, taskKey, taskOverview, visibleTasks } from "./compact-model";
import type { Task } from "./model";
const row = (id: string, due_at: string | null, priority = "normal") =>
  ({ id, due_at, priority, status: "open", assignee_id: "me" }) as Task;
it("navigates boundaries, missing selection and the empty list", () => {
  expect(nextTask(["a", "b", "c"], undefined, 1)).toBe("a");
  expect(nextTask(["a", "b", "c"], undefined, -1)).toBe("c");
  expect(nextTask(["a", "b", "c"], "a", -1)).toBe("a");
  expect(nextTask(["a", "b", "c"], "b", 1)).toBe("c");
  expect(nextTask(["a", "b", "c"], "c", 1)).toBe("c");
  expect(nextTask([], undefined, 1)).toBeUndefined();
});
it("does not intercept text editing, composition or Ctrl+K", () => {
  const key = (value: string, extra = {}) => ({
    key: value,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    isComposing: false,
    ...extra,
  });
  expect(taskKey(key("j"), true)).toBeUndefined();
  expect(taskKey(key("k", { ctrlKey: true }), false)).toBeUndefined();
  expect(taskKey(key("n", { ctrlKey: true }), false)).toBe("new");
  expect(
    taskKey(key("ArrowDown", { isComposing: true }), false),
  ).toBeUndefined();
  expect(taskKey(key("ArrowDown"), false)).toBe("next");
  expect(taskKey(key(" "), false)).toBe("complete");
});
it("uses Moscow days for today, upcoming and undated views", () => {
  const tasks = [
    row("overdue", "2026-11-15T15:00:00Z"),
    row("today", "2026-11-15T21:00:00Z"),
    row("future", "2026-11-30T15:00:00Z"),
    row("far", "2026-12-01T15:00:00Z"),
    row("none", null),
  ];
  expect(
    visibleTasks(tasks, "today", [], "2026-11-16").map((t) => t.id),
  ).toEqual(["overdue", "today"]);
  expect(
    visibleTasks(tasks, "upcoming", [], "2026-11-16").map((t) => t.id),
  ).toEqual(["future"]);
  expect(
    visibleTasks(tasks, "undated", [], "2026-11-16").map((t) => t.id),
  ).toEqual(["none"]);
  expect(visibleTasks(tasks, "inbox", ["me"], "2026-11-16")).toHaveLength(5);
});
it("sorts priority then deadline within each group without modifying input", () => {
  const tasks = [
    row("a", "2026-11-18T15:00:00Z"),
    row("b", null, "high"),
    row("c", "2026-11-17T15:00:00Z", "high"),
  ];
  expect(groupTasks(tasks, "status")[0].items.map((t) => t.id)).toEqual([
    "c",
    "b",
    "a",
  ]);
  expect(tasks.map((t) => t.id)).toEqual(["a", "b", "c"]);
});

it("retains a safe task sheet and view through authentication", async () => {
  const { safeReturn } = await import("../../shell/model");
  expect(safeReturn("/tasks?view=today&task=a-1")).toBe(
    "/tasks?view=today&task=a-1",
  );
  expect(safeReturn("/tasks?view=unknown")).toBe("/home");
  expect(safeReturn("/tasks?task=../../secret")).toBe("/home");
  expect(safeReturn("/tasks?task=a&task=b")).toBe("/home");
  expect(safeReturn("/tasks?task=a#external")).toBe("/home");
});

it("groups due dates into six ordered buckets and groups rules by source", async () => {
  const { ruleGroups, sourceLabel } = await import("./compact-model");
  const rows = [
    row("old", "2026-11-15T12:00:00Z"),
    row("today", "2026-11-16T12:00:00Z"),
    row("tomorrow", "2026-11-17T12:00:00Z"),
    row("week", "2026-11-20T12:00:00Z"),
    row("later", "2026-11-25T12:00:00Z"),
    row("none", null),
  ];
  expect(
    groupTasks(rows, "due", "2026-11-16").map((group) => group.label),
  ).toEqual([
    "Просрочено",
    "Сегодня",
    "Завтра",
    "На неделе",
    "Позже",
    "Без срока",
  ]);
  const rules = rows.slice(0, 2).map((task) => ({ ...task, source: "v2.s2" }));
  expect(sourceLabel(rules[0])).toBe("Правило · Склад");
  expect(
    ruleGroups([...rules, { ...rows[2], source: "manual" }])[0].items,
  ).toHaveLength(2);
  expect(groupTasks(rules, "source")).toHaveLength(1);
});

it("counts active tasks by the same Moscow day as the due-date groups", () => {
  const yesterday = row("before", "2026-12-15T20:59:59Z");
  const midnight = row("today", "2026-12-15T21:00:00Z");
  const items: Task[] = [
    { ...yesterday, status: "in_progress" },
    { ...midnight, approval_state: "in_review" },
    { ...yesterday, id: "closed", status: "done" },
    { ...yesterday, id: "void", status: "cancelled" },
    row("unscheduled", null),
  ];
  expect(taskOverview(items, "2026-12-16")).toEqual({ working: 1, reviewing: 1, overdue: 1 });
});
