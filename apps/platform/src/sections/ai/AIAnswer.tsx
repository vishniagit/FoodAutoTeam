import { useQuery } from "@tanstack/react-query";
import { useRouter, useRouterState } from "@tanstack/react-router";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../ui/RequestState";
import { SidePanel } from "../../ui/SidePanel";
import Explanation from "./Explanation";
import { ai } from "./copy";

const PARAM = "ai_answer";

/**
 * A finished AI block explanation reopened from the job panel or the bell
 * (?ai_answer=<job id>), on whatever page the person is on.
 */
export default function AIAnswerHost() {
  const router = useRouter();
  const href = useRouterState({ select: (state) => state.location.href });
  const url = new URL(href, "https://platform.invalid");
  const id = url.searchParams.get(PARAM);
  const close = () => {
    url.searchParams.delete(PARAM);
    const search = url.searchParams.toString();
    router.history.replace(url.pathname + (search ? `?${search}` : "") + url.hash);
  };
  if (!id) return null;
  return <AIAnswer key={id} id={id} close={close} />;
}

export function AIAnswer({ id, close }: { id: string; close: () => void }) {
  const query = useQuery({
    queryKey: ["platform", "ai", "answer", id],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/ai/jobs/{job_id}", { signal, params: { path: { job_id: id } } })),
    refetchInterval: (state) =>
      state.state.data && ["queued", "running"].includes(state.state.data.status) ? 3000 : false,
  });
  const job = query.data;
  return (
    <SidePanel open close={close} title={ai.answer} description={ai.answerHint}>
      <div className="stack">
        <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
        {job && ["queued", "running"].includes(job.status) && <p className="muted">{ai.answerPending}</p>}
        {job?.status === "failed" && <p>{job.error || ai.answerFailed}</p>}
        {job?.status === "done" && job.result && <Explanation value={job.result as Record<string, unknown>} />}
      </div>
    </SidePanel>
  );
}
