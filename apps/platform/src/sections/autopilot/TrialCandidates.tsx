import { useId, useLayoutEffect, useRef, useState } from "react";
import type { components } from "../../api/schema";
import { money } from "../../lib/format";
import { record } from "../../ui/Operations";
import { Badge, Button } from "../../ui/primitives";
import { rateSource, ratesCopy } from "../sales/economics-model";
import { oneDecimal } from "../sales/PriceRules";
import { t } from "./copy";
import { displayReason } from "./model";
import { MinusPreview } from "../ads-search/MinusPreview";
import { bidCopy } from "../ads-search/copy";

type Candidate = components["schemas"]["Candidate"];
type Field = keyof typeof t.fields;

const fields = Object.keys(t.fields) as Field[];
const moneyFields = new Set<Field>(["price", "seller_price", "buyer_price", "action_price", "bid"]);
const percentFields = new Set<Field>(["discount", "margin_pct"]);
const longFields = new Set<Field>(["message", "text", "description"]);

function formatField(field: Field, value: unknown) {
  if (value == null || value === "") return t.noValue;
  if (moneyFields.has(field)) return money(Number(value));
  if (percentFields.has(field)) return `${oneDecimal(String(value))}\u00a0%`;
  if (field === "joined") return value ? t.joined : t.notJoined;
  if (field === "status") return value === 9 ? bidCopy.active : value === 11 ? bidCopy.paused : t.noValue;
  return typeof value === "string" || typeof value === "number" ? String(value) : t.noValue;
}

function FullText({ value }: { value: string }) {
  const id = useId();
  const content = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [truncated, setTruncated] = useState(false);

  useLayoutEffect(() => {
    const element = content.current;
    if (!element || expanded) return;
    const measure = () => setTruncated(element.scrollHeight > element.clientHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [expanded, value]);

  return <>
    <div id={id} ref={content} className="autopilot-trial-text" data-expanded={expanded}>{value}</div>
    {truncated && <Button size="compact" variant="ghost" aria-controls={id} aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>{expanded ? t.showLess : t.showFull}</Button>}
  </>;
}

export function TrialDiff({ item }: { item: Pick<Candidate, "kind" | "before" | "after"> }) {
  const before = record(item.before);
  const after = record(item.after);
  if (item.kind === "ads_minus") {
    const phrases = (value: unknown) => Array.isArray(value) ? value.filter((term): term is string => typeof term === "string") : [];
    return <MinusPreview before={phrases(before.norm_queries)} after={phrases(after.norm_queries)} />;
  }
  const shown = fields.filter((field) => Object.hasOwn(before, field) || Object.hasOwn(after, field));
  if (!shown.length) return null;

  return <table className="autopilot-trial-diff">
    <thead><tr><th scope="col">{t.field}</th><th scope="col">{t.before}</th><th scope="col">{t.after}</th></tr></thead>
    <tbody>{shown.map((field) => {
      const old = formatField(field, before[field]);
      const next = formatField(field, after[field]);
      return <tr key={field} className={moneyFields.has(field) || percentFields.has(field) ? "numeric" : undefined}>
        <th scope="row">{t.fields[field]}</th>
        <td>{longFields.has(field) && old !== t.noValue ? <FullText value={old} /> : old}</td>
        <td data-changed={(next !== t.noValue && next !== old) || undefined}>
          {longFields.has(field) && next !== t.noValue ? <FullText value={next} /> : next}
        </td>
      </tr>;
    })}</tbody>
  </table>;
}

export function TrialCandidates({ items }: { items: Candidate[] }) {
  const ready = items.filter((item) => item.eligible);
  const excluded = items.filter((item) => !item.eligible);

  return <div className="autopilot-trial-candidates">
    {ready.map((item) => (
      <section className="autopilot-candidate" key={item.key}>
        <h4 className="autopilot-subject" title={item.title}>{item.title}</h4>
        <div className="autopilot-candidate-status">
          <Badge tone={item.requires_manual_handling ? "warning" : "success"}>
            {item.requires_manual_handling ? t.manualHandling : t.eligible}
          </Badge>
          {item.explanation && <p>{item.explanation}</p>}
          {item.economics_source && <p>{rateSource(item.economics_source)}</p>}
          {item.price_source === "max_action_price" && <p>{ratesCopy.maximum}</p>}
        </div>
        <TrialDiff item={item} />
      </section>
    ))}
    {excluded.length > 0 && <details className="autopilot-trial-excluded">
      <summary>{t.excluded(excluded.length)}</summary>
      {excluded.map((item) => (
        <section className="autopilot-candidate" key={item.key}>
          <h4 className="autopilot-subject" title={item.title}>{item.title}</h4>
          <p className="autopilot-candidate-status">{displayReason(item.reason)}</p>
          {item.economics_source && <p>{rateSource(item.economics_source)}</p>}
        </section>
      ))}
    </details>}
  </div>;
}
