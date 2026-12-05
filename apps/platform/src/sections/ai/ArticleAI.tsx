import { u22 } from "../../i18n/u22";
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useExperience } from "../../experience/context";
import { Button } from "../../ui/primitives";
import { AIState } from "../ai-data/job";
import { useDraft } from "./draft";
import { ai } from "./copy";
import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
export default function ArticleAI() {
  const experience = useExperience();
  const job = useDraft();
  const availability = useAIAvailability("article_suggest", ai.article, !!experience);
  const client = useQueryClient();
  const completed = useRef<string>("");
  useEffect(() => {
    if (job.data?.status === "done" && completed.current !== job.data.id) {
      completed.current = job.data.id;
      void client.invalidateQueries({ queryKey: ["platform", "finance"] });
    }
  }, [job.data, client]);
  if (!experience) return null;
  return (
    <div className="stack">
      <Button
        busy={job.busy}
        disabled={job.busy || !availability.available}
        onClick={() => void job.request("article_suggest", "*")}
      >
        {ai.article}
      </Button>
      <AIAvailabilityNotice availability={availability} />
      <AIState {...job} retry={availability.available ? job.retry : undefined} me={experience.me} expected={u22.ai.typicalLong} />
      {job.data?.status === "done" && <p role="status">{ai.articleReady}</p>}
    </div>
  );
}
