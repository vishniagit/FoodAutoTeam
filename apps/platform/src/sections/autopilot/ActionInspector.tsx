import { AttentionFilter } from "../../explain/AttentionFilter";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { decisionResult, DecisionError } from "./decision-result";
import { DecisionDeferral } from "./DecisionDeferral";
import DecisionPreview from "./DecisionPreview";
import { confirmLabel, decisionName } from "./decision-preview";
import { f3 } from "./f3-copy";
import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type SearchItem } from "../../shell/model";
import { Badge, Button, Card, Input } from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { DateValue, Failure, Missing, State } from "../../ui/Operations";
import { t } from "./copy";
import { canConfirm, queryKey } from "./model";
import { Snapshot } from "./RuleTrial";

export function ActionInspector({
  id,
  liveWrites,
  canDecide,
  close,
}: {
  id: string;
  liveWrites?: boolean;
  canDecide: boolean;
  close: () => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...queryKey, "journal", id],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/autopilot/journal/{identity}", {
          params: { path: { identity: id } },
          signal,
        }),
      ),
    refetchInterval: (q) =>
      ["confirmed", "running"].includes(q.state.data?.item.status ?? "")
        ? 1000
        : false,
  });
  const item = query.data?.item;
  const [reason, setReason] = useState("");
  const decide = useMutation({
    mutationFn: (action: "confirm" | "cancel") =>
      action === "confirm"
        ? decisionResult(
            api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          )
        : decisionResult(
            api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <Inspector
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.journal}
    >
      <State query={query} />
      {item && (
        <div className="stack dashboard-gap">
          <h3>
            {t.providers[item.provider]} · {t.kinds[item.kind]} ·{" "}
            {decisionName(item.preview, item.subject)}
          </h3>
          <Badge>{t.statuses[item.status]}</Badge>
          {item.status === "deferred" && item.deferred_until && (
            <p>{t.deferredUntil} <DateValue value={item.deferred_until} /></p>
          )}
          {item.status === "draft" && item.returned_at && <p>{t.returned}</p>}
          <DecisionPreview preview={item.preview} subject={item.subject} kind={item.kind} />
          {Array.isArray(item.preview.validation_errors) &&
            item.preview.validation_errors.length > 0 && (
              <p role="alert">
                {item.preview.validation_errors.map(String).join(" · ")}
              </p>
            )}
          {item.status === "draft" && canDecide && item.preview.can_confirm !== false && (
            <>
              <p className="muted">{f3.confirmHint} {liveWrites === false ? t.confirmTrial : liveWrites === true ? t.confirmHint : null}</p>
              <Input
                label={f3.reason}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <div className="autopilot-actions">
                <Button
                  variant="primary"
                  disabled={!canConfirm(item) || decide.isPending}
                  onClick={() => decide.mutate("confirm")}
                >
                  {confirmLabel([item])}
                </Button>
                {item.can_cancel === true && <Button
                  disabled={decide.isPending}
                  onClick={() => decide.mutate("cancel")}
                >
                  {t.cancel}
                </Button>}
              </div>
            </>
          )}
          {canDecide && item.preview.can_confirm !== false && <DecisionDeferral key={item.version} item={item} />}
          <Failure
            error={decide.error instanceof DecisionError ? null : decide.error}
          />
          {decide.error instanceof DecisionError && (
            <p role="alert">{decide.error.message}</p>
          )}
          <dl className="live-facts">
            <div>
              <dt>{t.author}</dt>
              <dd>{String(item.preview.created_by_name ?? f3.actorMissing)}</dd>
            </div>
            <div>
              <dt>{t.approver}</dt>
              <dd>
                {typeof item.preview.confirmed_by_name === "string" ? (
                  item.preview.confirmed_by_name
                ) : (
                  <Missing reason={t.statuses.draft} />
                )}
              </dd>
            </div>
          </dl>
          <section>
            <h4>{t.execution}</h4>
            <p role="status">
              {item.status === "dry_run_ok"
                ? t.dryRun
                : item.error || t.statuses[item.status]}
            </p>
          </section>
          <section>
            <h4>{t.readback}</h4>
            {query.data?.readback ? (
              <Snapshot value={query.data.readback} />
            ) : (
              <p className="muted">
                {item.status === "dry_run_ok" ? t.dryRun : query.data?.readback_reason ?? t.noReadback}
              </p>
            )}
          </section>
          <section>
            <h4>{t.timeline}</h4>
            <ol className="autopilot-timeline">
              {query.data?.events.map((event) => (
                <li key={event.id}>
                  <strong>
                    {event.early_return && event.action === "mp_action.draft" ? t.returnedEarly :
                      event.deferred_until && event.action === "mp_action.draft" ? t.returned :
                        t.events[event.action as keyof typeof t.events] ?? t.unknownEvent}
                  </strong>
                  <span>{event.actor}</span>
                  <DateValue value={event.created_at} time zone="Europe/Moscow" />
                  {event.deferred_until && <span>{t.deferredUntil} <DateValue value={event.deferred_until} /></span>}
                  {event.reason && <span>{event.reason}</span>}
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </Inspector>
  );
}

export function SignalTasks({ select }: { select: (item: SearchItem) => void }) {
  const [onlyAttention, setOnlyAttention] = useState(false);
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "signals", onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/signals", {
          params: { query: { only_attention: onlyAttention, cursor: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <Card title={t.signals}>
      <p className="muted">{t.signalHint}</p>
      <State query={query} />
      <AttentionFilter count={query.data?.pages[0]?.attention_total} only={onlyAttention}
        onChange={setOnlyAttention} />
      {query.data &&
        (items.length ? (
          <ul className="live-list">
            {items.map((item) => (
              <li key={item.id}>
                <span>{item.title} <AttentionLabel signal={item.attention} compact /></span>
                <Button
                  size="compact"
                  onClick={() =>
                    select({ kind: "task", id: item.id, title: item.title })
                  }
                >
                  {t.openTask}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noSignals}</p>
        ))}
      {query.hasNextPage && (
        <Button
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
        >
          {t.loadMore}
        </Button>
      )}
    </Card>
  );
}
