import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { effectiveRoles } from "../../shell/model";
import { a9 } from "../../i18n/a9";
import { AIError, AIState, aiResponse } from "../ai-data/job";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { toast } from "sonner";
import { api } from "../../api/client";
import { Button, Select } from "../../ui/primitives";
import { t, t21 } from "./copy";
import { tableKey } from "./model";
import { t24 } from "../../i18n/t24";
import AIConfirmation from "../reports/AIConfirmation";
import { useTableContent } from "./useTableContent";

export function TableAiTools({
  me,
  id,
  writable,
  action,
  fresh,
  filters,
  sorts,
  selected,
  setAiColumn,
  aiSelection,
  setAiSelection,
  aiScope,
  setAiScope,
  launch,
  aiEstimate,
  setAiEstimate,
  runs,
  runItems,
  aiColumns,
  aiKey,
  aiRule,
  aiInputs,
  launchRuns,
  launchFinished,
}: Pick<ReturnType<typeof useTableContent>,
  "me" | "id" | "writable" | "action" | "fresh" | "filters" | "sorts" | "selected" | "setAiColumn" | "aiSelection" | "setAiSelection" | "aiScope" | "setAiScope" | "launch" | "aiEstimate" | "setAiEstimate" | "runs" | "runItems" | "aiColumns" | "aiKey" | "aiRule" | "aiInputs" | "launchRuns" | "launchFinished"
>) {
  const availability = useAIAvailability("table_ai_cell", t.ai, writable && aiColumns.length > 0);
  return (
    writable && aiColumns.length > 0 && (
      <div className="stack a9-ai-tools" role="group" aria-label={t.ai}>
        <AIAvailabilityNotice availability={availability} />
        {aiRule && (
          <p className="t24-rule small" data-coach="rule">
            <strong>
              {t24.ai.rule} «{aiColumns.find((c) => c.key === aiKey)?.title}»:
            </strong>{" "}
            {aiRule}
            {aiInputs ? <span className="muted"> · {t24.ai.inputs}: {aiInputs}</span> : null}
          </p>
        )}
        <div className="p89-controls">
          <Select
            label={t.column}
            value={aiKey}
            onChange={setAiColumn}
            options={aiColumns.map((c) => ({
              value: c.key,
              label: c.title,
            }))}
          />
          <Button
            variant="primary"
            data-coach="sample"
            className={fresh && !aiEstimate && !launch ? "t24-highlight" : undefined}
            title={t24.ai.sampleHint}
            busy={action.busy && aiSelection?.scope === "sample"}
            disabled={action.busy || !availability.available}
            onClick={() => {
              const body = { column: aiKey, all_empty: false, scope: "sample" as const, filters, sorts };
              setAiSelection(body);
              void action.run(
                () =>
                  aiResponse(
                    api.POST("/v3/tables/{identity}/ai-estimate", {
                      params: { path: { identity: id } },
                      body,
                    }),
                  ),
                setAiEstimate,
              );
            }}
          >
            {t24.ai.sample}
          </Button>
          <Select
            label={t21.scope}
            value={aiScope}
            onChange={(v) => setAiScope(v as typeof aiScope)}
            options={Object.entries(t21.scopes).map(([value, label]) => ({
              value,
              label,
            }))}
          />
          <Button
            busy={action.busy && aiSelection?.scope !== "sample"}
            disabled={
              action.busy || !availability.available || (aiScope === "selected" && !selected.length)
            }
            onClick={() => {
              const body = {
                column: aiKey,
                all_empty: false,
                scope: aiScope,
                filters,
                ...(aiScope === "selected"
                  ? { row_ids: [...selected] }
                  : {}),
              };
              setAiSelection(body);
              void action.run(
                () =>
                  aiResponse(
                    api.POST("/v3/tables/{identity}/ai-estimate", {
                      params: { path: { identity: id } },
                      body,
                    }),
                  ),
                setAiEstimate,
              );
            }}
          >
            {t21.run}
          </Button>
        </div>
        {!launchRuns.length && runItems.some((r) => ["queued", "running"].includes(r.status)) && (
          <AiProgress
            phase={runItems.some((r) => r.status === "running") ? "running" : "queued"}
            label={`${t21.running}: ${u22.tables.active(runItems.filter((r) => ["queued", "running"].includes(r.status)).length)}`}
            since={runItems.filter((r) => ["queued", "running"].includes(r.status)).reduce((min, r) => (r.created_at < min ? r.created_at : min), "9999")}
            detail={runItems.some((r) => r.status === "deferred") ? u22.tables.deferredCount(runItems.filter((r) => r.status === "deferred").length) : undefined}
            expected={u22.ai.typicalLong}
          />
        )}
        {!!launchRuns.length && (() => {
          const deferred = launchRuns.filter((r) => r.status === "deferred").length,
            failed = launchRuns.filter((r) => r.status === "failed").length,
            active = launchRuns.filter((r) => ["queued", "running"].includes(r.status)).length;
          const phase = active
            ? launchRuns.some((r) => r.status === "running") ? "running" : "queued"
            : deferred
              ? "deferred"
              : failed
                ? "error"
                : "done";
          return (
            <AiProgress
              phase={phase}
              compact={phase === "done"}
              since={launchRuns.reduce((min, r) => (r.created_at < min ? r.created_at : min), launchRuns[0].created_at)}
              label={phase === "running" || phase === "queued" ? `${t21.running}: ${u22.tables.progress(launchFinished - deferred, launchRuns.length)}` : undefined}
              detail={
                phase === "deferred"
                  ? `${u22.ai.deferredDetail} · ${u22.tables.deferredCount(deferred)}`
                  : phase === "done"
                    ? u22.tables.reviewHint
                    : deferred
                      ? u22.tables.deferredCount(deferred)
                      : undefined
              }
              error={u22.tables.failed(failed)}
              expected={u22.ai.typicalLong}
            />
          );
        })()}
        <AIState
          me={me}
          error={
            action.error
              ? new AIError(
                  action.error.includes("выключена") ? 409 : 400,
                  action.error,
                )
              : runs.error
          }
        />
      </div>
    )
  );
}

