import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { layoutOf } from "./adaptive";
import { useView } from "./useView";
import { api } from "../../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import type { Detail, View } from "./model";
vi.mock("../../api/client", () => ({ api: { PATCH: vi.fn(), POST: vi.fn() } }));
vi.mock("sonner", () => ({ toast: { error: vi.fn() } }));
const view: View = {
  id: "v",
  name: "Вид",
  version: 1,
  kind: "grid",
  filters: [],
  sorts: [],
  hidden_columns: ["a"],
  column_widths: { a: 200 },
  layout: layoutOf(),
};
const table: Detail = {
  id: "t",
  name: "Таблица",
  description: "",
  owner: "u",
  source_kind: "user",
  version: 1,
  acl: { read: [], write: [] },
  columns: [],
  views: [view],
};
function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      {children}
    </QueryClientProvider>
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});
it("serializes overlapping autosaves with the returned CAS version and restores the selected view", async () => {
  let finish!: (value: unknown) => void;
  vi.mocked(mockApi.PATCH)
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve as typeof finish;
        }) as never,
    )
    .mockImplementationOnce(((_path: unknown, options: { body: object }) =>
      Promise.resolve({
        data: { ...view, ...options.body, version: 3 },
        response: new Response(null, { status: 200 }),
      })) as never);
  const { result, unmount } = renderHook(() => useView(table, "u", true), {
    wrapper,
  });
  act(() => result.current.updateLayout({ zoom: 110 }));
  await act(() => vi.advanceTimersByTimeAsync(500));
  expect(api.PATCH).toHaveBeenCalledTimes(1);
  act(() => result.current.updateLayout({ wrap_columns: ["a"] }));
  await act(() => vi.advanceTimersByTimeAsync(500));
  expect(api.PATCH).toHaveBeenCalledTimes(1);
  await act(async () => {
    finish({
      data: { ...view, version: 2 },
      response: new Response(null, { status: 200 }),
    });
    await Promise.resolve();
  });
  expect(api.PATCH).toHaveBeenCalledTimes(2);
  expect(
    (vi.mocked(mockApi.PATCH).mock.calls[1][1] as unknown as { body: unknown })
      .body,
  ).toMatchObject({
    version: 2,
    hidden_columns: ["a"],
    column_widths: { a: 200 },
    layout: { zoom: 110, wrap_columns: ["a"] },
  });
  expect(localStorage.getItem("p26-view:u:t")).toBe("v");
  expect(result.current.layout.zoom).toBe(110);
  unmount();
});
it("keeps local edits after 409 without overwriting the server or retrying indefinitely", async () => {
  vi.mocked(mockApi.PATCH).mockResolvedValue({
    error: { detail: "Conflict" },
    response: new Response(null, { status: 409 }),
  } as never);
  const { result, unmount } = renderHook(() => useView(table, "u", true), {
    wrapper,
  });
  act(() => result.current.updateLayout({ zoom: 125 }));
  await act(() => vi.advanceTimersByTimeAsync(500));
  expect(result.current.state).toBe("error");
  expect(result.current.layout.zoom).toBe(125);
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(api.PATCH).toHaveBeenCalledTimes(1);
  act(() => result.current.choose("v"));
  expect(result.current.layout.zoom).toBe(100);
  unmount();
});
it("does not write a read-only view and flushes writable changes on navigation", async () => {
  vi.mocked(mockApi.PATCH).mockResolvedValue({
    data: { ...view, version: 2 },
    response: new Response(null, { status: 200 }),
  } as never);
  const read = renderHook(() => useView(table, "u", false), { wrapper });
  act(() => read.result.current.updateLayout({ zoom: 80 }));
  await act(() => vi.advanceTimersByTimeAsync(500));
  read.unmount();
  expect(api.PATCH).not.toHaveBeenCalled();
  const write = renderHook(() => useView(table, "u", true), { wrapper });
  act(() => write.result.current.updateLayout({ zoom: 80 }));
  write.unmount();
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(api.PATCH).toHaveBeenCalledTimes(1);
});
