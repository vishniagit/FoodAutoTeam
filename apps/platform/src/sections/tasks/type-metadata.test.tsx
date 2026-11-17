import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../../api/client";
import { detailKey } from "./queries";
import { useTaskTypeMetadata } from "./type-metadata";
import type { Task } from "./model";
const mockApi = api as unknown as Record<
  "GET",
  (...args: unknown[]) => Promise<unknown>
>;
const clients: QueryClient[] = [];
afterEach(() => {
  cleanup();
  clients.forEach((c) => c.clear());
  clients.length = 0;
  vi.restoreAllMocks();
});
function setup(items: Task[], cached = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  if (cached)
    client.setQueryData(detailKey("1"), {
      id: "1",
      version: 1,
      type_code: "c_cached",
      stage: "Этап",
    });
  clients.push(client);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(() => useTaskTypeMetadata(items, true), { wrapper });
}
it("подгружает недостающий тип из карточки с кэшем по версии", async () => {
  const get = vi
    .spyOn(mockApi, "GET")
    .mockResolvedValue({
      data: { id: "1", version: 1, type_code: "c_launch", stage: "Подготовка" },
      response: new Response(),
    });
  const hook = setup([
    { id: "1", version: 1, type_code: null, stage: null },
  ] as Task[]);
  await waitFor(() =>
    expect(hook.result.current.items[0].type_code).toBe("c_launch"),
  );
  hook.rerender();
  expect(get).toHaveBeenCalledTimes(1);
});
it("переиспользует карточку в кэше и не читает уже заполненные строки", async () => {
  const get = vi.spyOn(mockApi, "GET");
  const hook = setup(
    [
      { id: "1", version: 1 },
      { id: "2", version: 2, type_code: "c_known", stage: "Готово" },
    ] as Task[],
    true,
  );
  await waitFor(() =>
    expect(hook.result.current.items[0].type_code).toBe("c_cached"),
  );
  expect(hook.result.current.items[1].stage).toBe("Готово");
  expect(get).not.toHaveBeenCalled();
});
it("ограничивает чтения четырьмя и отменяет ожидающие при уходе с экрана", async () => {
  const release: (() => void)[] = [];
  const get = vi
    .spyOn(mockApi, "GET")
    .mockImplementation(
      () =>
        new Promise((resolve) =>
          release.push(() =>
            resolve({
              data: { type_code: "c_launch" },
              response: new Response(),
            }),
          ),
        ),
    );
  const hook = setup(
    Array.from({ length: 12 }, (_, i) => ({
      id: String(i),
      version: 1,
    })) as Task[],
  );
  await waitFor(() => expect(get).toHaveBeenCalledTimes(4));
  hook.unmount();
  await act(async () => {
    release.forEach((fn) => fn());
  });
  expect(get).toHaveBeenCalledTimes(4);
});
