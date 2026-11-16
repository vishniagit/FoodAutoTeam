import { act, cleanup, render } from "@testing-library/react";
import { StrictMode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { CatalogImport } from "./CatalogImport";
import { queryDefaults } from "../../api/resilience";
import type { Me } from "../../shell/model";

// jsdom uses Node's Request, which needs an absolute origin.
vi.mock("../../api/client", async () => {
  const { default: createClient } = await import("openapi-fetch");
  const { resilientFetch } = await import("../../api/resilience");
  return { api: createClient({ baseUrl: "https://platform.invalid/api", fetch: resilientFetch }) };
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });
it.each([200, 500])("one fetch per import key, including StrictMode/remount/focus: %s", async (status) => {
  vi.useFakeTimers();
  const fetch = vi.fn(async (request: Request) => {
    const path = new URL(request.url).pathname;
    const payload = path.endsWith("columns") ? { columns: [] } : path.endsWith("accounts") ? [] : { items: [] };
    return new Response(JSON.stringify(status === 200 ? payload : { detail: "Ошибка" }), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: queryDefaults } });
  const me = { permissions: ["catalog.write"] } as Me;
  const node = <StrictMode><QueryClientProvider client={client}><CatalogImport me={me}/></QueryClientProvider></StrictMode>;
  let view = render(node);
  await act(async () => { await vi.advanceTimersByTimeAsync(100); });
  view.unmount();
  view = render(node);
  await act(async () => { window.dispatchEvent(new Event("focus")); await vi.advanceTimersByTimeAsync(100); });
  expect(fetch).toHaveBeenCalledTimes(4);
  expect(new Set(fetch.mock.calls.map(([request]) => request.url)).size).toBe(4);
  view.unmount(); client.clear();
});
