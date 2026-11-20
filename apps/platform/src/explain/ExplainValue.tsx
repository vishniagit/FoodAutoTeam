import type { ReactNode } from "react";
import { AttentionMark, attentionTitle } from "../ui/Attention";
import { explainCopy as t } from "./copy";
import { useExplain } from "./context";
import type { Attention, ExplainRequest } from "./model";

export function ExplainValue({
  request,
  attention,
  children,
  label,
}: {
  request?: ExplainRequest;
  attention?: Attention | null;
  children: ReactNode;
  label?: string;
}) {
  const show = useExplain();
  const value = request && show ? (
    <button
      type="button"
      className="explain-value"
      aria-haspopup="dialog"
      aria-label={label ? `${t.why} · ${label}` : undefined}
      title={t.why}
      onClick={() => show(request)}
    >
      {children}
    </button>
  ) : children;
  if (!attention) return value;
  return (
    <span className="explain-marked" data-attention={attention.level}>
      {value}
      <AttentionMark level={attention.level} title={attentionTitle(attention)}>
        {t[attention.level]}
      </AttentionMark>
    </span>
  );
}
