import { useState, type ReactNode } from "react";
import { AttentionMark } from "../ui/Attention";
import { Badge } from "../ui/primitives";
import { explainCopy as t } from "./copy";
import type { Attention } from "./model";

export function AttentionFilter({
  count, only, onChange,
}: { count?: number; only: boolean; onChange: (value: boolean) => void }) {
  if (!count && !only) return null;
  return (
    <div className="explain-attention-controls">
      {count !== undefined && <Badge tone="warning">{t.count(count)}</Badge>}
      <label><input type="checkbox" checked={only} onChange={(event) => onChange(event.target.checked)} />{t.only}</label>
      <span className="explain-attention-legend">
        {t.legend}
        <AttentionMark level="serious">{t.serious}</AttentionMark>
        <AttentionMark level="critical">{t.critical}</AttentionMark>
      </span>
    </div>
  );
}

export function useAttentionFilter<Row>(rows: Row[], marked: (row: Row) => boolean) {
  const [only, onChange] = useState(false);
  const attentionRows = rows.filter(marked);
  return { rows: only ? attentionRows : rows, controls: { count: attentionRows.length, only, onChange } };
}

export function hasAttention(cells: Record<string, { attention?: Attention | null }>) {
  return Object.values(cells).some((cell) => !!cell.attention);
}

export function AttentionTable<Row>({
  rows, marked, children,
}: { rows: Row[]; marked: (row: Row) => boolean; children: (visible: Row[]) => ReactNode }) {
  const filtered = useAttentionFilter(rows, marked);
  return <>
    <AttentionFilter {...filtered.controls} />
    {children(filtered.rows)}
  </>;
}
