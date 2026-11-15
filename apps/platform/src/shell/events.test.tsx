import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
const mocks = vi.hoisted(() => ({
  invalidate: vi.fn().mockResolvedValue(undefined),
  toast: vi.fn(),
}));
vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: mocks.invalidate }),
}));
vi.mock("sonner", () => ({ toast: mocks.toast }));
import { useLiveEvents } from "./events";
class Source extends EventTarget {
  static instances: Source[] = [];
  close = vi.fn();
  onerror: (() => void) | null = null;
  constructor() {
    super();
    Source.instances.push(this);
  }
}
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  Source.instances = [];
});
it("coalesces a bulk SSE table change into one cursor cache refresh", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  renderHook(() => useLiveEvents("person"));
  const source = Source.instances[0];
  act(() => source.dispatchEvent(new Event("ready")));
  mocks.invalidate.mockClear();
  act(() => {
    for (let i = 0; i < 20; i++)
      source.dispatchEvent(
        new MessageEvent("table_changed", {
          data: JSON.stringify({ id: i, table_id: "table" }),
        }),
      );
  });
  expect(mocks.invalidate).not.toHaveBeenCalled();
  await act(async () => vi.advanceTimersByTime(100));
  expect(mocks.invalidate.mock.calls.map((call) => call[0])).toEqual([
    { queryKey: ["platform", "tables"] },
    { queryKey: ["platform", "reports"] },
    { queryKey: ["platform", "search"] },
  ]);
  expect(mocks.toast).not.toHaveBeenCalled();
  expect(
    mocks.invalidate.mock.calls.every(
      (call) => call[1]?.cancelRefetch === false,
    ),
  ).toBe(true);
});
it("cancels pending table invalidation when the user leaves the session", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  const hook = renderHook(() => useLiveEvents("person"));
  act(() =>
    Source.instances[0].dispatchEvent(
      new MessageEvent("table_changed", { data: '{"table_id":"table"}' }),
    ),
  );
  hook.unmount();
  await act(async () => vi.advanceTimersByTime(100));
  expect(mocks.invalidate).not.toHaveBeenCalled();
  expect(Source.instances[0].close).toHaveBeenCalled();
});
it("publishes a deduplicated notification event to the personal inbox cards", () => {
  vi.stubGlobal("EventSource", Source);
  const receive = vi.fn();
  window.addEventListener("platform:notification", receive);
  const hook = renderHook(() => useLiveEvents("person"));
  act(() => {
    for (let i = 0; i < 2; i++)
      Source.instances[0].dispatchEvent(
        new MessageEvent("notification", {
          data: '{"id":"notice","event_count":3}',
        }),
      );
  });
  expect(receive).toHaveBeenCalledTimes(1);
  expect((receive.mock.calls[0][0] as CustomEvent).detail).toEqual({
    id: "notice",
    event_count: 3,
  });
  expect(mocks.invalidate.mock.calls.map((call) => call[0])).toContainEqual({
    queryKey: ["platform", "notifications"],
  });
  hook.unmount();
  window.removeEventListener("platform:notification", receive);
});

it.each([
  ["/feedback", "table", "other", false],
  ["/tables", "table", "other", false],
  ["/tables/table", "table", "person", false],
  ["/tables/table", "another", "other", false],
  ["/tables/table", "table", undefined, false],
  ["/tables/table", "table", "other", true],
])("scopes table notifications to another author's open table: %s", async (path, table, actor, notice) => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  renderHook(() => useLiveEvents("person", path));
  act(() => Source.instances[0].dispatchEvent(new MessageEvent("table_changed", {data: JSON.stringify({table_id: table, actor})})));
  await act(async () => vi.advanceTimersByTime(100));
  expect(mocks.toast).toHaveBeenCalledTimes(notice ? 1 : 0);
  expect(mocks.invalidate).toHaveBeenCalled();
});
