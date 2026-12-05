import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { Badge, Button, Card, MarketplaceTag } from "../../ui/primitives";
import { DateValue, Missing, Table } from "../../ui/Operations";
import { bidCopy } from "../ads-search/copy";
import { record } from "../../ui/Operations";
import { t } from "./copy";
import { type Provider, type Rule } from "./model";

const percent = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const rate = (value: string | number) => `${percent.format(Number(value))} %`;

function ruleCondition(rule: Rule) {
  const settings = rule.settings;
  const margin = settings.min_margin_pct;
  if (rule.kind === "price" && settings.price_mode !== "buyer_discount") {
    return typeof margin === "number" || typeof margin === "string" ? t.rulePrice(rate(margin)) : t.condition;
  }
  if (rule.kind === "promo" && (typeof margin === "string" || typeof margin === "number")) {
    return t.promoMargin(rate(margin));
  }
  if (rule.kind === "reply" && Array.isArray(settings.reply_triggers) && settings.reply_triggers.length) return t.replyCondition;
  if (rule.kind === "ads_bid") {
    const config = record(settings.ads_bid);
    const strategy = bidCopy.strategies[config.strategy as keyof typeof bidCopy.strategies];
    return `${strategy ? `${strategy} · ` : ""}${t.bidPeriod(Number(config.window_days ?? 7))}`;
  }
  return rule.condition;
}

function priceLimit(rule: Rule) {
  const limit = rule.settings.max_step_pct;
  return limit == null || limit === "" || !Number.isFinite(Number(limit))
    ? t.noStepLimit : t.stepLimit(rate(Number(limit)));
}

export function RuleList({ items, trial, edit, editBids }: {
  items: Rule[];
  trial: (rule: Rule) => void;
  edit?: (rule: Rule) => void;
  editBids?: boolean;
}) {
  function actions(rule: Rule, compact = false) {
    const disabled = !Object.hasOwn(t.ruleKinds, rule.kind);
    const runTrial = <Button size="compact" disabled={disabled} onClick={() => trial(rule)}>{t.trial}</Button>;
    const editRule = rule.kind === "ads_bid" && !editBids ? undefined : edit;
    if (compact && editRule && !disabled) {
      return <ContextMenu label={rule.kind === "ads_bid" ? t.ruleKinds.ads_bid : rule.name} actions={objectActions({ edit: () => editRule(rule) })}>
        <div className="autopilot-rule-actions" tabIndex={-1}>
          {runTrial}
          <ContextMenuButton />
        </div>
      </ContextMenu>;
    }
    return <div className="autopilot-rule-actions">
      {runTrial}
      {!compact && editRule && <Button size="compact" disabled={disabled} onClick={() => editRule(rule)}>{t.editRule}</Button>}
    </div>;
  }

  function status(rule: Rule) {
    return <Badge tone={rule.enabled ? "success" : "neutral"}>{rule.enabled ? t.enabled : t.disabled}</Badge>;
  }

  function drafts(rule: Rule) {
    return rule.kind === "stock_low" || rule.kind === "content" ? <Missing reason={t.task} /> : rule.draft_count;
  }

  return <Card title={t.rules} className="autopilot-rules">
    <Table label={t.rules} headings={[t.name, t.condition, t.effect, t.status, t.lastRun, t.count, t.actions]}>
      {items.map((rule) => (
        <tr key={rule.id}>
          <th scope="row">
            {rule.kind === "ads_bid" ? t.ruleKinds.ads_bid : rule.name}
            {rule.provider && <small className="muted"> · {t.providers[rule.provider as Provider]}</small>}
          </th>
          <td>{ruleCondition(rule)}{rule.kind === "price" && <div>{priceLimit(rule)}</div>}</td>
          <td>{rule.effect}</td>
          <td>{status(rule)}</td>
          <td>{rule.last_run_at ? <DateValue value={rule.last_run_at} time zone="Europe/Moscow" /> : t.notRun}</td>
          <td>{drafts(rule)}</td>
          <td>{actions(rule)}</td>
        </tr>
      ))}
    </Table>
    <ul className="autopilot-rule-cards" role="list" aria-label={t.rules}>
      {items.map((rule) => (
        <li key={rule.id} className="autopilot-rule-card">
          <h3 className="autopilot-subject" title={rule.kind === "ads_bid" ? t.ruleKinds.ads_bid : rule.name}>{rule.kind === "ads_bid" ? t.ruleKinds.ads_bid : rule.name}</h3>
          <div className="autopilot-rule-meta">
            {rule.provider && <MarketplaceTag market={rule.provider} />}
            {status(rule)}
          </div>
          <p>{ruleCondition(rule)}{rule.kind === "price" && <><br />{priceLimit(rule)}</>}</p>
          <dl><div><dt>{t.count}</dt><dd>{drafts(rule)}</dd></div></dl>
          {actions(rule, true)}
        </li>
      ))}
    </ul>
  </Card>;
}
