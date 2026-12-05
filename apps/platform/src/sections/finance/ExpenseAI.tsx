import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { u22 } from "../../i18n/u22";
import { useEffect, useRef } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { Button } from "../../ui/primitives";
import { a9 as t } from "../../i18n/a9";
import { aiResponse, AIState, useAIJob } from "../ai-data/job";
type Job = components["schemas"]["AIClassifyJob"];
export default function ExpenseAI({
  month,
  me,
  ready,
}: {
  month: string;
  me: Me;
  ready: () => void;
}) {
  const availability = useAIAvailability("expense_classify", t.classify);
  const job = useAIJob<Job>(
    (value) => value.status,
    (value) => value.error,
  );
  const completed = useRef<string | null>(null);
  useEffect(() => {
    if (job.data?.status === "done" && completed.current !== job.data.id) {
      completed.current = job.data.id;
      ready();
    }
  }, [job.data, ready]);
  return (
    <div className="stack">
      <Button
        busy={job.busy}
        disabled={job.busy || !availability.available}
        onClick={() =>
          void job.run(
            (signal) =>
              aiResponse(
                api.POST("/v3/expenses/ai-classify", {
                  body: { period: month, request_key: crypto.randomUUID() },
                  signal,
                }),
              ),
            (data, signal) =>
              aiResponse(
                api.GET("/v3/expenses/ai-classify/{job_id}", {
                  params: { path: { job_id: data.id } },
                  signal,
                }),
              ),
          )
        }
      >
        {t.classify}
      </Button>
      <AIAvailabilityNotice availability={availability} />
      <AIState {...job} retry={availability.available ? job.retry : undefined} me={me} expected={u22.ai.typicalLong} />
      {job.data?.status === "done" && (
        <p role="status">
          {t.ready} · {job.data.proposals}
        </p>
      )}
    </div>
  );
}
