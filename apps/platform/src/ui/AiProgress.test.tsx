import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AiProgress, aiPhase, formatElapsed, parseInstant } from "./AiProgress";
import { u22 } from "../i18n/u22";

afterEach(() => vi.useRealTimers());

describe("U22 AiProgress", () => {
  it("maps job statuses to phases", () => {
    expect(aiPhase("queued")).toBe("queued");
    expect(aiPhase("waiting_for_codex")).toBe("queued");
    expect(aiPhase("running")).toBe("running");
    expect(aiPhase("done")).toBe("done");
    expect(aiPhase("failed")).toBe("error");
    expect(aiPhase("deferred")).toBe("deferred");
    expect(aiPhase(undefined, true)).toBe("starting");
    expect(aiPhase(undefined)).toBeNull();
  });
  it("announces politely and counts elapsed time while the AI works", () => {
    vi.useFakeTimers();
    const start = Date.now();
    render(<AiProgress phase="running" since={start} expected={u22.ai.typical} />);
    const status = screen.getByRole("status");
    expect(status.getAttribute("aria-live")).toBe("polite");
    expect(status.getAttribute("aria-busy")).toBe("true");
    expect(status.textContent).toContain(u22.ai.running);
    act(() => vi.advanceTimersByTime(12_000));
    expect(status.textContent).toContain("0:12");
    expect(formatElapsed(75)).toBe("1:15");
    expect(parseInstant("2026-11-18T10:00:00")).toBe(Date.parse("2026-11-18T10:00:00Z"));
    expect(parseInstant("2026-11-18T10:00:00+03:00")).toBe(Date.parse("2026-11-18T07:00:00Z"));
  });
  it("shows the error with a retry, and the deferred state", () => {
    const retry = vi.fn();
    const { rerender } = render(<AiProgress phase="error" error="Лимит исчерпан" onRetry={retry} />);
    expect(screen.getByRole("alert").textContent).toContain("Лимит исчерпан");
    fireEvent.click(screen.getByRole("button", { name: u22.ai.retry }));
    expect(retry).toHaveBeenCalledTimes(1);
    rerender(<AiProgress phase="deferred" detail={u22.ai.deferredDetail} />);
    expect(screen.getByRole("status").textContent).toContain(u22.ai.deferred);
  });
});