export function TableAiConfirmation({
  me,
  id,
  client,
  action,
  aiSelection,
  setLaunch,
  aiEstimate,
  setAiEstimate,
  aiKey,
}: Pick<ReturnType<typeof useTableContent>,
  "me" | "id" | "client" | "action" | "aiSelection" | "setLaunch" | "aiEstimate" | "setAiEstimate" | "aiKey"
>) {
  const availability = useAIAvailability("table_ai_cell", t.ai, !!aiEstimate);
  return (
    aiEstimate && (
      <AIConfirmation
        estimate={{ ...aiEstimate, ready: aiEstimate.ready && availability.available }}
        help={
          <>
            <AIAvailabilityNotice availability={availability} />
            <AIState
              me={me}
              error={
                action.error
                  ? new AIError(
                      action.error.includes("выключена") ? 409 : 400,
                      action.error,
                    )
                  : null
              }
            />
            {aiEstimate.reason?.includes("выключена") &&
              effectiveRoles(me).includes("admin") && (
                <a href="/settings?tab=ai">{a9.settings}</a>
              )}
            <dl className="p89-ai-estimate" data-testid="ai-estimate-t21">
              <dt>{t21.jobsNow}</dt>
              <dd>{aiEstimate.jobs_now ?? 0}</dd>
              <dt>{t21.jobsDeferred}</dt>
              <dd>{aiEstimate.jobs_deferred ?? 0}</dd>
              <dt>{t21.skippedEmpty}</dt>
              <dd>{aiEstimate.skipped_empty ?? 0}</dd>
              <dt>{t21.skippedManual}</dt>
              <dd>{aiEstimate.skipped_manual ?? 0}</dd>
              {aiEstimate.eta_seconds != null && (
                <>
                  <dt>{t21.eta}</dt>
                  <dd>
                    {Math.max(1, Math.round(aiEstimate.eta_seconds / 60))}
                  </dd>
                </>
              )}
            </dl>
          </>
        }
        title={aiSelection?.scope === "sample" ? t24.ai.sample : a9.fill}
        close={() => setAiEstimate(null)}
        busy={action.busy}
        confirm={() =>
          void action.run(
            () =>
              aiResponse(
                api.POST("/v3/tables/{identity}/ai-run", {
                  params: { path: { identity: id } },
                  body: aiSelection ?? {
                    column: aiKey,
                    all_empty: false,
                    scope: "empty",
                  },
                }),
              ),
            (result) => {
              setAiEstimate(null);
              setLaunch(result.items[0]?.launch_id ?? "");
              if (result.deferred)
                toast.info(t21.deferred(result.deferred));
              void client.invalidateQueries({
                queryKey: [...tableKey, id, "runs"],
              });
            },
          )
        }
      />
    )
  );
}
