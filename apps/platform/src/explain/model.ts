import type { components } from "../api/schema";

export type ExplainRequest = components["schemas"]["DrillExplainRequest"];
export type Explanation = components["schemas"]["ExplainResponse"];
export type Attention = components["schemas"]["AttentionSignal"];
export type Period = ExplainRequest["period"];
export type Path = NonNullable<ExplainRequest["path"]>;

export function monthPeriod(month: string): Period {
  const [year, number] = month.split("-").map(Number);
  const last = new Date(Date.UTC(year, number, 0)).getUTCDate();
  return { since: month + "-01", until: month + "-" + last };
}

export function fixedPeriod({ since, until }: Period): Period {
  return { since, until };
}

export function step(path: Path, dimension: string, key: string | null): Path {
  return [...path, { dimension, key }];
}

export function back(path: Path, depth = path.length - 1): Path {
  return path.slice(0, Math.max(0, depth));
}

export function visibleFormula(explanation: Explanation) {
  return explanation.hidden ? [] : explanation.formula ?? [];
}

export function attentionOf(value: unknown): Attention | undefined {
  if (!value || typeof value !== "object") return;
  const item = value as Partial<Attention>;
  if ((item.level === "critical" || item.level === "serious") && typeof item.text === "string") {
    return item as Attention;
  }
}
