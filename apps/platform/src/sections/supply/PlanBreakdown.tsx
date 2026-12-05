import { DateValue, Value, record, rows, text } from "../../ui/Operations";
import { f1 as t } from "./f1-copy";
export default function PlanBreakdown({ value }: { value: unknown }) {
  const p = record(value),
    own = record(p.own),
    rounding = record(p.rounding);
  return (
    <details className="f1-breakdown">
      <summary>{t.details}</summary>
      <dl>
        {[
          [t.own, own.physical],
          [t.free, own.free],
          [t.usableUntilArrival, p.available_for_horizon],
          [t.reserved, own.reserved_shipments],
          [t.incoming, p.incoming],
          [t.overdue, p.overdue],
          [t.expiring, p.expiring_before_arrival],
          [t.gross, p.gross_need],
          [t.net, p.net_need],
          [t.pending, p.pending_units],
        ].map(([label, value]) => (
          <div key={String(label)}>
            <dt>{String(label)}</dt>
            <dd>
              <Value value={value} />
            </dd>
          </div>
        ))}
        <dt>{t.orderBy}</dt>
        <dd>
          <DateValue value={p.order_by} />
        </dd>
        <dt>{t.firstGap}</dt>
        <dd>
          <DateValue value={p.first_gap_on} />
        </dd>
        <dt>{t.rounding}</dt>
        <dd>
          {text(rounding.moq)} / {text(rounding.pack_size)} /{" "}
          {text(rounding.rounded_quantity)}
        </dd>
      </dl>
      <h4>{t.demand}</h4>
      {rows(p.channels).map((c) => (
        <p key={text(c.key)}>
          {text(c.provider)} {text(c.account, "")} · {t.channelStock}:{" "}
          <Value value={c.stock} /> · {t.inbound}: <Value value={c.inbound} /> ·{" "}
          {t.daily}: <Value value={c.daily} /> · {t.days}:{" "}
          {text(c.in_stock_days, t.noHistory)}
        </p>
      ))}
      {Array.isArray(p.blockers) && p.blockers.length > 0 && (
        <>
          <h4>{t.blockers}</h4>
          <ul>
            {p.blockers.map((b, i) => (
              <li key={i}>{text(b)}</li>
            ))}
          </ul>
        </>
      )}
      {Array.isArray(p.warnings) && p.warnings.length > 0 && (
        <>
          <h4>{t.warnings}</h4>
          <ul>
            {p.warnings.map((w, i) => (
              <li key={i}>{text(w)}</li>
            ))}
          </ul>
        </>
      )}
    </details>
  );
}
