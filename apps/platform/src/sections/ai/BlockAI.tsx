import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { SidePanel } from "../../ui/SidePanel";
import { Button, Input } from "../../ui/primitives";
import BlockMenuTask from "../../ui/BlockMenuTask";
import { AIState, aiResponse } from "../ai-data/job";
import { useAIJob } from "../ai-data/job";
import type { Job, BlockContext } from "./draft";
import Explanation from "./Explanation";
import { ai } from "./copy";
import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
export default function BlockAI({
  context,
  me,
  href,
  close,
}: {
  context: BlockContext;
  me: Me;
  href: string;
  close: () => void;
}) {
  const job = useAIJob<Job>(
    (v) => v.status,
    (v) => v.error,
  );
  const availability = useAIAvailability("block_explain", ai.ask);
  const [question, setQuestion] = useState("");
  const [task, setTask] = useState<string>();
  const request = () =>
    job.run(
      async (signal) => {
        const saved = await aiResponse(
          api.POST("/v3/ai/block-context", {
            signal,
            body: { ...context, question: question || undefined },
          }),
        );
        return aiResponse(
          api.POST("/v3/ai/jobs", {
            signal,
            body: {
              task_code: "block_explain",
              subject_id: saved.id,
              idempotency_key: crypto.randomUUID(),
            },
          }),
        );
      },
      (data, signal) =>
        aiResponse(
          api.GET("/v3/ai/jobs/{job_id}", {
            signal,
            params: { path: { job_id: data.id } },
          }),
        ),
    );
  // A panel opening is one explicit user request; later questions use the button.
  const initialRequest = useRef(request);
  const started = useRef(false);
  useEffect(() => {
    if (!availability.available || started.current) return;
    const timer = setTimeout(() => {
      started.current = true;
      void initialRequest.current();
    }, 0);
    return () => clearTimeout(timer);
  }, [availability.available]);
  return (
    <>
      <SidePanel open close={close} title={ai.ask} description={context.title}>
        <div className="stack">
          <AIAvailabilityNotice availability={availability} />
          <AIState {...job} retry={availability.available ? job.retry : undefined} me={me} />
          {job.data?.status === "done" && job.data.result && (
            <Explanation
              value={job.data.result}
              create={
                me.permissions.includes("tasks.write") ? setTask : undefined
              }
            />
          )}
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (availability.available && !job.busy && question.trim()) void request();
            }}
          >
            <Input
              label={ai.question}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={500}
            />
            <Button type="submit" busy={job.busy} disabled={job.busy || !question.trim() || !availability.available}>
              {ai.clarify}
            </Button>
          </form>
        </div>
      </SidePanel>
      {task && (
        <BlockMenuTask
          title={task}
          href={href}
          close={() => setTask(undefined)}
        />
      )}
    </>
  );
}
