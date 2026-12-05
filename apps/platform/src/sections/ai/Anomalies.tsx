import { FieldHelp } from "../../help/FieldHelp";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { snapshotRefresh } from "../../api/resilience";
import { result, type Me } from "../../shell/model";
import { Card, Button, RowActions } from "../../ui/primitives";
import { DrillLink } from "../../experience/Navigation";
import { QueryState } from "../../shell/Screens";
import { date } from "../../lib/format";
import { SidePanel } from "../../ui/SidePanel";
import { AIState } from "../ai-data/job";
import { useDraft } from "./draft";
import Explanation from "./Explanation";
import BlockMenuTask from "../../ui/BlockMenuTask";
import { ai } from "./copy";
import { anomalyCopy, describeAnomaly } from "./anomaly-model";
import { AttentionMark, attentionProps } from "../../ui/Attention";
import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import "./ai.css";
export default function Anomalies({
  me,
  go,
  compact = false,
}: {
  me: Me;
  go: (href: string) => void;
  compact?: boolean;
}) {
  const query = useQuery({
    queryKey: ["platform", "anomalies", me.id],
    queryFn: async ({ signal }) => {
      const request = await api.GET("/v3/insights/anomalies", { signal });
      const data = await result(Promise.resolve(request));
      return { ...data, refreshing: request.response.headers.get("X-Snapshot-Refreshing") === "true" };
    },
    ...snapshotRefresh,
  });
  const job = useDraft();
  const availability = useAIAvailability("anomaly_explain", ai.anomalies, !!query.data?.items.length);
  const [open, setOpen] = useState(false);
  const [task, setTask] = useState<string>();
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
  }).format(new Date(Date.now() - 86400000));
  return (
    <Card
      title={ai.anomalies}
      footer={
        compact && !!query.data?.items.length ? (
          <DrillLink href="/insights?tab=anomalies" title={ai.allAnomalies} />
        ) : undefined
      }
    >
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      <p className="muted small ai-anomaly-intro">{anomalyCopy.intro}</p>
      {!compact && (
        <details className="ai-anomaly-method">
          <summary>{anomalyCopy.methodTitle}</summary>
          <ul>
            {anomalyCopy.method.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      )}
      {query.data?.items.some((item) => item.kind === "sales") && me.sections.includes("settings") && (
        <DrillLink href="/settings?tab=calculations&parameter=insights.anomaly_z" title={anomalyCopy.openThreshold} />
      )}
      {query.data?.reason && <p className="muted">{query.data.reason}</p>}
      <AIAvailabilityNotice availability={availability} />
      <ul className="block-list ai-anomalies">
        {query.data?.items.slice(0, compact ? 5 : 20).map((item, i) => {
          // U22 text + F21 (V20 №03) layout: product name on up to two lines, what happened
          // on its own line, then date · severity · what to do.
          const story = describeAnomaly(item, me.permissions.includes("procurement.read"));
          const meta = `${date(item.day)} · ${story.severity} · ${story.action}`;
          return (
            <li key={i} className="block-row ai-anomaly-item" {...attentionProps(story.attention)}>
              <div className="block-row-text">
                <strong className="ai-anomaly-name" title={story.name}>{story.name}</strong>
                <span className="ai-anomaly-what">
                  {story.attention ? <AttentionMark level={story.attention}>{story.event}</AttentionMark> : story.event}
                </span>
                <div className="field-label-with-help">
                  <small>{meta}</small>
                  <FieldHelp title={story.severity} text={item.kind === "sales" ? `${story.basis}. ${anomalyCopy.threshold}` : story.basis} />
                </div>
              </div>
              <RowActions>
                <Button
                  size="compact"
                  busy={job.busy && open}
                  disabled={job.busy || !availability.available}
                  onClick={() => {
                    setOpen(true);
                    void job.request("anomaly_explain", day);
                  }}
                >
                  {ai.why}
                </Button>
                <Button size="compact" onClick={() => go(story.href)}>
                  {story.go}
                </Button>
                {me.permissions.includes("tasks.write") && (
                  <Button size="compact" variant="ghost" onClick={() => setTask(`${story.title} → ${story.action}`)}>
                    {anomalyCopy.task}
                  </Button>
                )}
              </RowActions>
            </li>
          );
        })}
      </ul>
      <SidePanel
        open={open}
        close={() => setOpen(false)}
        title={ai.why}
        description={anomalyCopy.whyHint}
      >
        <AIState {...job} retry={availability.available ? job.retry : undefined} me={me} />
        {job.data?.status === "done" && job.data.result && (
          <Explanation
            value={job.data.result}
            create={
              me.permissions.includes("tasks.write") ? setTask : undefined
            }
          />
        )}
      </SidePanel>
      {task && (
        <BlockMenuTask
          title={task}
          href="/insights?tab=anomalies"
          close={() => setTask(undefined)}
        />
      )}
    </Card>
  );
}
