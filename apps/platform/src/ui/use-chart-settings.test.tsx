import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { api } from "../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import { sessionKey } from "../shell/model";
import { defaults, type ChartSettings } from "./chart-model";
import { useChartSettings } from "./use-chart-settings";
afterEach(() => vi.restoreAllMocks());
it("preserves a rapid view + axis edit before React renders, and sends both to the personal API", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(sessionKey, {
    id: "person",
    tenant_id: "team",
    permissions: ["reports.read"],
    prefs: {},
  });
  vi.spyOn(mockApi, "GET").mockResolvedValue({
    data: null,
    response: new Response("null"),
  } as never);
  const saved: ChartSettings[] = [];
  vi.spyOn(mockApi, "PUT").mockImplementation(async (_url, options) => {
    const value = (options as unknown as { body: ChartSettings }).body;
    saved.push(value);
    return {
      data: value,
      response: new Response(JSON.stringify(value)),
    } as never;
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(
    () => useChartSettings("finance.pnl", defaults),
    { wrapper },
  );
  act(() => {
    result.current.update({ view: "table" });
    result.current.update({ zero: false });
  });
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(saved[1]).toMatchObject({ view: "table", zero: false });
  expect(result.current.settings).toMatchObject({ view: "table", zero: false });
  client.clear();
});
