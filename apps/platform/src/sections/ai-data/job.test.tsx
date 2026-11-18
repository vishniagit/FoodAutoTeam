import {
  act,
  cleanup,
  render,
  renderHook,
  screen,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AIError, AIState, aiResponse, useAIJob } from "./job";
import type { Me } from "../../shell/model";
import { a9 } from "../../i18n/a9";
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
const status = (v: { status: string; error?: string }) => v.status;
const error = (v: { error?: string }) => v.error;
it("polls no faster than 2s and stops on completion", async () => {
  vi.useFakeTimers();
  const poll = vi.fn().mockResolvedValue({ status: "done" });
  const { result } = renderHook(() => useAIJob(status, error));
  await act(async () => {
    void result.current.run(async () => ({ status: "queued" }), poll);
  });
  await act(() => vi.advanceTimersByTimeAsync(1999));
  expect(poll).not.toHaveBeenCalled();
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(poll).toHaveBeenCalledTimes(1);
  expect(result.current.busy).toBe(false);
  await act(() => vi.advanceTimersByTimeAsync(300000));
  expect(poll).toHaveBeenCalledTimes(1);
});
it("stops on failure and exposes provider error", async () => {
  vi.useFakeTimers();
  const poll = vi
    .fn()
    .mockResolvedValue({ status: "failed", error: "Ошибка провайдера" });
  const { result } = renderHook(() => useAIJob(status, error));
  await act(async () => {
    void result.current.run(async () => ({ status: "queued" }), poll);
  });
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(poll).toHaveBeenCalledTimes(1);
  expect(result.current.error?.message).toBe("Ошибка провайдера");
});
it("bounds waiting, including stalled HTTP, to five minutes", async () => {
  vi.useFakeTimers();
  const { result } = renderHook(() => useAIJob(status, error));
  let signal: AbortSignal | undefined;
  await act(async () => {
    void result.current.run(async (s) => {
      signal = s;
      return new Promise(() => {});
    }, vi.fn());
  });
  await act(() => vi.advanceTimersByTimeAsync(300000));
  expect(signal?.aborted).toBe(true);
  expect(result.current.error?.message).toBe(a9.timeout);
  expect(result.current.busy).toBe(false);
});
it("cancels on stop and unmount, without a further poll", async () => {
  vi.useFakeTimers();
  const poll = vi.fn();
  const { result, unmount } = renderHook(() => useAIJob(status, error));
  await act(async () => {
    void result.current.run(async () => ({ status: "queued" }), poll);
  });
  act(() => result.current.stop());
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(poll).not.toHaveBeenCalled();
  await act(async () => {
    void result.current.run(async () => ({ status: "queued" }), poll);
  });
  unmount();
  await vi.advanceTimersByTimeAsync(5000);
  expect(poll).not.toHaveBeenCalled();
});
it("preserves disabled 409 and links settings only for admin", async () => {
  let failure: Error | undefined;
  try {
    await aiResponse(
      Promise.resolve({
        response: new Response(null, { status: 409 }),
        error: { detail: "ИИ-функция выключена" },
      }),
    );
  } catch (e) {
    failure = e as Error;
  }
  expect(failure).toBeInstanceOf(AIError);
  const { rerender } = render(
    <AIState error={failure} me={{ roles: ["head"] } as Me} />,
  );
  expect(screen.getByRole("alert").textContent).toContain(a9.disabled);
  expect(screen.queryByRole("link")).toBeNull();
  rerender(<AIState error={failure} me={{ roles: ["admin"] } as Me} />);
  expect(screen.getByRole("link").getAttribute("href")).toBe(
    "/settings?tab=ai",
  );
});
