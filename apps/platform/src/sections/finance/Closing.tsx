import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Badge, Button, Card, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f2 } from "./f2Copy";
import { f } from "./copy";
import { canClose, monthLabel, response } from "./model";
import { Failure, financeKey, State, useWrite } from "./shared";
import { DrillLink, useScreenParams } from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { closingSource } from "./close-navigation";

export default function Closing({ month, me }: { month: string; me: Me }) {
  const focus = useScreenParams().get("closeStep");
  const active = useScreenActive();
  const focusTarget = useRef<HTMLLIElement>(null);
  const query = useQuery({
    queryKey: [...financeKey, "close", month],
    queryFn: () =>
      response(
        api.GET("/v3/pnl/{month}/close", { params: { path: { month } } }),
      ),
  });
  useEffect(() => {
    if (!active || !focus || !query.isSuccess) return;
    const frame = requestAnimationFrame(() => focusTarget.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [active, focus, query.isSuccess]);
  const isHead = effectiveRoles(me).includes("head");
  const recalculate = useWrite(() => response(api.POST("/v3/pnl/{month}/recalculate-sales", {
    params: { path: { month } },
  })));
  const [confirm, setConfirm] = useState(false);
  const [reason, setReason] = useState("");
  const mutation = useWrite(
    () =>
      response(
        api.POST(
          query.data!.status === "closed"
            ? "/v3/pnl/{month}/reopen"
            : "/v3/pnl/{month}/close",
          {
            params: { path: { month } },
            body: {
              version: query.data!.version,
              source_hash: query.data!.source_hash,
              reason: reason.trim(),
            },
          },
        ),
      ),
    () => setConfirm(false),
  );
  return (
    <ScreenLayout page="finance:close">
      <>
        <State query={query} />
        {query.data && (
          <ScreenBlock
            id="details"
            title={blockTitle(
              `${f.tabs.close} · ${monthLabel(month)}`,
              layoutCopy.details,
            )}
          >
            <Card
              title={`${f.tabs.close} · ${monthLabel(month)}`}
              aside={
                <Badge
                  tone={query.data.status === "closed" ? "success" : "warning"}
                >
                  {query.data.status === "closed" ? f.closed : f.onReview}
                </Badge>
              }
            >
              <p className="muted">
                {f.closeHint} {f.closeProgress(query.data.steps.filter((step) => step.state !== "blocked").length, query.data.steps.length)}
              </p>
              <Failure error={recalculate.error} />
              <ol className="p6-checklist">
                {query.data.steps.map((step) => {
                  const summary = closingSource(month, step.code);
                  return (
                    <li
                      key={step.code}
                      data-close-check={step.code}
                      ref={focus === step.code ? focusTarget : undefined}
                      tabIndex={-1}
                    >
                      <div className="row-between">
                        <strong>{step.label}</strong>
                        <Badge
                          tone={
                            step.state === "complete" ? "success" : "warning"
                          }
                        >
                          {f.steps[step.state]}
                        </Badge>
                        {!step.sources?.length && (
                          <DrillLink href={summary.href} title={summary.title} />
                        )}
                      </div>
                      {step.state === "blocked" && !step.sources?.length && <p className="muted">{summary.hint}</p>}
                      {step.issues.length > 0 && (
                        <ul>
                          {step.sources?.length
                            ? step.sources.map((source) => {
                                const destination = closingSource(
                                  month,
                                  step.code,
                                  source,
                                );
                                return (
                                  <li key={source.key}>
                                    {source.title}{" "}
                                    <DrillLink
                                      href={destination.href}
                                      title={destination.title}
                                    />
                                    {source.key === "normalization" && isHead && me.permissions.includes("finance.write") && (
                                      <Button disabled={recalculate.isPending} onClick={() => recalculate.mutate()}>
                                        {f.recalculate(monthLabel(month))}
                                      </Button>
                                    )}
                                    {destination.hint && (
                                      <p className="muted">
                                        {destination.hint}
                                      </p>
                                    )}
                                  </li>
                                );
                              })
                            : step.issues.map((issue) => (
                                <li key={issue}>{issue}</li>
                              ))}
                        </ul>
                      )}
                    </li>
                  );
                })}
              </ol>
              {me.permissions.includes("finance.write") && (
                <Button
                  variant="primary"
                  disabled={
                    query.data.status === "closed"
                      ? !effectiveRoles(me).includes("head")
                      : !canClose(me, query.data)
                  }
                  title={!isHead ? f.closeRole : !query.data.can_close && query.data.status !== "closed" ? f.closeHint : undefined}
                  onClick={() => setConfirm(true)}
                >
                  {query.data.status === "closed" ? f2.reopen : f.close}
                </Button>
              )}
            </Card>
          </ScreenBlock>
        )}
        <Dialog
          open={confirm}
          onOpenChange={setConfirm}
          title={query.data?.status === "closed" ? f2.reopen : f.closeConfirm}
          description={
            query.data?.status === "closed"
              ? f2.reopenDescription
              : f.closeDescription
          }
        >
          <Input
            label={f.comment}
            value={reason}
            minLength={3}
            onChange={(e) => setReason(e.target.value)}
          />
          <Failure error={mutation.error} />
          <Button
            variant="primary"
            disabled={
              mutation.isPending ||
              reason.trim().length < 3 ||
              !query.data ||
              (query.data.status === "closed"
                ? !effectiveRoles(me).includes("head")
                : !canClose(me, query.data))
            }
            onClick={() => mutation.mutate(undefined)}
          >
            {query.data?.status === "closed" ? f2.reopen : f.closeConfirm}
          </Button>
        </Dialog>
      </>
    </ScreenLayout>
  );
}
