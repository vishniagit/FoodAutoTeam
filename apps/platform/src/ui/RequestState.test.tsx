import { CancelledError, QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, NetworkError, RequestTimeoutError, result } from "../api/result";
import { queryDefaults, resilientFetch, snapshotRefresh } from "../api/resilience";
import { shell as copy } from "../i18n/shell";
import { canRetry, failure, QueryState } from "./RequestState";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("shows a deadline reason and offers to retry the request", () => {
  render(<QueryState pending={false} error={new RequestTimeoutError()} retry={vi.fn()} />);
  expect(screen.getByText("Сервер не ответил вовремя")).toBeTruthy();
  expect(screen.getByRole("button", { name: copy.retry })).toBeTruthy();
});

it.each([new DOMException("Aborted", "AbortError"), new CancelledError()])(
  "leaves cancelled requests out of the error UI (%s)",
  (error) => {
    const { container } = render(<QueryState pending={false} error={error} retry={vi.fn()} />);
    expect(failure(error)).toBe("");
    expect(canRetry(error)).toBe(false);
    expect(container.childElementCount).toBe(0);
  },
);

it("classifies network and HTTP errors using the same status and safe reason", async () => {
  expect(failure(new NetworkError())).toBe(copy.networkError);
  expect(failure(new ApiError(500, "Внутренняя ошибка"))).toBe(copy.serverError);
  expect(failure(new ApiError(404))).toBe(copy.notFound);
  const reason = "Кабинет недоступен для этой роли";
  const rejected = result(Promise.resolve({ response: new Response(null, { status: 403 }), error: { detail: reason } }));
  const error = await rejected.catch((error: unknown) => error);
  expect(failure(error)).toContain(reason);
  expect(failure(new ApiError(403, "<script>"))).toBe(copy.accessDenied);
  render(<QueryState pending={false} error={new ApiError(403, "API-ключи не привязаны к вашей организации.")} retry={vi.fn()} />);
  expect(screen.getByText(copy.marketplaceAccountsUnlinked)).toBeTruthy();
  expect(screen.queryByRole("button", { name: copy.retry })).toBeNull();
});

it("renders snapshot preparation and retries twice at the bounded Retry-After", async () => {
  vi.useFakeTimers();
  const unavailable = () => new Response(null, { status: 503, headers: { "Retry-After": "60" } });
  const fetch = vi.fn().mockImplementationOnce(unavailable).mockImplementationOnce(unavailable)
    .mockResolvedValue(new Response(null, { status: 200 }));
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: queryDefaults } });
  function Snapshot() {
    const query = useQuery({ queryKey: ["snapshot"], queryFn: async ({ signal }) => {
      const response = await resilientFetch("https://platform.invalid/api/v3/sales/prices", { signal });
      return result(Promise.resolve({ response, data: response.ok ? "ready" : undefined }));
    } });
    return <><QueryState query={query} />{query.data}</>;
  }
  const { unmount } = render(<QueryClientProvider client={client}><Snapshot /></QueryClientProvider>);
  await act(async () => vi.advanceTimersByTimeAsync(10));
  expect(screen.getByText(copy.preparingData)).toBeTruthy();
  await act(async () => vi.advanceTimersByTimeAsync(9_989));
  expect(fetch).toHaveBeenCalledTimes(1);
  await act(async () => vi.advanceTimersByTimeAsync(10_030));
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(screen.getByText("ready")).toBeTruthy();
  unmount();
  client.clear();
});

it("keeps the previous published snapshot time visible during refresh", () => {
  const computed_at = "2026-11-23T10:12:00Z";
  const { container } = render(<QueryState query={{ isPending: false, error: null,
    data: { refreshing: true, computed_at }, refetch: vi.fn() }} />);
  expect(screen.getByRole("status").textContent).toContain(copy.preparingData);
  expect(container.querySelector("time")?.dateTime).toBe(computed_at);
});

it.each([true, false])("polls a queued snapshot until publication or unmount (%s)", async (publish) => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockImplementation(() => new Response(null, {
    status: 202, headers: { "Retry-After": "2" },
  }));
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: queryDefaults } });
  function Snapshot() {
    const query = useQuery({ ...snapshotRefresh, queryKey: ["snapshot"], queryFn: async ({ signal }) => {
      const response = await resilientFetch("https://platform.invalid/api/v3/sales/prices", { signal });
      return result(Promise.resolve({ response, data: { title: "Готово", refreshing: false } }));
    } });
    return <><QueryState query={query} />{query.data?.title}</>;
  }
  const { unmount } = render(<QueryClientProvider client={client}><Snapshot /></QueryClientProvider>);
  await act(async () => vi.advanceTimersByTimeAsync(15_000));
  expect(fetch).toHaveBeenCalledTimes(4);
  expect(screen.getByRole("status").textContent).toBe(copy.preparingData);
  expect(screen.queryByText(copy.failed)).toBeNull();
  if (publish) {
    fetch.mockImplementation(() => new Response(null, { status: 200 }));
    await act(async () => vi.advanceTimersByTimeAsync(10_100));
    expect(screen.getByText("Готово")).toBeTruthy();
  }
  const count = fetch.mock.calls.length;
  unmount();
  await act(async () => vi.advanceTimersByTimeAsync(20_000));
  expect(fetch).toHaveBeenCalledTimes(count);
  client.clear();
});
