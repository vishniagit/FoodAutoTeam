import { useState, type ReactNode } from "react";
import { Input, Button } from "../../ui/primitives";
import { api } from "../../api/client";
import { response, record, text, list, type Data } from "./model";
import { a } from "./advanced-copy";
import { Table, Value } from "./shared";
import { date } from "../../lib/format";
export const advancedRoot = "/v3/finance/advanced" as const;
export const today = () => new Date().toISOString().slice(0, 10);
export const key = (...parts: unknown[]) => [
  "platform",
  "finance",
  "advanced",
  ...parts,
];
export const writeAllowed = (me: { permissions: string[] }) =>
  me.permissions.includes("finance.write");
export const stateName = (state: unknown) =>
  a.states[text(state, "")] || text(state);
export function NativeSelect({
  label,
  value,
  onChange,
  options,
  required = false,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  required?: boolean;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <select
        aria-label={label}
        value={value}
        required={required}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}
export const entries = (values: Record<string, string>) =>
  Object.entries(values).map(([value, label]) => ({ value, label }));
export function Note({
  value,
  onChange,
  label = a.note,
}: {
  value: string;
  onChange: (v: string) => void;
  label?: string;
}) {
  return (
    <Input
      label={label}
      value={value}
      required
      minLength={3}
      maxLength={1000}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
export function Grid({ children }: { children: ReactNode }) {
  return <div className="p21-grid">{children}</div>;
}
export function Rows({
  rows,
  columns,
  caption,
}: {
  rows: Data[];
  columns: string[];
  caption: string;
}) {
  const moneyKeys = new Set([
    "amount",
    "revenue",
    "payout",
    "deductions",
    "cost",
    "total_cost",
    "unit_cost",
    "paid",
    "remaining",
    "balance",
    "net_cashflow",
  ]);
  return (
    <Table
      caption={caption}
      headings={columns.map(
        (c) =>
          a.headings[c as keyof typeof a.headings] ||
          {
            total_cost: a.lotCost,
            unit_cost: a.unitCost,
            paid: a.paid,
            remaining: a.remaining,
            status: a.status,
            balance: a.balance,
            net_cashflow: a.netCashflow,
            category: a.category,
            direction: a.direction,
          }[c] ||
          c,
      )}
    >
      {rows.map((r, i) => (
        <tr key={text(r.id, String(i)) + ":" + i}>
          {columns.map((c) => (
            <td key={c}>
              {moneyKeys.has(c) ? (
                <Value value={r[c]} />
              ) : c === "status" ? (
                stateName(r[c])
              ) : ["day", "since", "until"].includes(c) && r[c] ? (
                date(text(r[c]))
              ) : (
                text(r[c])
              )}
            </td>
          ))}
        </tr>
      ))}
    </Table>
  );
}
export function Results({ data }: { data: Data }) {
  const result = record(data.result);
  return (
    <div className="stack" aria-label={a.result}>
      {list(result.breakdown).map((row, i) => (
        <p key={i}>
          {text(row.label)}: <Value value={row.amount} />
        </p>
      ))}
      <dl className="p21-results">
        {Object.entries(result)
          .filter(([k]) => k in a.resultLabels)
          .map(([k, v]) => (
            <div key={k}>
              <dt>{a.resultLabels[k]}</dt>
              <dd>
                {v === null ? (
                  a.unknown
                ) : typeof v === "boolean" ? (
                  v ? (
                    a.current
                  ) : (
                    a.changed
                  )
                ) : a.resultLabels[k].includes("₽") ? (
                  <Value value={v} />
                ) : (
                  text(v)
                )}
              </dd>
            </div>
          ))}
      </dl>
      {Array.isArray(result.daily) && (
        <Rows
          rows={list(result.daily).map((r) => ({
            ...r,
            direction: r.direction === "in" ? a.cashIn : a.cashOut,
            category:
              a.cashCategories[
                text(r.category) as keyof typeof a.cashCategories
              ] || text(r.category),
          }))}
          columns={["day", "direction", "category", "amount", "balance"]}
          caption={a.schedule}
        />
      )}
      {Array.isArray(result.groups) && (
        <Rows
          rows={list(result.groups).map((r) => ({
            ...r,
            category:
              a.cashCategories[
                text(r.category) as keyof typeof a.cashCategories
              ] || text(r.category),
          }))}
          columns={["category", "net_cashflow"]}
          caption={a.article}
        />
      )}
      {Array.isArray(result.reasons) &&
        result.reasons.map((r, i) => (
          <p className="muted" key={i}>
            {text(r)}
          </p>
        ))}
    </div>
  );
}
export function useAttempt() {
  const [attempt, setAttempt] = useState<{
    fingerprint: string;
    key: string;
  } | null>(null);
  return (body: unknown) => {
    const fingerprint = JSON.stringify(body);
    if (attempt?.fingerprint === fingerprint) return attempt.key;
    const value = crypto.randomUUID();
    setAttempt({ fingerprint, key: value });
    return value;
  };
}
export async function download(body: {
  month: string;
  provider: "wb" | "ozon";
  kind: "fees" | "products" | "reports" | "operations";
  q: string;
  category: string;
  report?: string | null;
  account_id?: string | null;
}) {
  const blob = await response(
    api.POST("/v3/finance/advanced/export", { body, parseAs: "blob" }),
  );
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `finance-${body.provider}-${body.month}-${body.kind}.xlsx`;
  link.click();
  URL.revokeObjectURL(url);
}
export function Pager({
  offset,
  more,
  onChange,
}: {
  offset: number;
  more: boolean;
  onChange: (n: number) => void;
}) {
  return (
    <div className="toolbar">
      <Button
        disabled={!offset}
        onClick={() => onChange(Math.max(0, offset - 25))}
      >
        {a.back}
      </Button>
      <Button disabled={!more} onClick={() => onChange(offset + 25)}>
        {a.more}
      </Button>
    </div>
  );
}
