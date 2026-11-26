import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
const mocks = vi.hoisted(() => ({
  invalidate: vi.fn().mockResolvedValue(undefined),
  refetch: vi.fn().mockResolvedValue(undefined),
  toast: vi.fn(),
}));
vi.mock("@tanstack/react-query", () => {
  const client = { invalidateQueries: mocks.invalidate, refetchQueries: mocks.refetch };
  return { useQueryClient: () => client };
});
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
  vi.restoreAllMocks();
  Source.instances = [];
});

it("reconnects silently after a brief stream failure", () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  const { result } = renderHook(() => useLiveEvents("person"));
  const first = Source.instances[0];
  act(() => first.dispatchEvent(new Event("ready")));
  expect(result.current).toBe("connected");

  act(() => first.onerror?.());
  expect(result.current).toBe("connecting");
  act(() => vi.advanceTimersByTime(1_000));
  act(() => Source.instances[1].dispatchEvent(new Event("ready")));
  act(() => vi.advanceTimersByTime(15_000));
  expect(result.current).toBe("connected");
});

it("reports offline only after two distinct failures and 15 seconds", () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  const { result } = renderHook(() => useLiveEvents("person"));
  act(() => Source.instances[0].onerror?.());
  act(() => vi.advanceTimersByTime(1_000));
  act(() => Source.instances[1].onerror?.());
  act(() => vi.advanceTimersByTime(13_999));
  expect(result.current).toBe("connecting");
  act(() => vi.advanceTimersByTime(1));
  expect(result.current).toBe("offline");

  act(() => Source.instances[2].dispatchEvent(new Event("ready")));
  expect(result.current).toBe("connected");
  act(() => Source.instances[2].onerror?.());
  expect(result.current).toBe("connecting");
});

it("waits for a second failed attempt when the first retry is still pending at 15 seconds", () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  const { result } = renderHook(() => useLiveEvents("person"));
  act(() => {
    Source.instances[0].onerror?.();
    Source.instances[0].onerror?.();
    vi.advanceTimersByTime(15_000);
  });
  expect(result.current).toBe("connecting");
  act(() => Source.instances[1].onerror?.());
  expect(result.current).toBe("offline");
});

it("reports a lost browser network immediately and retries silently when it returns", () => {
  vi.stubGlobal("EventSource", Source);
  const network = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  const { result } = renderHook(() => useLiveEvents("person"));
  expect(result.current).toBe("offline");
  expect(Source.instances).toHaveLength(0);

  network.mockReturnValue(true);
  act(() => window.dispatchEvent(new Event("online")));
  expect(result.current).toBe("connecting");
  act(() => Source.instances[0].dispatchEvent(new Event("ready")));
  expect(result.current).toBe("connected");

  network.mockReturnValue(false);
  act(() => window.dispatchEvent(new Event("offline")));
  expect(result.current).toBe("offline");
  expect(Source.instances[0].close).toHaveBeenCalled();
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
it("does not invalidate all screens on ready, coalesces snapshots and pauses hidden SSE", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", Source);
  let hidden = false;
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  const hook = renderHook(() => useLiveEvents("person"));
  const source = Source.instances[0];
  act(() => source.dispatchEvent(new Event("ready")));
  expect(mocks.invalidate).not.toHaveBeenCalled();
  act(() => {
    for (let i = 0; i < 6; i++) source.dispatchEvent(new MessageEvent("snapshot_updated", { data: JSON.stringify({ kind: "pnl_month", id: i }) }));
  });
  await act(async () => vi.advanceTimersByTime(100));
  expect(mocks.invalidate.mock.calls[0][0]).toMatchObject({ queryKey: ["platform", "finance"] });
  const predicate = mocks.invalidate.mock.calls[0][0].predicate;
  expect(predicate({ queryKey: ["platform", "products", "catalog", "import-columns"] })).toBe(false);
  expect(predicate({ queryKey: ["platform", "finance", "months"] })).toBe(true);
  hidden = true;
  act(() => document.dispatchEvent(new Event("visibilitychange")));
  expect(source.close).toHaveBeenCalled();
  expect(hook.result.current).toBe("connecting");
  await act(async () => vi.advanceTimersByTime(120_000));
  expect(Source.instances).toHaveLength(1);
  hidden = false;
  act(() => document.dispatchEvent(new Event("visibilitychange")));
  expect(Source.instances).toHaveLength(2);
  act(() => Source.instances[1].dispatchEvent(new Event("ready")));
  expect(mocks.refetch).toHaveBeenCalledTimes(1);
  expect(mocks.refetch.mock.calls[0][0]).toMatchObject({ type: "active", stale: true });
  hook.unmount();
  vi.restoreAllMocks();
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
