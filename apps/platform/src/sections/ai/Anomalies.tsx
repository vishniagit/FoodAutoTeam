import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Card, Button, RowActions } from "../../ui/primitives";
import { DrillLink } from "../../experience/Navigation";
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
      {query.data?.reason && <p className="muted">{query.data.reason}</p>}
      <ul className="block-list ai-anomalies">
        {query.data?.items.slice(0, compact ? 5 : 20).map((item, i) => {
          // F21 (V20 №03): «Товар · wb» → name (two lines) and «WB · Продажи, шт.» on its own line.
          const cut = item.object.lastIndexOf(" · ");
          const provider = cut > 0 ? ai.providers[item.object.slice(cut + 3)] : undefined;
          const name = provider ? item.object.slice(0, cut) : item.object;
          const what = [provider, ai.metrics[item.metric] || item.metric]
            .filter(Boolean)
            .join(" · ");
          const meta = `${date(item.day)} · ${ai.observed}: ${
            ["revenue", "expense"].includes(item.metric)
              ? money(Number(item.value))
              : item.value
          } · ${ai.expected}: ${
            ["revenue", "expense"].includes(item.metric)
              ? money(Number(item.expected))
              : item.expected
          }`;
          return (
            <li key={i} className="block-row ai-anomaly-item">
              <div className="block-row-text">
                <strong className="ai-anomaly-name" title={name}>{name}</strong>
                <span className="ai-anomaly-what">{what}</span>
                <small>{meta}</small>
              </div>
              <RowActions>
                <Button
                  size="compact"
                  onClick={() => {
                    setOpen(true);
                    void job.request("anomaly_explain", day);
                  }}
                >
                  {ai.why}
                </Button>
                <Button size="compact" onClick={() => go(item.href)}>
                  {ai.open}
                </Button>
              </RowActions>
            </li>
          );
        })}
      </ul>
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
