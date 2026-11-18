import { useEffect, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, Clock, Sparkles } from "lucide-react";
import { u22 } from "../i18n/u22";
import { Button } from "./primitives";
import "./ai-progress.css";

/** U22: one shared status for every AI action. «в очереди» → «ИИ думает…» → «готово» / «ошибка» / «отложено». */
export type AiPhase = "starting" | "queued" | "running" | "done" | "error" | "deferred";

export function aiPhase(status: string | null | undefined, busy = false): AiPhase | null {
  switch (status) {
    case "queued":
    case "pending":
    case "waiting_for_codex":
      return "queued";
    case "running":
    case "started":
    case "estimating":
      return "running";
    case "done":
    case "completed":
    case "succeeded":
    case "ready":
      return "done";
    case "failed":
    case "error":
    case "rejected":
      return "error";
    case "deferred":
      return "deferred";
    default:
      return busy ? "starting" : null;
  }
}

export const activePhase = (phase: AiPhase | null | undefined) =>
  phase === "starting" || phase === "queued" || phase === "running";

/** m:ss since `since` (ms epoch or ISO), ticking every second while `active`. */
export function useElapsed(since: number | string | null | undefined, active: boolean) {
  const start = typeof since === "string" ? parseInstant(since) : since ?? null;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  if (start === null || !Number.isFinite(start)) return null;
  return Math.max(0, Math.floor((now - start) / 1000));
}

/** Server times without a zone (SQLite, legacy rows) are UTC, not the browser's local time. */
export function parseInstant(value: string) {
  const zoned = /([zZ]|[+-]\d\d:?\d\d)$/.test(value) || !/T\d/.test(value);
  return Date.parse(zoned ? value : `${value}Z`);
}

export function formatElapsed(seconds: number) {
  const m = Math.floor(seconds / 60),
    s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function AiProgress({
  phase,
  label,
  detail,
  since,
  error,
  onRetry,
  onStop,
  expected,
  compact = false,
  className = "",
}: {
  phase: AiPhase | null | undefined;
  /** Overrides the default status line («ИИ думает…»). */
  label?: ReactNode;
  /** A second line: what is being done or what happens next. */
  detail?: ReactNode;
  /** When the request started: shows elapsed time while active. */
  since?: number | string | null;
  error?: ReactNode;
  onRetry?: () => void;
  onStop?: () => void;
  /** Typical duration hint, e.g. «обычно 20–40 с». */
  expected?: string;
  compact?: boolean;
  className?: string;
}) {
  const active = activePhase(phase);
  const elapsed = useElapsed(since, active);
  if (!phase) return null;
  const text =
    label ??
    (phase === "starting"
      ? u22.ai.starting
      : phase === "queued"
        ? u22.ai.queued
        : phase === "running"
          ? u22.ai.running
          : phase === "done"
            ? u22.ai.done
            : phase === "deferred"
              ? u22.ai.deferred
              : u22.ai.error);
  const icon =
    phase === "done" ? (
      <CheckCircle2 size={compact ? 14 : 18} aria-hidden="true" />
    ) : phase === "error" ? (
      <AlertCircle size={compact ? 14 : 18} aria-hidden="true" />
    ) : phase === "deferred" ? (
      <Clock size={compact ? 14 : 18} aria-hidden="true" />
    ) : (
      <span className="ai-progress-orb" aria-hidden="true">
        <Sparkles size={compact ? 12 : 14} />
      </span>
    );
  return (
    <div
      className={`ai-progress ${compact ? "ai-progress-compact" : ""} ${className}`}
      data-phase={phase}
      role={phase === "error" ? "alert" : "status"}
      aria-live={phase === "error" ? "assertive" : "polite"}
      aria-busy={active || undefined}
    >
      <span className="ai-progress-icon">{icon}</span>
      <span className="ai-progress-text">
        <span className="ai-progress-line">
          <strong>{text}</strong>
          {active && elapsed !== null && (
            <span className="ai-progress-time" aria-label={`${u22.ai.elapsed} ${formatElapsed(elapsed)}`}>
              {formatElapsed(elapsed)}
            </span>
          )}
        </span>
        {phase === "error" && error ? (
          <span className="ai-progress-detail">{error}</span>
        ) : (
          (detail || (active && expected)) && (
            <span className="ai-progress-detail">
              {detail}
              {detail && active && expected ? " · " : ""}
              {active && expected}
            </span>
          )
        )}
        {active && !compact && <span className="ai-progress-bar" aria-hidden="true" />}
      </span>
      {(onRetry && phase === "error") || (onStop && active) ? (
        <span className="ai-progress-actions">
          {onRetry && phase === "error" && (
            <Button type="button" size="compact" onClick={onRetry}>
              {u22.ai.retry}
            </Button>
          )}
          {onStop && active && (
            <Button type="button" size="compact" variant="ghost" onClick={onStop}>
              {u22.ai.stop}
            </Button>
          )}
        </span>
      ) : null}
    </div>
  );
}

/** Small spinner for a button that starts AI. */
export function AiSpinner({ size = 14 }: { size?: number }) {
  return <span className="ai-spinner" style={{ width: size, height: size }} aria-hidden="true" />;
}

/** A pending cell / placeholder that shimmers while the AI fills it. */
export function AiShimmer({ label = u22.ai.cellPending }: { label?: string }) {
  return (
    <span className="ai-shimmer">{label}</span>
  );
}
