import { fireEvent, render, screen, cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { parseQuick } from "./quick-parser";
import { RepeatFields } from "./RepeatFields";
import { taskResult } from "./t15-api";
afterEach(cleanup);
it("extracts a weekly series alongside ordinary quick-create tokens", () => {
  const value = parseQuick(
    "Проверить остатки каждый понедельник завтра !высокий",
    [],
    [],
    new Date("2026-11-18T10:00:00Z"),
  );
  expect(value.title).toBe("Проверить остатки");
  expect(value.repeat).toEqual({ every: "week", weekday: 0, weekdays: [0] });
  expect(value.due_on).toBe("2026-11-19");
  expect(value.priority).toBe("high");
});
it("keeps unknown recurrence prose in the title", () => {
  expect(parseQuick("Проверить каждый товар").title).toBe(
    "Проверить каждый товар",
  );
  expect(parseQuick("Проверять по будням").repeat?.every).toBe("workday");
});
it("selects several weekdays without dropping the initial day", () => {
  const change = vi.fn();
  render(
    <RepeatFields
      value={{ every: "week", weekday: 0, weekdays: [0] }}
      change={change}
    />,
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "Ср" }));
  expect(change).toHaveBeenCalledWith(
    expect.objectContaining({ weekdays: [0, 2] }),
  );
});
it("surfaces the server explanation for an incomplete parent", async () => {
  await expect(
    taskResult(
      Promise.resolve({
        response: new Response(null, { status: 409 }),
        error: { detail: "Есть открытые подзадачи" },
      }),
    ),
  ).rejects.toThrow("Есть открытые подзадачи");
});
it("preserves an existing last-working-day schedule", () => {
  render(
    <RepeatFields value={{ every: "month", monthday: -1 }} change={vi.fn()} />,
  );
  expect(
    screen.getByRole("combobox", { name: "Число месяца" }).textContent,
  ).toBe("Последний рабочий день");
  expect(screen.queryByRole("spinbutton")).toBeNull();
});
