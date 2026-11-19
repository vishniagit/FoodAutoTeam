import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp2 as t } from "../../i18n/pp2";
import type { Me } from "../../shell/model";
import { result } from "./request";
import { root } from "./supplier-offer-model";

export const canManageOffers = (me: Me) => me.permissions.includes("supplier_research.manage");
export const canReviewOfferFinance = (me: Me) => ["supplier_research.finance", "finance.read"].every((right) => me.permissions.includes(right));

export function MutationIssue({ error }: { error: Error | null }) {
  return error ? <p className="field-error" role="alert">{error.message}</p> : null;
}

export function useOfferJob(jobId: string | null) {
  return useQuery({
    queryKey: ["supplier-offer-job", jobId],
    enabled: Boolean(jobId),
    retry: false,
    queryFn: () => result(api.GET(`${root}/offer-ai-jobs/{identity}`, { params: { path: { identity: jobId! } } })),
    refetchInterval: ({ state }) => state.data?.status === "queued" || state.data?.status === "running" ? 1500 : false,
  });
}

export function JobStatus({ job }: { job: ReturnType<typeof useOfferJob> }) {
  if (job.error || job.data?.status === "failed" || job.data?.status === "cancelled") {
    return <p role="status" className="muted">{job.data?.error || t.aiUnavailable}</p>;
  }
  return job.data?.status === "queued" || job.data?.status === "running"
    ? <p role="status" className="muted">{t.aiPending}</p> : null;
}

