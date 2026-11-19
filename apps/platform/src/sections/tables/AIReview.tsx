import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { ArrowRight, Check, X } from "lucide-react";
import { Badge, Button, Card, Select } from "../../ui/primitives";
import { t24 } from "../../i18n/t24";
import { t, t21 } from "./copy";
import { display, type Column, type Row, type Run } from "./model";

type Confidence = "high" | "medium" | "low";
export type Decision = {
  run_ids?: string[];
  filter?: { column?: string; confidence?: Confidence };
};
const confidenceOf = (run: Run) =>
  ((run.output as { confidence?: Confidence } | null)?.confidence ?? null) as Confidence | null;
const tone = { high: "success", medium: "warning", low: "danger" } as const;
const SWIPE = 80;

/** Keys of the review list: A accept, R reject, J/K next/previous. Returns what to do, or null. */
export function reviewKey(key: string): "accept" | "reject" | "next" | "previous" | null {
  switch (key.toLowerCase()) {
    case "a":
    case "ф":
      return "accept";
    case "r":
    case "к":
      return "reject";
    case "j":
    case "о":
    case "arrowdown":
      return "next";
    case "k":
    case "л":
    case "arrowup":
      return "previous";
    default:
      return null;
  }
}

/** T24 review panel: list and cards of AI proposals with confidence and reason, keys, swipes, bulk accept. */
export default function AIReview({
  columns,
  runs,
  rows,
  writable,
  busy,
  decide,
  narrow = false,
}: {
  columns: Column[];
  runs: Run[];
  rows: Row[];
  writable: boolean;
  busy: boolean;
  decide: (target: Decision, decision: "accepted" | "rejected") => void;
  narrow?: boolean;
}) {
  const [column, setColumn] = useState("all"),
    [confidence, setConfidence] = useState("all"),
    [current, setCurrent] = useState(0),
    [drag, setDrag] = useState(0);
  const start = useRef<number | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const aiColumns = columns.filter((c) => c.type === "ai");
  const titleColumn = columns.find((c) => c.type === "text" && !c.hidden);
  const byId = useMemo(() => new Map(columns.map((c) => [c.id, c])), [columns]);
  const rowById = useMemo(() => new Map(rows.map((r) => [r.id, r])), [rows]);
  const proposals = runs.filter(
    (r) =>
      r.status === "done" &&
      (column === "all" || byId.get(r.column_id)?.key === column) &&
      (confidence === "all" || confidenceOf(r) === confidence),
  );
  const high = runs.filter(
    (r) =>
      r.status === "done" &&
      confidenceOf(r) === "high" &&
      (column === "all" || byId.get(r.column_id)?.key === column),
  ).length;
  // Only the newest answer per cell explains a failure; older attempts are history.
  const seen = new Set<string>();
  const failed = runs.filter((r) => {
    const key = `${r.row_id}:${r.column_id}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return r.status === "failed";
  });
  const waiting = runs.filter((r) => ["queued", "running"].includes(r.status)).length;
  const deferred = runs.filter((r) => r.status === "deferred").length;
  const index = Math.min(current, Math.max(0, proposals.length - 1));
  const active = proposals[index];
  useEffect(() => {
    list.current
      ?.querySelector<HTMLElement>(`[data-run="${active?.id}"]`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [active?.id]);
  if (!aiColumns.length) return null;
  // The row is named by what the AI read (e.g. the review text), else by its first visible text column.
  const name = (run: Run) => {
    const inputs = (byId.get(run.column_id)?.config as { inputs?: string[] } | undefined)?.inputs ?? [];
    const cells = rowById.get(run.row_id)?.cells ?? {};
    const input = inputs.map((key) => cells[key]).find((value) => value != null && value !== "");
    const value = input ?? cells[titleColumn?.key ?? ""] ?? run.row_name ?? t.noValue;
    const text = Array.isArray(value) ? value.join(", ") : String(value);
    return text.length > 280 ? text.slice(0, 279) + "…" : text;
  };
  const scope = column === "all" ? undefined : column;
  const one = (run: Run | undefined, decision: "accepted" | "rejected") => {
    if (run && writable && !busy) decide({ run_ids: [run.id] }, decision);
  };
  const onKey = (event: KeyboardEvent<HTMLElement>) => {
    const target = event.target as HTMLElement;
    if (event.ctrlKey || event.metaKey || event.altKey || target.closest("input, select, textarea, [role=combobox]")) return;
    const action = reviewKey(event.key);
    if (!action || !proposals.length) return;
    event.preventDefault();
    if (action === "next") setCurrent(Math.min(index + 1, proposals.length - 1));
    else if (action === "previous") setCurrent(Math.max(index - 1, 0));
    else one(active, action === "accept" ? "accepted" : "rejected");
  };
  const was = (run: Run) => {
    const col = byId.get(run.column_id);
    const value = rowById.get(run.row_id)?.cells[col?.key ?? ""];
    return value == null || value === "" ? "—" : display(col ?? {}, value);
  };
  const proposed = (run: Run) =>
    display(byId.get(run.column_id) ?? {}, (run.output as { value?: unknown } | null)?.value);
  const reason = (run: Run) => (run.output as { reason?: string } | null)?.reason;
  const level = (run: Run) => {
    const value = confidenceOf(run);
    return value ? <Badge tone={tone[value]}>{t21.confidence[value]}</Badge> : null;
  };
  const decisionButtons = (run: Run) =>
    writable && (
      <span className="t24-review-buttons">
        <Button size="compact" variant="primary" icon={<Check size={16} />} disabled={busy} onClick={() => one(run, "accepted")}>
          {t.accept}
        </Button>
        <Button size="compact" icon={<X size={16} />} disabled={busy} onClick={() => one(run, "rejected")}>
          {t.reject}
        </Button>
      </span>
    );
  const swipe = {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      start.current = e.clientX;
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      if (start.current != null) setDrag(e.clientX - start.current);
    },
    onPointerUp: (e: PointerEvent<HTMLElement>) => {
      const dx = start.current == null ? 0 : e.clientX - start.current;
      start.current = null;
      setDrag(0);
      if (dx > SWIPE) one(active, "accepted");
      else if (dx < -SWIPE) one(active, "rejected");
    },
    onPointerCancel: () => {
      start.current = null;
      setDrag(0);
    },
  };
  return (
    <div className="a9-ai-results t24-review" role="region" aria-label={t21.review} data-testid="ai-review">
      <Card title={`${t24.review.title} · ${runs.filter((r) => r.status === "done").length}`}>
        <p className="small muted" role="status">
          {t24.review.status(waiting, deferred, failed.length)}
        </p>
        <div className="p89-controls">
          <Select
            label={t.column}
            value={column}
            onChange={(v) => {
              setColumn(v);
              setCurrent(0);
            }}
            options={[{ value: "all", label: t21.allColumns }, ...aiColumns.map((c) => ({ value: c.key, label: c.title }))]}
          />
          <Select
            label={t24.review.confidence}
            value={confidence}
            onChange={(v) => {
              setConfidence(v);
              setCurrent(0);
            }}
            options={[
              { value: "all", label: t21.allConfidence },
              ...Object.entries(t21.confidence).map(([value, label]) => ({ value, label })),
            ]}
          />
        </div>
        {writable && (
          <div className="row wrap t24-review-bulk">
            <Button
              variant="primary"
              disabled={busy || !high}
              onClick={() => decide({ filter: { column: scope, confidence: "high" } }, "accepted")}
            >
              {t21.acceptHigh} ({high})
            </Button>
            <Button
              disabled={busy || !proposals.length}
              onClick={() => decide({ run_ids: proposals.slice(0, 2000).map((r) => r.id) }, "accepted")}
            >
              {t21.acceptShown} ({proposals.length})
            </Button>
            <Button
              disabled={busy || !proposals.length}
              onClick={() => decide({ run_ids: proposals.slice(0, 2000).map((r) => r.id) }, "rejected")}
            >
              {t21.rejectShown}
            </Button>
          </div>
        )}
        {!proposals.length && <p className="muted">{t24.review.empty}</p>}
        {!!proposals.length && narrow && active && (
          <div className="t24-review-phone">
            <p className="small muted">
              {t24.review.counter(index + 1, proposals.length)} · {t24.review.swipe}
            </p>
            <article
              className="t24-review-card"
              data-testid="ai-proposal"
              data-run={active.id}
              style={drag ? { transform: `translateX(${drag}px)` } : undefined}
              data-swipe={drag > SWIPE ? "accept" : drag < -SWIPE ? "reject" : undefined}
              {...(writable ? swipe : {})}
            >
              <strong>
                {byId.get(active.column_id)?.title} · {name(active)}
              </strong>
              <p className="t24-review-change">
                <span className="muted">{was(active)}</span> <ArrowRight size={14} aria-hidden="true" />{" "}
                <span className="t24-ai-value">{proposed(active)}</span>
              </p>
              {level(active)}
              {reason(active) && <p className="small muted">{reason(active)}</p>}
            </article>
            {writable && (
              <div className="t24-review-buttons t24-review-phone-buttons">
                <Button icon={<X size={16} />} disabled={busy} onClick={() => one(active, "rejected")}>
                  {t.reject}
                </Button>
                <Button
                  disabled={index >= proposals.length - 1}
                  onClick={() => setCurrent(Math.min(index + 1, proposals.length - 1))}
                >
                  {t24.review.skip}
                </Button>
                <Button variant="primary" icon={<Check size={16} />} disabled={busy} onClick={() => one(active, "accepted")}>
                  {t.accept}
                </Button>
              </div>
            )}
          </div>
        )}
        {!!proposals.length && !narrow && (
          <>
            {writable && <p className="small muted">{t24.review.keys}</p>}
            <div
              ref={list}
              className="t24-review-list"
              role="group"
              aria-label={`${t24.review.title}. ${t24.review.keys}`}
              tabIndex={0}
              onKeyDown={onKey}
              data-testid="ai-review-list"
            >
              {proposals.slice(0, 200).map((run, i) => (
                <div
                  key={run.id}
                  aria-current={i === index ? "true" : undefined}
                  className="t24-review-item"
                  data-run={run.id}
                  data-testid="ai-proposal"
                  onClick={() => setCurrent(i)}
                >
                  <div className="t24-review-what">
                    <strong>{name(run)}</strong>
                    <span className="small muted">{byId.get(run.column_id)?.title}</span>
                  </div>
                  <p className="t24-review-change">
                    <span className="muted">{was(run)}</span> <ArrowRight size={14} aria-hidden="true" />{" "}
                    <span className="t24-ai-value">{proposed(run)}</span>
                  </p>
                  <div className="t24-review-why">
                    {level(run)}
                    {reason(run) && <span className="small muted">{reason(run)}</span>}
                  </div>
                  {decisionButtons(run)}
                </div>
              ))}
            </div>
          </>
        )}
        {!!failed.length && (
          <details className="t24-review-errors">
            <summary>
              {t24.review.errors} · {failed.length}
            </summary>
            {failed.slice(0, 20).map((run) => (
              <p key={run.id} className="small" role="note">
                <strong>
                  {byId.get(run.column_id)?.title} · {name(run)}:
                </strong>{" "}
                {run.error}
              </p>
            ))}
          </details>
        )}
      </Card>
    </div>
  );
}
