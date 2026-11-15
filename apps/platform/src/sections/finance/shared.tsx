import { AnimatedNumber } from "../../ui/AnimatedNumber";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { Badge, Button, EmptyState, Skeleton } from "../../ui/primitives";
import { date, money, formatPct } from "../../lib/format";
import { f } from "./copy";
import { errorMessage, list, number, record, text, type Data } from "./model";
import { TableCards } from "../../ui/TableCards";
import { usePhoneLayout } from "../../ui/usePhoneLayout";

export const financeKey = ["platform", "finance"] as const;
export function useWrite<T, V>(
  fn: (value: V) => Promise<T>,
  done?: (data: T) => void,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (data) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: financeKey }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      toast.success(f.saved);
      done?.(data);
    },
  });
}
export function State({
  query,
}: {
  query: { isPending: boolean; error: unknown; refetch: () => unknown };
}) {
  return query.isPending ? (
    <Skeleton rows={5} />
  ) : query.error ? (
    <EmptyState
      title={f.failed}
      reason={errorMessage(query.error)}
      action={<Button onClick={() => void query.refetch()}>{f.refresh}</Button>}
    />
  ) : null;
}
export function Failure({ error }: { error: unknown }) {
  return error ? (
    <p className="p6-error" role="alert">
      {errorMessage(error)}
    </p>
  ) : null;
}
export function Value({
  value,
  reason,
  percent = false,
}: {
  value: unknown;
  reason?: string;
  percent?: boolean;
}) {
  const n = number(value);
  return (
    <span
      className={n === null ? "muted" : "money"}
      title={
        n === null ? `${f.missing}: ${reason || f.missingReason}` : undefined
      }
    >
      {n === null
        ? f.unknown
        : <AnimatedNumber scope="kpi" value={n} format={v => percent ? formatPct(v) : money(v)}/>}
    </span>
  );
}
export function NoData({ reason = f.emptyReason }: { reason?: string }) {
  return <EmptyState title={f.empty} reason={reason} />;
}
export function Table({
  caption,
  headings,
  children,
}: {
  caption: string;
  headings: string[];
  children: ReactNode;
}) {
  const phone = usePhoneLayout();
  if (phone) return <TableCards caption={caption} headings={headings}>{children}</TableCards>;
  return (
    <div className="table-scroll p6-table" tabIndex={0} aria-label={caption}>
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {headings.map((h, i) => (
              <th key={`${i}:${h}`} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
function Decision({ value }: { value: unknown }) {
  const v = record(value);
  return (
    <span>
      {f.modes[text(v.mode) as keyof typeof f.modes] || ""}{" "}
      {v.amount != null && <Value value={v.amount} />} {text(v.source_note, "")}
    </span>
  );
}
export function History({ items, code }: { items: Data[]; code?: string }) {
  const rows = items
    .map((item): Data & { entries: Data[] } => ({
      ...item,
      entries: list(item.changes),
    }))
    .filter((item) => !code || item.entries.some((e) => e.code === code));
  if (!rows.length) return <NoData reason={f.noHistory} />;
  return (
    <div className="stack">
      {rows.map((item, i) => (
        <article className="p6-history" key={text(item.id, String(i))}>
          <strong>
            {f.version} {text(item.version)}
          </strong>
          <p className="small muted">
            {item.created_at ? date(text(item.created_at)) : f.unknown}
          </p>
          {item.entries
            .filter((e) => !code || e.code === code)
            .map((e, j) => (
              <div key={j}>
                <strong>{text(e.label, text(e.code))}</strong>
                <p>
                  {f.before}: <Decision value={e.before} />
                </p>
                <p>
                  {f.after}: <Decision value={e.after} />
                </p>
              </div>
            ))}
          {item.snapshot !== undefined && (
            <p>
              {text(record(item.snapshot).category)} ·{" "}
              <Value value={record(item.snapshot).amount} /> ·{" "}
              {text(record(item.snapshot).note, "")}
            </p>
          )}
          {item.summary !== undefined && (
            <p>
              {f.operations}:{" "}
              {text(
                record(item.summary).rows,
                text(record(item.summary).total),
              )}{" "}
              · {f.applied}: {text(item.applied_rows)}
            </p>
          )}
          {item.action !== undefined && <Badge>{f.loads}</Badge>}
        </article>
      ))}
    </div>
  );
}
