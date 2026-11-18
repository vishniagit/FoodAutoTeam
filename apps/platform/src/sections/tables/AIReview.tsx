import { useMemo, useState } from "react";
import { Badge, Button, Card, Select } from "../../ui/primitives";
import { t, t21 } from "./copy";
import { display, type Column, type Row, type Run } from "./model";

type Confidence = "high" | "medium" | "low";
export type Decision = {
  run_ids?: string[];
  filter?: { column?: string; confidence?: Confidence };
};
const confidenceOf = (run: Run) =>
  ((run.output as { confidence?: Confidence } | null)?.confidence ??
    null) as Confidence | null;
const tone = { high: "success", medium: "warning", low: "danger" } as const;

/** Review queue for AI proposals: confidence, reason, bulk decisions (T21; the full panel is T2). */
export default function AIReview({
  columns,
  runs,
  rows,
  writable,
  busy,
  decide,
}: {
  columns: Column[];
  runs: Run[];
  rows: Row[];
  writable: boolean;
  busy: boolean;
  decide: (target: Decision, decision: "accepted" | "rejected") => void;
}) {
  const [column, setColumn] = useState("all"),
    [confidence, setConfidence] = useState("all");
  const aiColumns = columns.filter((c) => c.type === "ai");
  const titleColumn = columns.find((c) => c.type === "text");
  const byId = useMemo(() => new Map(columns.map((c) => [c.id, c])), [columns]);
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
  const waiting = runs.filter((r) =>
    ["queued", "running"].includes(r.status),
  ).length;
  const deferred = runs.filter((r) => r.status === "deferred").length;
  if (
    !proposals.length &&
    !failed.length &&
    !waiting &&
    !deferred &&
    column === "all" &&
    confidence === "all"
  )
    return null;
  const name = (run: Run) =>
    run.row_name ??
    String(
      rows.find((r) => r.id === run.row_id)?.cells[titleColumn?.key ?? ""] ??
        t.noValue,
    );
  const scope = column === "all" ? undefined : column;
  return (
    <div
      className="a9-ai-results"
      tabIndex={0}
      role="region"
      aria-label={t21.review}
    >
      <Card
        title={`${t21.review} · ${runs.filter((r) => r.status === "done").length}`}
      >
        <p className="small muted" role="status">
          {waiting} {t.queued} · {deferred} {t21.jobsDeferred.toLowerCase()} ·{" "}
          {failed.length} {t.failedRun}
        </p>
        <div className="p89-controls">
          <Select
            label={t.column}
            value={column}
            onChange={setColumn}
            options={[
              { value: "all", label: t21.allColumns },
              ...aiColumns.map((c) => ({ value: c.key, label: c.title })),
            ]}
          />
          <Select
            label={t21.allConfidence}
            value={confidence}
            onChange={setConfidence}
            options={[
              { value: "all", label: t21.allConfidence },
              ...Object.entries(t21.confidence).map(([value, label]) => ({
                value,
                label,
              })),
            ]}
          />
        </div>
        {writable && (
          <div className="row wrap">
            <Button
              variant="primary"
              disabled={busy || !high}
              onClick={() =>
                decide(
                  { filter: { column: scope, confidence: "high" } },
                  "accepted",
                )
              }
            >
              {t21.acceptHigh} ({high})
            </Button>
            <Button
              disabled={busy || !proposals.length}
              onClick={() =>
                decide(
                  { run_ids: proposals.slice(0, 2000).map((r) => r.id) },
                  "accepted",
                )
              }
            >
              {t21.acceptShown} ({proposals.length})
            </Button>
            <Button
              disabled={busy || !proposals.length}
              onClick={() =>
                decide(
                  { run_ids: proposals.slice(0, 2000).map((r) => r.id) },
                  "rejected",
                )
              }
            >
              {t21.rejectShown}
            </Button>
          </div>
        )}
        <div className="stack">
          {proposals.slice(0, 200).map((run) => {
            const col = byId.get(run.column_id);
            const level = confidenceOf(run);
            const reason = (run.output as { reason?: string } | null)?.reason;
            return (
              <div
                className="p89-suggestion"
                key={run.id}
                data-testid="ai-proposal"
              >
                <strong>
                  {col?.title} · {name(run)}
                </strong>
                <p>
                  {display(
                    col ?? {},
                    (run.output as { value?: unknown } | null)?.value,
                  )}
                </p>
                {level && (
                  <Badge tone={tone[level]}>{t21.confidence[level]}</Badge>
                )}
                {reason && <p className="small muted">{reason}</p>}
                {writable && (
                  <>
                    <Button
                      disabled={busy}
                      onClick={() => decide({ run_ids: [run.id] }, "accepted")}
                    >
                      {t.accept}
                    </Button>
                    <Button
                      disabled={busy}
                      onClick={() => decide({ run_ids: [run.id] }, "rejected")}
                    >
                      {t.reject}
                    </Button>
                  </>
                )}
              </div>
            );
          })}
          {failed.slice(0, 20).map((run) => (
            <div className="p89-suggestion" key={run.id}>
              <strong>
                {byId.get(run.column_id)?.title} · {name(run)}
              </strong>
              <p role="note">{run.error}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
