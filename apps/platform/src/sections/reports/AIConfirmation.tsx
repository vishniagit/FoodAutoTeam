import type { ReactNode } from "react";
import type { components } from "../../api/schema";
import { Button } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { number } from "./model";
import { r } from "./copy";
export default function AIConfirmation({
  estimate,
  title,
  close,
  confirm,
  busy,
  error,
  help,
}: {
  estimate: components["schemas"]["AIEstimate"];
  title: string;
  close: () => void;
  confirm: () => void;
  busy: boolean;
  error?: string | null;
  help?: ReactNode;
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close();
      }}
      title={title}
      description={r.estimateHint}
    >
      <dl className="p89-ai-estimate">
        <dt>{r.estimatedRows}</dt>
        <dd>{estimate.rows}</dd>
        <dt>{r.estimatedBatches}</dt>
        <dd>{estimate.batches}</dd>
        <dt>{r.summaryEstimate}</dt>
        <dd>{number(estimate.estimated_cost)} ₽</dd>
        <dt>{r.budgetLeft}</dt>
        <dd>{number(estimate.budget_remaining)} ₽</dd>
      </dl>
      {estimate.reason && <p role="alert">{estimate.reason}</p>}
      {error && <p role="alert">{error}</p>}
      {help}
      <Button
        variant="primary"
        disabled={busy || !estimate.ready || !estimate.rows}
        onClick={confirm}
      >
        {title}
      </Button>
    </Dialog>
  );
}
