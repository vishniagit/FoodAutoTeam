import { effectiveRoles } from "../../shell/model";
import { useEffect, useRef, useState } from "react";
import type { Me } from "../../shell/model";
import { a9 as t } from "../../i18n/a9";
import { Button } from "../../ui/primitives";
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
    setBusy(true);
    setError(undefined);
    setData(undefined);
    const timeout = setTimeout(() => {
      current.abort();
      if (controller.current === current) {
        setError(new Error(t.timeout));
        setBusy(false);
      }
    }, 120_000);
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
      if (!current.signal.aborted) setBusy(false);
    }
  }
  return { data, busy, error, run, stop };
}
export function AIState({
  busy,
  error,
  stop,
  me,
}: {
  busy?: boolean;
  error?: Error | null;
  stop?: () => void;
  me: Me;
}) {
  const disabled =
    error instanceof AIError &&
    error.status === 409 &&
    error.message.includes("выключена");
  return (
    <>
      {busy && (
        <div className="row" role="status">
          <span>{t.thinking}</span>
          {stop && <Button onClick={stop}>{t.stop}</Button>}
        </div>
      )}
      {error && (
        <p role="alert">
          {disabled ? t.disabled : error.message}
          {disabled && effectiveRoles(me).includes("admin") && (
            <>
              {" "}
              <a href="/settings?tab=ai">{t.settings}</a>
            </>
          )}
        </p>
      )}
    </>
  );
}
