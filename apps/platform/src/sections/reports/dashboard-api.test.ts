import { afterEach, expect, it, vi } from "vitest";
afterEach(() => vi.unstubAllGlobals());
it("loads every widget with one fetch and sends the chosen period", async () => {
  const NativeRequest = globalThis.Request;
  vi.stubGlobal(
    "Request",
    class extends NativeRequest {
      constructor(input: RequestInfo | URL, init?: RequestInit) {
        super(
          typeof input === "string" && input.startsWith("/")
            ? `http://localhost${input}`
            : input,
          init,
        );
      }
    },
  );
  const payload = {
    id: "dashboard-1",
    version: 1,
    period: null,
    widgets: Array.from({ length: 24 }, (_, index) => ({
      index,
      report_id: `report-${index}`,
      result: null,
      error: { status: 422, detail: "Нет данных" },
    })),
  };
  const fetch = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(payload), {
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  vi.resetModules();
  const { loadDashboard } = await import("./dashboard-api");
  const period = {
    since: "2026-11-09",
    until: "2026-11-15",
    relative: "last_7_days" as const,
  };
  const result = await loadDashboard("dashboard-1", period);
  expect(result.widgets).toHaveLength(24);
  expect(fetch).toHaveBeenCalledTimes(1);
  const request = fetch.mock.calls[0][0] as Request;
  expect(request.url).toBe(
    "http://localhost/api/v3/dashboards/dashboard-1/data",
  );
  expect(request.method).toBe("POST");
  expect(await request.json()).toEqual({ period });
});
