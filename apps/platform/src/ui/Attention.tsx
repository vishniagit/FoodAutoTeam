import type { ReactNode } from "react";
import { OctagonAlert, TriangleAlert } from "lucide-react";
import "./attention.css";

/**
 * V25: one look for «needs action» across «Мой день» and sections.
 * - `critical` (status token --danger): out of stock, overdue, a loss, urgent replenishment, failed sync;
 * - `serious` (status token --serious): a drop, stale stock data.
 * Colour is never the only cue: the mark always carries an icon and a word. Use it only for
 * things a person has to act on — growth, neutral states and «нет данных» stay uncoloured.
 */
export type AttentionLevel = "critical" | "serious";

export const attentionTone = {
  critical: "danger",
  serious: "serious",
} as const satisfies Record<AttentionLevel, string>;

export function AttentionMark({
  level = "critical",
  children,
  title,
}: {
  level?: AttentionLevel;
  children: ReactNode;
  title?: string;
}) {
  const Icon = level === "critical" ? OctagonAlert : TriangleAlert;
  return (
    <span className="attention-mark" data-attention={level} title={title}>
      <Icon size={14} aria-hidden="true" />
      <span className="attention-mark-text">{children}</span>
    </span>
  );
}

/** The status icon alone, for a list row whose leading icon column must stay aligned. */
export function AttentionIcon({ level = "critical" }: { level?: AttentionLevel }) {
  const Icon = level === "critical" ? OctagonAlert : TriangleAlert;
  return <Icon size={18} aria-hidden="true" className="attention-icon" data-attention={level} />;
}

/** Props for a row or tile that needs action: a thin status stripe on its start edge (with an `AttentionMark` inside). */
export function attentionProps(level?: AttentionLevel | null | false) {
  return level ? ({ "data-attention": level } as const) : {};
}

export function attentionTitle(attention: { text: string; threshold: string; actual: string }) {
  const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 6 });
  return `${attention.text}. Порог ${format.format(Number(attention.threshold))}. Фактически ${format.format(Number(attention.actual))}`;
}
