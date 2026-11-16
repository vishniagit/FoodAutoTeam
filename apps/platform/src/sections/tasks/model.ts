import type { components } from "../../api/schema";
export type Task = components["schemas"]["TaskItem"];
export type TaskDetail = components["schemas"]["TaskDetail"];
export type TaskPage = components["schemas"]["TaskPage"];
export type Board = components["schemas"]["TaskBoard"];
export type TaskStatus = Task["status"];
export type Filters = Required<components["schemas"]["TaskPreferences"]>;
export const defaultFilters: Filters = {
  view: "list",
  scope: "team",
  overdue: false,
  assignee_id: "",
  source: "",
  status: "active",
};
export function taskQuery(filters: Filters) {
  return {
    scope: filters.scope,
    overdue: filters.overdue,
    assignee_id: filters.assignee_id,
    source: filters.source,
    status: filters.status,
  };
}
export function exportTaskQuery(filters: Filters, month: string) {
  return {
    ...taskQuery(filters),
    ...(filters.view === "calendar"
      ? {
          due_from: `${month}-01`,
          due_until: monthDays(month).at(-1),
        }
      : {}),
  };
}
export const taskRef = (task: Pick<Task, "id" | "title">) => ({
  kind: "task" as const,
  id: task.id,
  title: task.title,
});
export function moveBoard(board: Board, id: string, status: TaskStatus): Board {
  const item = board.columns.flatMap((c) => c.items).find((t) => t.id === id);
  if (!item || item.status === status) return board;
  return {
    columns: board.columns.map((c) => ({
      ...c,
      total:
        c.total + (c.status === status ? 1 : c.status === item.status ? -1 : 0),
      items:
        c.status === status
          ? [{ ...item, status }, ...c.items.filter((t) => t.id !== id)]
          : c.items.filter((t) => t.id !== id),
    })),
  };
}
export function moscowDate(value: string | null) {
  if (!value) return "";
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(
    new Date(value),
  );
}
export function monthDays(month: string) {
  const [year, m] = month.split("-").map(Number);
  return Array.from(
    { length: new Date(Date.UTC(year, m, 0)).getUTCDate() },
    (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`,
  );
}
export function shiftMonth(month: string, direction: number) {
  const [year, m] = month.split("-").map(Number);
  return new Date(Date.UTC(year, m - 1 + direction, 1))
    .toISOString()
    .slice(0, 7);
}
