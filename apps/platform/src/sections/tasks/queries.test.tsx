import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { api } from "../../api/client";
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
        next_cursor: null,
        items: [{ id: "one", status: "open" } as Task],
      },
      { status: "in_progress", total: 0, next_cursor: null, items: [] },
    ],
  };
  client.setQueryData(key, initial);
  let reject: ((value: unknown) => void) | undefined;
  const request = vi.spyOn(api, "PATCH").mockImplementation(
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
