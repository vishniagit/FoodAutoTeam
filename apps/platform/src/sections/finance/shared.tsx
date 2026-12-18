import { useMoneyFormat, useDisplaySettings } from "../settings/display-model";
import { TableRows } from "../../ui/TableRows";
import { AnimatedNumber } from "../../ui/AnimatedNumber";
import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { ReactNode } from "react";
import { toast } from "sonner";
import { Badge, EmptyState } from "../../ui/primitives";
import { date, formatPct } from "../../lib/format";
import { f } from "./copy";
import { errorMessage, list, number, record, response, text, type Data } from "./model";
import { QueryState, type RequestQuery } from "../../ui/RequestState";

export function useRoundedRubles() {
  return useDisplaySettings()["display.money"] === "До рубля";
}

export const financeKey = ["platform", "finance"] as const;
export const financeDictionary = queryOptions({
  queryKey: [...financeKey, "dictionary"],
  queryFn: () => response(api.GET("/v3/finance/dictionary")),
});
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
  query: RequestQuery;
}) {
  return <QueryState query={query} />;
}
export function Failure({ error }: { error: unknown }) {
  const message = error ? errorMessage(error) : "";
  return message ? (
    <p className="p6-error" role="alert">
      {message}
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
  const money = useMoneyFormat();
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
export function Table({ tableId, caption, headings, children, defaultVisible, columnIds, wide, scrollOnPhone }: { tableId: string; caption: string; headings: string[]; children: ReactNode; defaultVisible?: number[]; columnIds?: string[]; wide?: boolean; scrollOnPhone?: boolean }) {
  return <TableRows tableId={tableId} caption={caption} headings={headings} defaultVisible={defaultVisible} columnIds={columnIds} wide={wide} scrollOnPhone={scrollOnPhone}>{children}</TableRows>;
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
