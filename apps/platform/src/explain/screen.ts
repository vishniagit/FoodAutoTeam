import { attentionTitle } from "../ui/Attention";
import { explainCopy } from "./copy";
import { attentionOf, type Period } from "./model";

export function snapshotPeriod(value?: unknown): Period {
  const day = typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value)
    ? value.slice(0, 10)
    : new Date().toISOString().slice(0, 10);
  return { since: day, until: day };
}

export function kpiAttention(value: unknown) {
  const warning = attentionOf(value);
  return warning && { level: warning.level, label: explainCopy[warning.level], title: attentionTitle(warning) };
}
