import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, NetworkError, result } from "../api/result";
import { queryDefaults, resilientFetch } from "../api/resilience";
import { shell as copy } from "../i18n/shell";
import { failure, QueryState } from "./RequestState";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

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
