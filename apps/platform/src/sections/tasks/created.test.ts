import { afterEach, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import {
  announceTaskCreated,
  createdTaskVisible,
  type CreatedTaskEvent,
} from "./created";
import type { Task } from "./model";
const task = { id: "created", title: "Новая задача" } as Task;
afterEach(() => vi.restoreAllMocks());
it("checks the actual view including search, filters and calendar dates; pages until the created task is found", async () => {
  const get = vi
    .spyOn(mockApi, "GET")
    .mockResolvedValueOnce({
      data: { items: [], next_cursor: "page-2" },
      response: new Response(),
    } as never)
    .mockResolvedValueOnce({
      data: { items: [task], next_cursor: null },
      response: new Response(),
    } as never);
  const query = {
    view: "mine" as const,
    status: "waiting" as const,
    q: "Новая",
    due_from: "2026-11-01",
    due_until: "2026-11-30",
    source: "manual",
  };
  expect(await createdTaskVisible(task, query)).toBe(true);
  expect(get.mock.calls[1][1]).toMatchObject({
    params: { query: { ...query, cursor: "page-2" } },
  });
});
it("detects a task outside the selected view instead of treating creation as a failed write", async () => {
  vi.spyOn(mockApi, "GET").mockResolvedValue({
    data: { items: [], next_cursor: null },
    response: new Response(),
  } as never);
  expect(await createdTaskVisible(task, { view: "approvals_mine" })).toBe(
    false,
  );
});
it("invalidates every task surface and announces the result even when the current list excludes it", async () => {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
  const inspect = vi.fn();
  window.addEventListener("platform:inspect-task", inspect);
  await announceTaskCreated(client, task);
  expect(invalidate.mock.calls.map((call) => call[0]?.queryKey)).toEqual([
    ["platform", "tasks"],
    ["platform", "myday"],
    ["platform", "search"],
  ]);
  expect(inspect).toHaveBeenCalledOnce();
  const handled = (event: Event) => {
    (event as CustomEvent<CreatedTaskEvent>).detail.handled = true;
  };
  window.addEventListener("platform:task-created", handled);
  await announceTaskCreated(client, task);
  expect(inspect).toHaveBeenCalledOnce();
  window.removeEventListener("platform:inspect-task", inspect);
  window.removeEventListener("platform:task-created", handled);
});
it("formats the task deadline as a Russian date in Moscow, including the day boundary", async () => {
  const { dueLabel } = await import("./compact-model");
  expect(dueLabel("2026-11-17T22:00:00Z")).toBe("18.11.2026");
});
