import { effectiveRoles } from "../../shell/model";
import { useEffect, useRef, useState } from "react";
import type { Me } from "../../shell/model";
import { a9 as t } from "../../i18n/a9";
import { AiProgress, aiPhase, type AiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
export class AIError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function aiResponse<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok || data === undefined) {
    const detail =
      error && typeof error === "object" && "detail" in error
        ? error.detail
        : null;
    throw new AIError(
      response.status,
      typeof detail === "string" ? detail : t.failed,
    );
  }
  return data;
}
export const pending = (status: string) =>
  ["queued", "running"].includes(status);
export function useAIJob<T>(
  status: (data: T) => string,
  jobError: (data: T) => string | null | undefined,
) {
  const [data, setData] = useState<T>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [finishedAt, setFinishedAt] = useState<number | null>(null);
  const last = useRef<[Parameters<typeof run>[0], Parameters<typeof run>[1]] | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const stop = () => {
    controller.current?.abort();
    setBusy(false);
    setError(new Error(t.cancelled));
  };
  async function run(
    start: (signal: AbortSignal) => Promise<T>,
    poll: (data: T, signal: AbortSignal) => Promise<T>,
  ) {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    last.current = [start, poll];
    setBusy(true);
    setError(undefined);
    setData(undefined);
    setStartedAt(Date.now());
    setFinishedAt(null);
    const timeout = setTimeout(() => {
      current.abort();
      if (controller.current === current) {
        setError(new Error(t.timeout));
        setBusy(false);
      }
    }, 300_000);
    try {
      let value = await start(current.signal);
      while (!current.signal.aborted) {
        setData(value);
        const state = status(value);
        if (!pending(state)) {
          if (state !== "done") throw new Error(jobError(value) || t.failed);
          break;
        }
        await new Promise<void>((resolve, reject) => {
          const abort = () => {
            clearTimeout(timer);
            reject(new DOMException("Aborted", "AbortError"));
          };
          const timer = setTimeout(() => {
            current.signal.removeEventListener("abort", abort);
            resolve();
          }, 2000);
          current.signal.addEventListener("abort", abort, { once: true });
        });
        value = await poll(value, current.signal);
      }
    } catch (e) {
      if (!current.signal.aborted)
        setError(e instanceof Error ? e : new Error(t.failed));
    } finally {
      clearTimeout(timeout);
      if (!current.signal.aborted) {
        setBusy(false);
        setFinishedAt(Date.now());
      }
    }
  }
  const retry = () => {
    if (last.current) void run(...last.current);
  };
  const current = data === undefined ? undefined : status(data);
  const phase: AiPhase | null = error
    ? "error"
    : busy
      ? (aiPhase(current, true) ?? "starting")
      : current === "done" && startedAt !== null
        ? "done"
        : null;
  return { data, busy, error, run, stop, retry, phase, startedAt, finishedAt };
}
export function AIState({
  busy,
  error,
  stop,
  me,
  phase,
  startedAt,
  finishedAt,
  retry,
  label,
  detail,
  expected = u22.ai.typical,
}: {
  busy?: boolean;
  error?: Error | null;
  stop?: () => void;
  me: Me;
  phase?: AiPhase | null;
  startedAt?: number | null;
  finishedAt?: number | null;
  retry?: () => void;
  label?: string;
  detail?: string;
  expected?: string;
}) {
  const disabled =
    error instanceof AIError &&
    error.status === 409 &&
    error.message.includes("выключена");
  const shown: AiPhase | null = error ? "error" : busy ? (phase && phase !== "done" && phase !== "error" ? phase : "starting") : phase === "done" ? "done" : null;
  if (!shown) return null;
  const took =
    shown === "done" && startedAt && finishedAt
      ? Math.max(1, Math.round((finishedAt - startedAt) / 1000))
      : null;
  return (
    <AiProgress
      phase={shown}
      compact={shown === "done"}
      since={startedAt}
      label={shown === "running" || shown === "starting" || shown === "queued" ? label : undefined}
      detail={
        shown === "queued"
          ? u22.ai.queuedDetail
          : shown === "done"
            ? took !== null
              ? `${took} с`
              : undefined
            : detail
      }
      expected={expected}
      onStop={stop}
      onRetry={disabled ? undefined : retry}
      error={
        error ? (
          <>
            {disabled ? t.disabled : error.message}
            {disabled && effectiveRoles(me).includes("admin") && (
              <>
                {" "}
                <a href="/settings?tab=ai">{t.settings}</a>
              </>
            )}
          </>
        ) : undefined
      }
    />
  );
}
