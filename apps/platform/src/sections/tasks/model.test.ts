import { expect, it } from "vitest";
import {
  defaultFilters,
  exportTaskQuery,
  monthDays,
  moscowDate,
  moveBoard,
  shiftMonth,
  taskQuery,
  type Board,
  type Task,
} from "./model";
const task = { id: "one", status: "open" } as Task;
const board: Board = {
  columns: [
    { status: "open", items: [task], total: 120, attention_total: 0, next_cursor: "next" },
    { status: "in_progress", items: [], total: 3, attention_total: 0, next_cursor: null },
  ],
};
it("moves one card and server totals optimistically without losing pagination", () => {
  const moved = moveBoard(board, "one", "in_progress");
  expect(moved.columns.map((c) => c.total)).toEqual([119, 4]);
  expect(moved.columns[0].next_cursor).toBe("next");
  expect(moved.columns[1].items[0].status).toBe("in_progress");
  expect(board.columns[0].items).toHaveLength(1);
  expect(moveBoard(moved, "one", "in_progress")).toBe(moved);
});
it("uses Moscow calendar days across UTC midnight, leap years and year boundaries", () => {
  expect(moscowDate("2026-11-15T22:00:00Z")).toBe("2026-11-16");
  expect(monthDays("2028-02")).toHaveLength(29);
  expect(shiftMonth("2026-12", 1)).toBe("2027-01");
  expect(shiftMonth("2026-01", -1)).toBe("2025-12");
});
it("passes all persisted filters to every task view", () => {
  expect(
    taskQuery({
      ...defaultFilters,
      view: "calendar",
      scope: "mine",
      overdue: true,
      assignee_id: "person",
      source: "v2.s9",
    }),
  ).toEqual({
    scope: "mine",
    overdue: true,
    assignee_id: "person",
    source: "v2.s9",
    status: "active",
  });
});

it("exports the visible calendar month, including leap day", () => {
  expect(
    exportTaskQuery({ ...defaultFilters, view: "calendar" }, "2028-02"),
  ).toMatchObject({ due_from: "2028-02-01", due_until: "2028-02-29" });
  expect(
    exportTaskQuery(
      { ...defaultFilters, view: "list", source: "manual", scope: "mine" },
      "2028-02",
    ),
  ).toEqual({
    scope: "mine",
    overdue: false,
    assignee_id: "",
    source: "manual",
    status: "active",
  });
});
