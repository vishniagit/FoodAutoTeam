import { act, cleanup, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider, focusManager, useQuery } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { queryDefaults } from "./resilience";

afterEach(() => { cleanup(); focusManager.setFocused(undefined); vi.restoreAllMocks(); vi.useRealTimers(); });
it("suspends polling while hidden and refetches once on return, throttling focus to 60 seconds", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({ defaultOptions: { queries: queryDefaults } });
  const fetch = vi.fn().mockResolvedValue({ ready: true });
  const hook = renderHook(() => useQuery({ queryKey: ["platform", "health"], queryFn: fetch, refetchInterval: 60_000 }), {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  await act(async () => vi.advanceTimersByTimeAsync(100));
  expect(fetch).toHaveBeenCalledTimes(1);
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  act(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await act(async () => vi.advanceTimersByTimeAsync(180_000));
  expect(fetch).toHaveBeenCalledTimes(1);
  visibility.mockReturnValue("visible");
  act(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await act(async () => vi.advanceTimersByTimeAsync(100));
  expect(fetch).toHaveBeenCalledTimes(2);
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await act(async () => vi.advanceTimersByTimeAsync(100));
  expect(fetch).toHaveBeenCalledTimes(2);
  hook.unmount(); client.clear();
});
