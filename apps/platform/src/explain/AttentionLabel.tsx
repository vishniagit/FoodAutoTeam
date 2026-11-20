import { AttentionIcon, AttentionMark, attentionTitle } from "../ui/Attention";
import { explainCopy } from "./copy";
import type { Attention } from "./model";

export function AttentionLabel({ signal, compact }: { signal?: Attention | null; compact?: boolean }) {
  if (!signal) return null;
  const title = attentionTitle(signal);
  return compact
    ? <span className="inline-attention" data-attention={signal.level} role="img" aria-label={title} title={title}>
        <AttentionIcon level={signal.level} />
      </span>
    : <AttentionMark level={signal.level} title={title}>{explainCopy[signal.level]}</AttentionMark>;
}
