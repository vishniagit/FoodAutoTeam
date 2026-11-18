import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Badge, Button, Card, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f2 } from "./f2Copy";
import { f } from "./copy";
import { canClose, monthLabel, response } from "./model";
import { Failure, financeKey, State, useWrite } from "./shared";
import type { Tab } from "./Finance";
const destinations: Record<string, Tab> = {
  sources: "expenses",
  costs: "costs",
  marketplace: "structure",
  advertising: "structure",
  company: "expenses",
  execution: "expenses",
  financing: "pnl",
  taxes: "pnl",
  close: "pnl",
};
export default function Closing({
  month,
  me,
  go,
}: {
  month: string;
  me: Me;
  go: (tab: Tab) => void;
}) {
  const query = useQuery({
    queryKey: [...financeKey, "close", month],
    queryFn: () =>
      response(
        api.GET("/v3/pnl/{month}/close", { params: { path: { month } } }),
      ),
  });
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
          <p className="muted">{f.closeHint}</p>
          <ol className="p6-checklist">
            {query.data.steps.map((step) => (
              <li key={step.code}>
                <div className="row-between">
                  <strong>{step.label}</strong>
                  <Badge
                    tone={step.state === "complete" ? "success" : "warning"}
                  >
                    {f.steps[step.state]}
                  </Badge>
                  <Button onClick={() => go(destinations[step.code] || "pnl")}
                      >
                        {f.goSource}
                  </Button>
                </div>
                {step.issues.length > 0 && (
                  <ul>
                    {step.issues.map((issue) => (
                      <li key={issue}>{issue}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
          {me.permissions.includes("finance.write") && <Button
            variant="primary"
            disabled={
              query.data.status === "closed"
                ? !effectiveRoles(me).includes("head")
                : !canClose(me, query.data)
            }
            onClick={() => setConfirm(true)}
          >
            {query.data.status === "closed" ? f2.reopen : f.close}
          </Button>}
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
