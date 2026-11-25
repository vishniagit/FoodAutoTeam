import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import { useTaskMutation } from "./queries";
import type { Board, Task } from "./model";
it("rolls an optimistic card move back when the server rejects its version", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const key = ["platform", "tasks", "board", {}];
  const initial: Board = {
    columns: [
      {
        status: "open",
        total: 1,
        attention_total: 0,
        next_cursor: null,
        items: [{ id: "one", status: "open" } as Task],
      },
      { status: "in_progress", total: 0, attention_total: 0, next_cursor: null, items: [] },
    ],
  };
  client.setQueryData(key, initial);
  let reject: ((value: unknown) => void) | undefined;
  const request = vi.spyOn(mockApi, "POST").mockImplementation(
    () =>
      new Promise((_, fail) => {
        reject = fail;
      }),
  );
  const hook = renderHook(() => useTaskMutation(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  act(() =>
    hook.result.current.mutate({
      id: "one",
      body: { version: 1, status: "in_progress" },
    }),
  );
  await waitFor(() =>
    expect(client.getQueryData<Board>(key)?.columns[1].items).toHaveLength(1),
  );
  act(() => reject?.(new Error("version conflict")));
  await waitFor(() => expect(hook.result.current.isError).toBe(true));
  expect(client.getQueryData(key)).toEqual(initial);
  request.mockRestore();
  client.clear();
});

it("finishes a confirmed transition while background refresh is still pending", async () => {
  const client = new QueryClient();
  const refresh = vi
    .spyOn(client, "invalidateQueries")
    .mockReturnValue(new Promise(() => {}));
  const post = vi.spyOn(mockApi, "POST").mockResolvedValue({
    data: {
      item: { id: "one", status: "done", version: 2 },
      undo_id: null,
      undo_until: null,
    },
    response: new Response("{}"),
  } as never);
  const hook = renderHook(() => useTaskMutation(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  act(() =>
    hook.result.current.mutate({
      id: "one",
      body: { version: 1, status: "done" },
    }),
  );
  await waitFor(() => expect(hook.result.current.isSuccess).toBe(true));
  expect(
    client.getQueryData(["platform", "tasks", "detail", "one"]),
  ).toMatchObject({ status: "done" });
  hook.unmount();
  post.mockRestore();
  refresh.mockRestore();
  client.clear();
});

it("rolls back edited fields on CAS without overwriting another row", async () => {
  const { useTaskInteractions } = await import("./interactions");
  const { ApiError } = await import("../../shell/model");
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const key = ["platform", "tasks", "compact", {}];
  const initial = {
    id: "one",
    status: "in_progress",
    title: "Старое название",
    priority: "normal",
    due_at: null,
    version: 1,
  } as Task;
  const other = { ...initial, id: "two", title: "Другая задача" };
  client.setQueryData(key, { pages: [{ items: [initial, other] }] });
  let reject: ((reason: unknown) => void) | undefined;
  const request = vi.spyOn(mockApi, "POST").mockImplementation(
    () =>
      new Promise((_, fail) => {
        reject = fail;
      }),
  );
  const hook = renderHook(() => useTaskInteractions(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  let failure: unknown;
  act(() => {
    void hook.result.current
      .save(initial, {
        title: "Новое название",
        priority: "high",
        due_on: "2026-11-20",
      })
      .catch((e) => {
        failure = e;
      });
  });
  await waitFor(() =>
    expect(
      client.getQueryData<{ pages: { items: Task[] }[] }>(key)?.pages[0]
        .items[0].priority,
    ).toBe("high"),
  );
  client.setQueryData(key, (old: { pages: { items: Task[] }[] }) => ({
    pages: [
      {
        items: [
          old.pages[0].items[0],
          { ...other, title: "Параллельная правка" },
        ],
      },
    ],
  }));
  act(() => reject?.(new ApiError(409)));
  await waitFor(() => expect(failure).toBeInstanceOf(ApiError));
  const rows = client.getQueryData<{ pages: { items: Task[] }[] }>(key)!
    .pages[0].items;
  expect(rows[0]).toEqual(initial);
  expect(rows[1].title).toBe("Параллельная правка");
  hook.unmount();
  request.mockRestore();
  client.clear();
});
