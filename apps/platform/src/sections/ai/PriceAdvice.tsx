import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card } from "../../ui/primitives";
import { Failure, text } from "../../ui/Operations";
import { money } from "../../lib/format";
import { useExperience } from "../../experience/context";
import { AIState, aiResponse } from "../ai-data/job";
import { useDraft } from "./draft";
import { strings } from "./Explanation";
import { ai } from "./copy";
import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
export default function PriceAdvice({
  sku,
  me: supplied,
}: {
  sku: string;
  me?: Me;
}) {
  const experience = useExperience();
  const me = supplied ?? experience?.me;
  const job = useDraft();
  const canRequest = !!me?.permissions.includes("catalog.write") && me.permissions.includes("finance.read");
  const availability = useAIAvailability("price_advice", ai.price, canRequest);
  const apply = useMutation({
    mutationFn: () =>
      aiResponse(
        api.POST("/v3/ai/jobs/{job_id}/apply-price", {
          params: { path: { job_id: job.data!.id } },
          body: { confirmed: true },
        }),
      ),
  });
  if (!me || !canRequest) return null;
  const value = job.data?.status === "done" ? job.data.result : null;
  return (
    <Card title={ai.price}>
      <Button
        busy={job.busy}
        disabled={job.busy || !availability.available}
        onClick={() => {
          apply.reset();
          void job.request("price_advice", sku);
        }}
      >
        {ai.calculatePrice}
      </Button>
      <AIAvailabilityNotice availability={availability} />
      <p className="muted">{ai.calculatePriceHint}</p>
      <AIState {...job} retry={availability.available ? job.retry : undefined} me={me} />
      {value && (
        <div className="stack">
          <p>
            {ai.actions[text(value.action)]} ·{" "}
            {text(value.provider).toUpperCase()} · {money(Number(value.price))}
          </p>
          <p>{text(value.why)}</p>
          <p>{text(value.expected_effect)}</p>
          <ul>
            {strings(value.risks).map((v, i) => (
              <li key={i}>{v}</li>
            ))}
          </ul>
          <p className="muted">{ai.priceHint}</p>
          {value.action !== "keep" && (
            <Button
              disabled={apply.isPending || !!apply.data}
              onClick={() => apply.mutate()}
            >
              {ai.apply}
            </Button>
          )}
        </div>
      )}
      {apply.data && <p role="status">{ai.applied}</p>}
      <Failure error={apply.error} />
    </Card>
  );
}
