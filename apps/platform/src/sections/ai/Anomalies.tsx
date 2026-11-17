import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Card, Button } from "../../ui/primitives";
import { QueryState } from "../../shell/Screens";
import { date, money } from "../../lib/format";
import { SidePanel } from "../../ui/SidePanel";
import { AIState } from "../ai-data/job";
import { useDraft } from "./draft";
import Explanation from "./Explanation";
import BlockMenuTask from "../../ui/BlockMenuTask";
import { ai } from "./copy";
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
    queryFn: () => result(api.GET("/v3/insights/anomalies")),
  });
  const job = useDraft();
  const [open, setOpen] = useState(false);
  const [task, setTask] = useState<string>();
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
  }).format(new Date(Date.now() - 86400000));
  return (
    <Card title={ai.anomalies}>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data?.reason && <p className="muted">{query.data.reason}</p>}
      <div className="stack">
        {query.data?.items.slice(0, compact ? 5 : 20).map((item, i) => (
          <article key={i} className="ai-anomaly-item">
            <strong>
              {item.object} · {ai.metrics[item.metric] || item.metric}
            </strong>
            <p>
              {date(item.day)} · {ai.observed}:{" "}
              {["revenue", "expense"].includes(item.metric)
                ? money(Number(item.value))
                : item.value}{" "}
              · {ai.expected}:{" "}
              {["revenue", "expense"].includes(item.metric)
                ? money(Number(item.expected))
                : item.expected}
            </p>
            <div className="row">
              <Button
                onClick={() => {
                  setOpen(true);
                  void job.request("anomaly_explain", day);
                }}
              >
                {ai.why}
              </Button>
              <Button onClick={() => go(item.href)}>{ai.open}</Button>
            </div>
          </article>
        ))}
      </div>
      {compact && !!query.data?.items.length && (
        <Button onClick={() => go("/insights?tab=anomalies")}>
          {ai.allAnomalies}
        </Button>
      )}
      <SidePanel
        open={open}
        close={() => setOpen(false)}
        title={ai.why}
        description={ai.anomalies}
      >
        <AIState {...job} me={me} />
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
