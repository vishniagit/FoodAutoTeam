import { Check } from "lucide-react";
import { f } from "./copy";

/** Display progress only; sending/reviewing stays in the existing guarded actions. */
export function FeedbackWorkflow({ selected, missing }: { selected: number; missing: number }) {
  const current = selected === 0 ? 0 : missing > 0 ? 1 : 2;
  const steps = [f.selectStep, f.prepareStep, f.reviewStep];
  return (
    <section className="p11-batch-guide" aria-label="Подготовка пакета ответов">
      <ol className="p11-workflow">
        {steps.map((label, index) => (
          <li key={label} data-state={index < current ? "complete" : index === current ? "current" : "pending"}
            aria-current={index === current ? "step" : undefined}>
            <span className="p11-step-marker" aria-hidden="true">
              {index < current ? <Check size={16} /> : index + 1}
            </span>
            <span>{label.replace(/^\d+\.\s*/, "")}</span>
          </li>
        ))}
      </ol>
      <p className="muted p11-batch-limit">{f.batchLimit}</p>
      <details className="p11-batch-rules">
        <summary>{f.wbHelp}</summary>
        <p className="muted">{f.wbRules} <a className="p11-help-link" href="/help?section=feedback#feedback-feed">{f.wbHelp}</a></p>
      </details>
    </section>
  );
}
