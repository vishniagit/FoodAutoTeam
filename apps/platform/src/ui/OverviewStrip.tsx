import type { ReactNode } from "react";

/** Values share the same scope. Optional notes describe partial lists or periods. */
export type OverviewMetric = {
  label: string;
  value: ReactNode;
  note?: string;
  attention?: boolean;
};

export function OverviewStrip({ label, metrics }: { label: string; metrics: OverviewMetric[] }) {
  if (!metrics.length) return null;
  return (
    <dl className="st-overview" aria-label={label} data-columns={metrics.length}>
      {metrics.map((metric) => (
        <div key={metric.label} data-attention={metric.attention || undefined}>
          <dt>{metric.label}</dt>
          <dd>{metric.value ?? "—"}</dd>
          {metric.note && <dd className="st-scope">{metric.note}</dd>}
        </div>
      ))}
    </dl>
  );
}
