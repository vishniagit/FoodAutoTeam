import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { aiResponse, useAIJob } from "../ai-data/job";
export type Job = components["schemas"]["Job"];
export type Request = components["schemas"]["Request"];
export type BlockContext = components["schemas"]["Context"];
export function useDraft() {
  const job = useAIJob<Job>(
    (data) => data.status,
    (data) => data.error,
  );
  const run = (task: Request["task_code"], subject: string) =>
    job.run(
      (signal) =>
        aiResponse(
          api.POST("/v3/ai/jobs", {
            signal,
            body: {
              task_code: task,
              subject_id: subject,
              idempotency_key: crypto.randomUUID(),
            },
          }),
        ),
      (data, signal) =>
        aiResponse(
          api.GET("/v3/ai/jobs/{job_id}", {
            signal,
            params: { path: { job_id: data.id } },
          }),
        ),
    );
  return { ...job, request: run };
}
