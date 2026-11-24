import { afterEach, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { queryDefaults, resilientFetch } from "./resilience";
import { RequestTimeoutError } from "./result";

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });
it.each([502, 503, 504, "network"])("retries transient GET %s once on recovery", async (status) => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValueOnce(new Response("ok"));
  fetch.mockReset();
  if (status === "network") fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  else fetch.mockResolvedValueOnce(new Response(null, { status: Number(status) }));
  fetch.mockResolvedValueOnce(new Response("ok"));
  vi.stubGlobal("fetch", fetch);
  const pending = resilientFetch("https://platform.invalid/api/v3/myday");
  await vi.runAllTimersAsync();
  expect((await pending).status).toBe(200);
  expect(fetch).toHaveBeenCalledTimes(2);
});
it.each([400, 401, 403, 404, 409, 422, 429, 500])("does not retry GET %s", async (status) => {
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status }));
  vi.stubGlobal("fetch", fetch);
  expect((await resilientFetch("https://platform.invalid/api/v3/myday")).status).toBe(status);
  expect(fetch).toHaveBeenCalledTimes(1);
});
it.each(["POST", "PUT", "PATCH", "DELETE"])("never retries %s", async (method) => {
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetch);
  await resilientFetch("https://platform.invalid/api/v3/tasks", { method });
  expect(fetch).toHaveBeenCalledTimes(1);
});
it("bounds transport plus query retries to three requests total", async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: queryDefaults } });
  const pending = client.fetchQuery({ queryKey: ["bounded"], queryFn: async () => {
    const response = await resilientFetch("https://platform.invalid/api/v3/myday");
    if (!response.ok) throw new Error("unavailable");
  } });
  const outcome = expect(pending).rejects.toThrow("unavailable");
  await vi.runAllTimersAsync();
  await outcome;
  expect(fetch).toHaveBeenCalledTimes(3);
  client.clear();
});
it("aborts during backoff without another request", async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 502 }));
  vi.stubGlobal("fetch", fetch);
  const controller = new AbortController();
  const pending = resilientFetch("https://platform.invalid/api/v3/myday", { signal: controller.signal });
  const outcome = expect(pending).rejects.toBeDefined();
  await vi.advanceTimersByTimeAsync(1);
  controller.abort();
  await vi.runAllTimersAsync();
  await outcome;
  expect(fetch).toHaveBeenCalledTimes(1);
});
it.each(["AbortError", "TimeoutError"])("reports a GET deadline after 25 seconds when fetch rejects with %s", async (name) => {
  vi.useFakeTimers();
  const fetch = vi.fn((request: Request) => new Promise<Response>((_resolve, reject) => {
    request.signal.addEventListener("abort", () => reject(new DOMException("Timeout", name)));
  }));
  vi.stubGlobal("fetch", fetch);
  const outcome = expect(resilientFetch("https://platform.invalid/api/v3/myday")).rejects.toBeInstanceOf(RequestTimeoutError);
  await vi.advanceTimersByTimeAsync(25_000);
  await outcome;
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("preserves caller cancellation semantics even with a custom abort reason", async () => {
  vi.stubGlobal("fetch", (request: Request) => new Promise<Response>((_resolve, reject) => {
    request.signal.addEventListener("abort", () => reject(request.signal.reason));
  }));
  const controller = new AbortController();
  const pending = resilientFetch("https://platform.invalid/api/v3/myday", { signal: controller.signal });
  controller.abort(new DOMException("Caller stopped waiting", "TimeoutError"));
  await expect(pending).rejects.toMatchObject({ name: "AbortError" });
});
