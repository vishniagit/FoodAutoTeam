import { DataWarning } from "../../ui/DataWarning";
import { p12 } from "../../i18n/p12";
import { effectiveRoles } from "../../shell/model";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Card, Button } from "../../ui/primitives";
import { text } from "../../ui/Operations";
import { AIState, aiResponse } from "../ai-data/job";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { useDraft } from "./draft";
import { strings } from "./Explanation";
import { ai } from "./copy";
export default function DaySummary({ me }: { me: Me }) {
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Moscow",
  }).format(new Date());
  const job = useDraft();
  const availability = useQuery({
    queryKey: ["platform", "ai", "availability", me.id, "day_summary"],
    queryFn: () =>
      aiResponse(
        api.GET("/v3/ai/availability", {
          params: { query: { task_code: "day_summary" } },
        }),
      ),
    retry: false,
  });
  const latest = useQuery({
    queryKey: ["platform", "ai", "day", me.id, day],
    queryFn: () =>
      aiResponse(
        api.GET("/v3/ai/jobs/latest", {
          params: { query: { task_code: "day_summary", subject_id: day } },
        }),
      ),
    retry: false,
    refetchInterval: (query) =>
      ["queued", "running"].includes(query.state.data?.job?.status ?? "")
        ? 2000
        : false,
  });
  const data = job.data ?? latest.data?.job;
  // A run started elsewhere (another tab, the morning schedule) is shown too.
  const pendingLatest = !job.busy && !job.data && ["queued", "running"].includes(latest.data?.job?.status ?? "");
  const disabled = availability.data?.enabled === false;
  const value = data?.status === "done" ? data.result : null;
  return (
    <Card
      title={ai.summary}
      aside={
        !disabled && <Button
          busy={job.busy || pendingLatest}
          disabled={job.busy || pendingLatest || availability.data?.available === false}
          onClick={() => void job.request("day_summary", day)}
        >
          {ai.refresh}
        </Button>
      }
    >
      <AIState
        {...job}
        error={job.error || latest.error || availability.error}
        me={me}
      />
      {pendingLatest && (
        <AiProgress
          phase={aiPhase(latest.data?.job?.status)}
          since={latest.data?.job?.created_at}
          expected={u22.ai.typical}
        />
      )}
      {disabled && <DataWarning title={ai.summaryDisabled} impact={ai.summaryDisabledImpact} action={
        effectiveRoles(me).includes("admin") && me.permissions.includes("notifications.read")
          ? <a href="/settings?tab=ai">{p12.settings} → {p12.settingsTabs.ai}</a>
          : <>{ai.askAdmin} <a href="/help?section=home#home-overview">{ai.summaryHelp}</a></>
      } />}
      {value ? (
        <div className="stack">
          <p>{text(value.headline)}</p>
          <ul>
            {strings(value.points).map((point, i) => (
              <li key={i}>{point}</li>
            ))}
          </ul>
          <p>{text(value.first_step)}</p>
        </div>
      ) : (
        !disabled && !job.busy && !pendingLatest && (
          <p className="muted">
            {availability.data?.reason || data?.error || ai.empty}
          </p>
        )
      )}
    </Card>
  );
}
