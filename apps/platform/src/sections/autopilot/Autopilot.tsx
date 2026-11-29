import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { decisionResult, DecisionError } from "./decision-result";
import { DecisionDeferral } from "./DecisionDeferral";
import DecisionPreview from "./DecisionPreview";
import { decisionName } from "./decision-preview";
import { f3 } from "./f3-copy";
import TaskRules from "./TaskRules";
import { TrialCandidates } from "./TrialCandidates";
import { BidRule, bidForm, bidSettings, validBidForm } from "./BidRule";
import { calculationValues, useCalculationSettings, type CalcView } from "../settings/calculation-model";
import { bidCopy } from "../ads-search/copy";
import Automations from "../automation/Automations";
import { k10 } from "../automation/copy";
import { tt as taskCopy } from "../tasks/tools-copy";
import { useState, type FormEvent } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { DataTable } from "../../ui/data";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import type { ColumnDef } from "@tanstack/react-table";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { result, type Me, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { money } from "../../lib/format";
import { oneDecimal } from "../sales/PriceRules";
import { ReplyTriggers, validTriggers, type Trigger, type TriggerRow } from "./ReplyTriggers";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  MarketplaceTag,
  Select,
  Switch,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import { useScreenParams } from "../../experience/Navigation";
import {
  DateValue,
  Failure,
  Missing,
  State,
  Table,
  record,
} from "../../ui/Operations";
import { t } from "./copy";
import {
  canConfirm,
  decimal,
  defaultSettings,
  identifiers,
  origin,
  queryKey,
  selectedActions,
  type Kind,
  type Provider,
  type Rule,
  type RuleAccount,
  type Settings,
  type Status,
  type Tab,
} from "./model";
import "./autopilot.css";

export default function Autopilot({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const linkedRule = useScreenParams().get("rule");
  const [showAllRules, setShowAllRules] = useState(false);
  const [tab, setTab] = useState<Tab | "task-rules" | "automations">(() =>
    (new URLSearchParams(location.search).get("tab") || "rules") as Tab | "task-rules" | "automations"),
    [editing, setEditing] = useState<Rule | "new" | null>(null),
    [trial, setTrial] = useState<Rule | null>(null);
  const rules = useQuery({
    queryKey: [...queryKey, "rules"],
    enabled: tab !== "automations",
    queryFn: ({ signal }) => result(api.GET("/v3/autopilot/rules", { signal })),
    staleTime: 60_000,
  });
  const allRules = rules.data?.items ?? [];
  const matchingRules = linkedRule && !showAllRules
    ? allRules.filter(rule => `${rule.provider}:${rule.kind}` === linkedRule)
    : [];
  const visibleRules = matchingRules.length ? matchingRules : allRules;
  return (
    <div className="autopilot stack dashboard-gap" data-autopilot={tab}>
      <Tabs
        label={t.title}
        value={tab}
        onChange={(value) => setTab(value as Tab | "task-rules" | "automations")}
        items={[
          ...(["rules", "queue", "journal"] as const).map((value) => ({
            value,
            label: t[value],
          })),
          { value: "task-rules", label: taskCopy.rules },
          { value: "automations", label: k10.automations },
        ]}
      />
      {tab === "automations" ? <Automations me={me} /> : tab === "task-rules" ? (
        <TaskRules />
      ) : tab === "rules" ? (
        <>
          <Toolbar>
            <p className="muted">{t.hint}</p>
            <Button onClick={() => void rules.refetch()}>{t.refresh}</Button>
            {matchingRules.length > 0 && <Button onClick={() => setShowAllRules(true)}>{t.rules}</Button>}
            {rules.data?.can_configure && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t.newRule}
              </Button>
            )}
          </Toolbar>
          <State query={rules} />
          {rules.data &&
            (rules.data.items.length ? (
              <RuleList items={visibleRules} trial={setTrial} editBids={rules.data.can_configure_bids}
                edit={rules.data.can_configure ? setEditing : undefined} />
            ) : (
              <EmptyState title={t.noRules} reason={t.noRulesReason} />
            ))}
        </>
      ) : (
        <Decisions
          key={tab}
          journal={tab === "journal"}
          rules={rules.data?.items ?? []}
          canDecide={rules.data?.can_decide ?? false}
          canRead={me.permissions.includes("mp_actions.read")}
          select={select}
        />
      )}
      {editing && (
        <RuleEditor
          rule={editing === "new" ? null : editing}
          accountOptions={rules.data?.accounts ?? []}
          campaignOptions={rules.data?.wb_campaigns ?? []}
          editBids={rules.data?.can_configure_bids ?? false}
          close={() => setEditing(null)}
        />
      )}
      {trial && (
        <RuleTrial
          rule={trial}
          canCreate={(trial.kind === "ads_bid" ? rules.data?.can_configure_bids : rules.data?.can_configure) ?? false}
          close={() => setTrial(null)}
          created={() => {
            setTrial(null);
            setTab("queue");
          }}
        />
      )}
    </div>
  );
}

function RuleList({ items, trial, edit, editBids }: {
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
      return <ContextMenu label={rule.name} actions={objectActions({ edit: () => editRule(rule) })}>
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
            {rule.name}
            {rule.provider && <small className="muted"> · {t.providers[rule.provider as Provider]}</small>}
          </th>
          <td>{rule.condition}</td>
          <td>{rule.effect}</td>
          <td>{status(rule)}</td>
          <td><DateValue value={rule.last_run_at} time /></td>
          <td>{drafts(rule)}</td>
          <td>{actions(rule)}</td>
        </tr>
      ))}
    </Table>
    <ul className="autopilot-rule-cards" role="list" aria-label={t.rules}>
      {items.map((rule) => (
        <li key={rule.id} className="autopilot-rule-card">
          <h3 className="autopilot-subject" title={rule.name}>{rule.name}</h3>
          <div className="autopilot-rule-meta">
            {rule.provider && <MarketplaceTag market={rule.provider} />}
            {status(rule)}
          </div>
          <dl><div><dt>{t.count}</dt><dd>{drafts(rule)}</dd></div></dl>
          {actions(rule, true)}
        </li>
      ))}
    </ul>
  </Card>;
}

function RuleEditor({
  rule,
  close,
  accountOptions,
  campaignOptions,
  editBids,
}: {
  rule: Rule | null;
  close: () => void;
  accountOptions: RuleAccount[];
  campaignOptions: string[];
  editBids: boolean;
}) {
  const defaults = useCalculationSettings(!rule);
  if (!rule && !defaults.data) return <Dialog open onOpenChange={open => { if (!open) close(); }} title={t.newRule} description={t.configureHint}>
    <QueryState pending={defaults.isPending} error={defaults.error} retry={() => void defaults.refetch()} />
  </Dialog>;
  return <RuleForm rule={rule} close={close} accountOptions={accountOptions}
    campaignOptions={campaignOptions} editBids={editBids} organization={defaults.data} />;
}

function RuleForm({ rule, close, accountOptions, campaignOptions, editBids, organization }: {
  rule: Rule | null;
  close: () => void;
  accountOptions: RuleAccount[];
  campaignOptions: string[];
  editBids: boolean;
  organization?: CalcView;
}) {
  const client = useQueryClient();
  const [kind, setKind] = useState(rule?.kind ?? "price"),
    [provider, setProvider] = useState(rule?.provider ?? "wb"),
    [enabled, setEnabled] = useState(rule?.enabled ?? true);
  const [priceMode, setPriceMode] = useState<Settings["price_mode"]>(
    rule?.settings.price_mode === "buyer_discount" ? "buyer_discount" : "margin",
  );
  const [target, setTarget] = useState(String(rule?.settings.target_buyer_price ?? ""));
  const [ceiling, setCeiling] = useState(String(rule?.settings.price_ceiling ?? ""));
  const [triggers, setTriggers] = useState<TriggerRow[]>(() =>
    Array.isArray(rule?.settings.reply_triggers)
      ? (rule.settings.reply_triggers as Trigger[]).map((row, index) => ({ ...row, key: String(index) })) : [],
  );
  const wbDefaults = calculationValues(organization, "wb");
  const buyerMode = kind === "price" && priceMode === "buyer_discount";
  const [bid, setBid] = useState(() => bidForm(rule?.settings.ads_bid as Settings["ads_bid"], rule ? undefined : wbDefaults));
  const [step, setStep] = useState(String(rule?.settings.max_step_pct ?? "5")),
    [margin, setMargin] = useState(String(rule?.settings.min_margin_pct ?? "15"));
  const [bidStep, setBidStep] = useState(String(rule?.kind === "ads_bid" ? rule.settings.max_step_pct : wbDefaults["ads.step_pct"] ?? ""));
  const [promoOverride, setPromoMargin] = useState<string>();
  const promoMargin = promoOverride ?? String(rule?.kind === "promo" ? rule.settings.min_margin_pct :
    calculationValues(organization, provider)["prices.promo_margin_pct"] ?? "");
  const currentStep = kind === "ads_bid" ? bidStep : step;
  const currentMargin = kind === "promo" ? promoMargin : margin;
  const [scope, setScope] = useState(
      Array.isArray(rule?.settings.sku_ids)
        ? rule.settings.sku_ids.join(", ")
        : "",
    ),
    [accounts, setAccounts] = useState(
      Array.isArray(rule?.settings.account_ids)
        ? rule.settings.account_ids.join(", ")
        : "",
    );
  const [stock, setStock] = useState(String(rule?.settings.threshold ?? "100")),
    [schedule, setSchedule] = useState(
      String(rule?.settings.schedule_minutes ?? "0"),
    ),
    [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: async () => {
      if (kind === "stock_low")
        return result(
          api.PUT("/v3/autopilot/rules/stock", {
            body: {
              version: rule?.version ?? 0,
              enabled,
              threshold: Number(stock),
              schedule_minutes: Number(schedule),
              source_note: note,
              idempotency_key: crypto.randomUUID(),
            },
          }),
        );
      const settings: Settings = {
        ...defaultSettings,
        ...rule?.settings,
        max_step_pct: currentStep.replace(",", "."),
        min_margin_pct: currentMargin.replace(",", "."),
        price_mode: buyerMode ? "buyer_discount" : "margin",
        target_buyer_price: buyerMode ? target.replace(",", ".") : null,
        price_ceiling: buyerMode && ceiling ? ceiling.replace(",", ".") : null,
        reply_triggers: kind === "reply" ? triggers.map(({ key, ...body }) => { void key; return body; }) : [],
        ads_bid: kind === "ads_bid" ? bidSettings(bid) : null,
        sku_ids: identifiers(scope),
        account_ids: identifiers(accounts),
      };
      return result(
        api.PUT("/v3/autopilot/rules/policy", {
          body: {
            kind: kind as "price" | "promo" | "reply" | "content" | "ads_bid",
            provider: provider as Provider,
            version: rule?.version ?? 0,
            enabled,
            settings,
          },
        }),
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey });
      toast.success(t.saved);
      close();
    },
  });
  const valid =
    kind === "stock_low"
      ? /^\d+$/.test(stock) &&
        Number(stock) > 0 &&
        Number(stock) <= 1000000 &&
        /^\d+$/.test(schedule) &&
        Number(schedule) <= 10080 &&
        note.trim().length >= 3
      : kind === "ads_bid" ? validBidForm(bid) && decimal(currentStep.replace(",", "."), 25)
      : decimal(step.replace(",", "."), 25) && decimal(currentMargin.replace(",", "."), 99.99, true) &&
        (!buyerMode || decimal(target.replace(",", "."), Number.MAX_SAFE_INTEGER) &&
          (!ceiling || decimal(ceiling.replace(",", "."), Number.MAX_SAFE_INTEGER))) &&
        (kind !== "reply" || validTriggers(triggers) && (provider !== "ym" || triggers.length > 0));
  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) save.mutate();
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close();
      }}
      title={rule ? t.editRule : t.newRule}
      description={t.configureHint}
    >
      <form className="live-form" onSubmit={submit}>
        {!rule && (
          <Select
            label={t.fieldKind}
            value={kind}
            onChange={(value) => {
              setKind(value);
              if (value === "ads_bid" || provider === "ym" && value !== "reply" && value !== "promo") {
                setProvider("wb");
                setAccounts("");
              }
            }}
            options={Object.entries(t.ruleKinds).filter(([value]) => value !== "ads_bid" || editBids).map(([value, label]) => ({
              value,
              label,
            }))}
          />
        )}
        {rule?.legacy_mode && <p role="status">{t.legacy}</p>}
        {kind === "stock_low" ? (
          <>
            <Input
              label={t.stockThreshold}
              type="number"
              min="1"
              max="1000000"
              value={stock}
              onChange={(event) => setStock(event.target.value)}
              required
            />
            <Input
              label={t.schedule}
              type="number"
              min="0"
              max="10080"
              value={schedule}
              onChange={(event) => setSchedule(event.target.value)}
              required
            />
            <Input
              label={t.note}
              minLength={3}
              maxLength={2000}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              required
            />
          </>
        ) : (
          <>
            {!rule && (
              <Select
                label={t.provider}
                value={provider}
                onChange={(value) => {
                  setProvider(value);
                  setAccounts("");
                }}
                options={[
                  { value: "wb", label: t.providers.wb },
                  ...(kind === "ads_bid" ? [] : [{ value: "ozon", label: t.providers.ozon }]),
                  ...(kind === "promo" || kind === "reply" ? [{ value: "ym", label: t.providers.ym }] : []),
                ]}
              />
            )}
            {kind === "price" && (
              <>
                <Select label={t.priceMode} value={priceMode ?? "margin"}
                  onChange={(value) => setPriceMode(value as Settings["price_mode"])}
                  options={[{ value: "margin", label: t.priceMargin }, { value: "buyer_discount", label: t.priceBuyerDiscount }]} />
                <Input
                  label={t.threshold}
                  inputMode="decimal"
                  value={step}
                  onChange={(event) => setStep(event.target.value)}
                  required
                />
                <p className="small muted">{buyerMode ? t.buyerDiscountHint : t.thresholdHint}</p>
                {buyerMode && <>
                  <Input label={t.targetBuyerPrice} inputMode="decimal" value={target}
                    onChange={(event) => setTarget(event.target.value)} required />
                  <Input label={t.priceCeiling} inputMode="decimal" value={ceiling}
                    onChange={(event) => setCeiling(event.target.value)} />
                </>}
              </>
            )}
            {(kind === "price" && !buyerMode || kind === "promo") && (
              <Input
                label={t.margin} labelAside={<FieldHelp title={t.margin} text={fieldHelp.margin} />}
                inputMode="decimal"
                value={currentMargin}
                onChange={(event) => (kind === "promo" ? setPromoMargin : setMargin)(event.target.value)}
                required
              />
            )}
            {kind === "reply" && <ReplyTriggers rows={triggers} onChange={setTriggers} />}
            {kind === "ads_bid" && <>
              <BidRule form={bid} change={setBid} campaigns={campaignOptions} />
              <Input label={bidCopy.maxStep} inputMode="decimal" value={bidStep}
                onChange={event => setBidStep(event.target.value)} required />
              <p className="small muted">{bidCopy.bidUnit}</p>
            </>}
            <RuleScope
              provider={provider as Provider}
              scope={scope}
              setScope={setScope}
              accounts={accounts}
              setAccounts={setAccounts}
              accountOptions={accountOptions}
            />
            <p className="small muted">{t.scopeHint}</p>
          </>
        )}
        <div className="field-label-with-help"><Switch label={t.enabled} checked={enabled} onChange={setEnabled} /><FieldHelp title={t.enabled} text={fieldHelp.rule} /></div>
        <Failure error={save.error} />
        <Button
          variant="primary"
          type="submit"
          disabled={!valid || save.isPending}
        >
          {t.save}
        </Button>
      </form>
    </Dialog>
  );
}

function RuleScope({
  provider,
  scope,
  setScope,
  accounts,
  setAccounts,
  accountOptions,
}: {
  provider: Provider;
  scope: string;
  setScope: (value: string) => void;
  accounts: string;
  setAccounts: (value: string) => void;
  accountOptions: RuleAccount[];
}) {
  const [q, setQ] = useState("");
  const products = useInfiniteQuery({
    queryKey: [...queryKey, "scope", provider, q],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/products", {
          params: { query: { provider, q, cursor: pageParam, limit: 50 } },
          signal,
        }),
      ),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  function toggle(value: string, id: string, checked: boolean) {
    const ids = identifiers(value);
    return (
      checked ? [...new Set([...ids, id])] : ids.filter((item) => item !== id)
    ).join(",");
  }
  const items = products.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <>
      <fieldset className="autopilot-scope">
        <legend>{t.scope}</legend>
        <Checkbox
          label={t.allProducts}
          showLabel
          checked={!scope}
          onChange={() => setScope("")}
        />
        <Input
          label={t.searchProducts}
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <State query={products} />
        <div className="autopilot-options">
          {items.map((item) => (
            <Checkbox
              key={item.id}
              label={`${item.code} · ${item.name}`}
              showLabel
              checked={identifiers(scope).includes(item.id)}
              onChange={(checked) => setScope(toggle(scope, item.id, checked))}
            />
          ))}
        </div>
        {products.data && !items.length && (
          <p className="muted">{t.noProducts}</p>
        )}
        {!!scope && (
          <small>
            {t.selection}: {identifiers(scope).length}
          </small>
        )}
        {products.hasNextPage && (
          <Button
            type="button"
            disabled={products.isFetchingNextPage}
            onClick={() => void products.fetchNextPage()}
          >
            {t.loadMore}
          </Button>
        )}
      </fieldset>
      <fieldset className="autopilot-scope">
        <legend>{t.accounts}</legend>
        <Checkbox
          label={t.allAccounts}
          showLabel
          checked={!accounts}
          onChange={() => setAccounts("")}
        />
        {accountOptions
          .filter((item) => item.provider === provider)
          .map((item) => (
            <Checkbox
              key={item.id}
              label={`${t.providers[item.provider]} · ${item.label}`}
              showLabel
              checked={identifiers(accounts).includes(item.id)}
              onChange={(checked) =>
                setAccounts(toggle(accounts, item.id, checked))
              }
            />
          ))}
      </fieldset>
    </>
  );
}

function Snapshot({ value }: { value: unknown }) {
  if (value == null) return <Missing />;
  const fields = Object.entries(record(value)).filter(([key]) =>
    Object.hasOwn(t.fields, key),
  );
  return fields.length ? (
    <dl className="autopilot-snapshot">
      {fields.map(([key, entry]) => (
        <div key={key}>
          <dt>{t.fields[key as keyof typeof t.fields]}</dt>
          <dd>
            {entry == null ? t.missing
              : ["price", "seller_price", "buyer_price", "action_price"].includes(key)
                ? money(Number(entry))
                : key === "discount" || key === "margin_pct"
                  ? `${oneDecimal(String(entry))}\u00a0%`
                  : key === "joined" ? entry ? t.joined : t.notJoined
                    : typeof entry === "string" || typeof entry === "number" ? String(entry) : t.missing}
          </dd>
        </div>
      ))}
    </dl>
  ) : (
    <pre className="autopilot-snapshot">{JSON.stringify(value, null, 2)}</pre>
  );
}

function RuleTrial({
  rule,
  canCreate,
  close,
  created,
}: {
  rule: Rule;
  canCreate: boolean;
  close: () => void;
  created: () => void;
}) {
  const client = useQueryClient(),
    [cursor, setCursor] = useState("");
  const trial = useQuery({
    queryKey: [...queryKey, "trial", rule.id, rule.version, cursor],
    queryFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/trial", {
          params: { path: { identity: rule.id } },
          body: { version: rule.version, cursor },
        }),
      ),
    staleTime: 0,
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/drafts", {
          params: { path: { identity: rule.id } },
          body: {
            version: rule.version,
            cursor,
            preview_hash: trial.data!.preview_hash,
          },
        }),
      ),
    onSuccess: async (value) => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "ads-search"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      toast.success(
        `${t.generated}: ${value.items.length} ${t.drafts}, ${value.tasks_created} ${t.tasks}`,
      );
      created();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close();
      }}
      title={t.trial}
      description={t.trialHint}
    >
      <h3>{rule.name}</h3>
      <State query={trial} />
      {trial.data &&
        (trial.data.items.length ? (
          <TrialCandidates items={trial.data.items} />
        ) : (
          <EmptyState title={t.noTrial} reason={t.noTrialReason} />
        ))}
      <Failure error={save.error} />
      <div className="autopilot-actions">
        <Button onClick={() => void trial.refetch()} disabled={save.isPending}>
          {t.refresh}
        </Button>
        {trial.data?.next_cursor && (
          <Button
            disabled={save.isPending}
            onClick={() => setCursor(trial.data!.next_cursor)}
          >
            {t.next}
          </Button>
        )}
        {canCreate && (
          <Button
            variant="primary"
            disabled={
              save.isPending ||
              trial.isFetching ||
              !rule.enabled ||
              !trial.data?.items.some((item) => item.eligible)
            }
            onClick={() => save.mutate()}
          >
            {rule.kind === "stock_low" || rule.kind === "content"
              ? t.createTasks
              : t.createDrafts}
          </Button>
        )}
      </div>
    </Dialog>
  );
}

function Decisions({
  journal,
  rules,
  canDecide,
  canRead,
  select,
}: {
  journal: boolean;
  rules: Rule[];
  canDecide: boolean;
  canRead: boolean;
  select: (item: SearchItem) => void;
}) {
  const [provider, setProvider] = useState("all"),
    [kind, setKind] = useState("all"),
    [rule, setRule] = useState("all");
  const [status, setStatus] = useState(journal ? "all" : "draft");
  const filters = {
    provider: provider === "all" ? undefined : (provider as Provider),
    kind: kind === "all" ? undefined : kind,
    rule_id: rule === "all" ? undefined : rule,
    status: status === "all" ? undefined : (status as Status),
  };
  return (
    <>
      {canRead && (
        <>
          <Toolbar>
            <Select
              label={t.provider}
              value={provider}
              onChange={setProvider}
              options={[
                { value: "all", label: t.allProviders },
                ...Object.entries(t.providers).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <Select
              label={t.kind}
              value={kind}
              onChange={setKind}
              options={[
                { value: "all", label: t.allKinds },
                ...Object.entries(t.kinds).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <Select
              label={t.ruleFilter}
              value={rule}
              onChange={setRule}
              options={[
                { value: "all", label: t.allRules },
                ...rules
                  .filter((r) => r.provider)
                  .map((r) => ({
                    value: r.id,
                    label: `${r.name} · ${t.providers[r.provider as Provider]}`,
                  })),
              ]}
            />
            <Select
              label={t.status}
              value={status}
              onChange={setStatus}
              options={[
                { value: "all", label: t.allStatuses },
                ...Object.entries(t.statuses).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
          </Toolbar>
          <DecisionList
            key={JSON.stringify(filters)}
            filters={filters}
            rules={rules}
            canDecide={canDecide}
            journal={journal}
          />
        </>
      )}
      {!journal && <SignalTasks select={select} />}
    </>
  );
}

function DecisionList({
  filters,
  rules,
  canDecide,
  journal,
}: {
  filters: {
    provider?: Provider;
    kind?: string;
    rule_id?: string;
    status?: Status;
  };
  rules: Rule[];
  canDecide: boolean;
  journal: boolean;
}) {
  const phone = usePhoneLayout();
  const client = useQueryClient(),
    [selected, setSelected] = useState<string[]>([]),
    [inspect, setInspect] = useState<string | null>(() => new URLSearchParams(location.search).get("action"));
  const [reason, setReason] = useState("");
  const [onlyAttention, setOnlyAttention] = useState(false);
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "decisions", filters, onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/decisions", {
          params: { query: { ...filters, only_attention: onlyAttention, cursor: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
    refetchInterval: (q) =>
      q.state.data?.pages.some((page) =>
        page.items.some((item) =>
          ["confirmed", "running"].includes(item.status),
        ),
      )
        ? 1500
        : false,
  });
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  type Decision = (typeof items)[number];
  const selectionControl = (item: Decision) => !journal && canDecide && item.status === "draft" && item.preview.can_confirm !== false ? (
    <Checkbox
      label={`${t.select}: ${decisionName(item.preview, item.subject)}`}
      checked={selected.includes(item.id)}
      onChange={(checked) => setSelected(old => checked ? [...old, item.id] : old.filter(id => id !== item.id))}
    />
  ) : null;
  const rowActions = (item: Decision) => objectActions({
    open: () => setInspect(item.id), preview: () => setInspect(item.id),
    code: item.id, href: `/#action=${encodeURIComponent(item.id)}`,
  });
  const statusBadge = (item: Decision) => (
    <div>
    <ExplainValue request={countRequest("work_queue", { view: "decisions", record_id: item.id })} attention={item.attention}>
      {t.statuses[item.status]}
    </ExplainValue>
    {item.status === "deferred" && item.deferred_until && (
      <div>{t.deferredUntil} <DateValue value={item.deferred_until} /></div>
    )}
    {item.status === "draft" && item.returned_at && <div>{t.returned}</div>}
    </div>
  );
  const phoneColumns: ColumnDef<Decision>[] = [
    {id: "subject", header: t.subject, cell: ({row}) => decisionName(row.original.preview, row.original.subject)},
    {id: "provider", header: t.provider, cell: ({row}) => t.providers[row.original.provider]},
    {id: "kind", header: t.kind, cell: ({row}) => t.kinds[row.original.kind as Kind]},
    {id: "rule", header: t.ruleFilter, cell: ({row}) => rules.find(rule => rule.id === origin(row.original))?.name ?? t.manual},
    {id: "status", header: t.status, cell: ({row}) => statusBadge(row.original)},
  ];
  if (!journal && canDecide) phoneColumns.unshift({id: "select", header: t.select, cell: ({row}) => selectionControl(row.original)});
  const chosen = selectedActions(items, selected);
  const decide = useMutation({
    mutationFn: async (action: "confirm" | "cancel") => {
      const bidBatches = new Map<string, Decision[]>();
      for (const item of chosen) {
        if (action === "confirm" && item.kind === "ads_cluster_bid" && item.batch_id) {
          bidBatches.set(item.batch_id, [...(bidBatches.get(item.batch_id) ?? []), item]);
        }
      }
      const grouped = [...bidBatches].filter(([, items]) => items.length > 1);
      const groupedIds = new Set(grouped.flatMap(([, items]) => items.map(item => item.id)));
      const results = await Promise.allSettled([
        ...grouped.map(([batchId, items]) => decisionResult(api.POST("/v3/actions/batches/{batch_id}/confirm", {
          params: { path: { batch_id: batchId } },
          body: { versions: Object.fromEntries(items.map(item => [item.id, item.version])), reason, bid_subset: true },
        }))),
        ...chosen.filter(item => !groupedIds.has(item.id)).map((item) =>
          action === "confirm"
            ? decisionResult(
                api.POST("/v3/actions/{identity}/confirm", {
                  params: { path: { identity: item.id } },
                  body: { version: item.version, reason },
                }),
              )
            : decisionResult(
                api.POST("/v3/actions/{identity}/cancel", {
                  params: { path: { identity: item.id } },
                  body: { version: item.version, reason },
                }),
              ),
        ),
      ]);
      if (results.some((entry) => entry.status === "rejected"))
        throw new Error(t.partial);
    },
    onSuccess: () => toast.success(t.decided),
    onSettled: async () => {
      setSelected([]);
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <Card
      title={journal ? t.journal : t.queue}
      className="autopilot-decision-list"
      aside={<Button onClick={() => void query.refetch()}>{t.refresh}</Button>}
    >
      <State query={query} />
      <AttentionFilter count={query.data?.pages[0]?.attention_total} only={onlyAttention}
        onChange={(only) => { setSelected([]); setOnlyAttention(only); }} />
      {!journal &&
        canDecide &&
        items.some((item) => item.status === "draft") && (
          <div className="autopilot-actions">
            <Checkbox
              label={t.selectAll}
              showLabel
              checked={
                items.filter(canConfirm).length > 0 &&
                items
                  .filter(canConfirm)
                  .every((item) => selected.includes(item.id))
              }
              onChange={(checked) =>
                setSelected(
                  checked
                    ? items.filter(canConfirm).map((item) => item.id)
                    : [],
                )
              }
            />
            <Input
              label={f3.reason}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <span>
              {t.selection}: {chosen.length}
            </span>
            <Button
              variant="primary"
              disabled={
                !chosen.length ||
                decide.isPending ||
                chosen.some((item) => !canConfirm(item))
              }
              onClick={() => decide.mutate("confirm")}
            >
              {t.confirm}
            </Button>
            {chosen.length > 0 && chosen.every(item => item.can_cancel === true) && <Button
              disabled={!chosen.length || decide.isPending}
              onClick={() => decide.mutate("cancel")}
            >
              {t.cancel}
            </Button>}
          </div>
        )}
      {chosen.some((item) => item.preview.calculated_economics === true) && <p role="status">{t.factsDryRun}</p>}
      {decide.error && <p role="alert">{t.partial}</p>}
      {query.data &&
        (items.length ? (
          phone ? <DataTable defaultVisible={ids => ids.slice(0, 6)} tableId="autopilot.autopilot.1" data={items} columns={phoneColumns} caption={journal ? t.journal : t.queue}
            onOpen={item => setInspect(item.id)} actions={rowActions} /> : <Table
            label={journal ? t.journal : t.queue}
            headings={[
              t.select,
              t.subject,
              t.provider,
              t.kind,
              t.ruleFilter,
              t.status,
              t.actions,
            ]}
          >
            {items.map((item) => (
              <ContextMenu
                key={item.id}
                label={decisionName(item.preview, item.subject)}
                actions={rowActions(item)}
              >
                <tr data-interaction-row>
                  <td className="selection-cell">
                    {selectionControl(item)}
                  </td>
                  <th scope="row">
                    <span className="autopilot-subject" title={decisionName(item.preview, item.subject)}>
                      {decisionName(item.preview, item.subject)}
                    </span>
                  </th>
                  <td>{t.providers[item.provider]}</td>
                  <td>{t.kinds[item.kind as Kind]}</td>
                  <td>
                    {rules.find((r) => r.id === origin(item))?.name ?? t.manual}
                  </td>
                  <td>
                    {statusBadge(item)}
                  </td>
                  <td>
                    <div className="autopilot-rule-actions">
                      <Button size="compact" onClick={() => setInspect(item.id)}>
                        {journal ? t.journal : t.open}
                      </Button>
                      <ContextMenuButton />
                    </div>
                  </td>
                </tr>
              </ContextMenu>
            ))}
          </Table>
        ) : (
          <EmptyState title={t.noDecisions} reason={t.noDecisionsReason} />
        ))}
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {t.loadMore}
        </Button>
      )}
      {inspect && (
        <ActionInspector
          id={inspect}
          canDecide={canDecide}
          close={() => setInspect(null)}
        />
      )}
    </Card>
  );
}

function ActionInspector({
  id,
  canDecide,
  close,
}: {
  id: string;
  canDecide: boolean;
  close: () => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...queryKey, "journal", id],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/autopilot/journal/{identity}", {
          params: { path: { identity: id } },
          signal,
        }),
      ),
    refetchInterval: (q) =>
      ["confirmed", "running"].includes(q.state.data?.item.status ?? "")
        ? 1000
        : false,
  });
  const item = query.data?.item;
  const [reason, setReason] = useState("");
  const decide = useMutation({
    mutationFn: (action: "confirm" | "cancel") =>
      action === "confirm"
        ? decisionResult(
            api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          )
        : decisionResult(
            api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <Inspector
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.journal}
    >
      <State query={query} />
      {item && (
        <div className="stack dashboard-gap">
          <h3>
            {t.providers[item.provider]} · {t.kinds[item.kind]} ·{" "}
            {decisionName(item.preview, item.subject)}
          </h3>
          <Badge>{t.statuses[item.status]}</Badge>
          {item.status === "deferred" && item.deferred_until && (
            <p>{t.deferredUntil} <DateValue value={item.deferred_until} /></p>
          )}
          {item.status === "draft" && item.returned_at && <p>{t.returned}</p>}
          <DecisionPreview preview={item.preview} subject={item.subject} kind={item.kind} />
          {Array.isArray(item.preview.validation_errors) &&
            item.preview.validation_errors.length > 0 && (
              <p role="alert">
                {item.preview.validation_errors.map(String).join(" · ")}
              </p>
            )}
          {item.status === "draft" && canDecide && item.preview.can_confirm !== false && (
            <>
              <p className="muted">{f3.confirmHint}</p>
              <Input
                label={f3.reason}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <div className="autopilot-actions">
                <Button
                  variant="primary"
                  disabled={!canConfirm(item) || decide.isPending}
                  onClick={() => decide.mutate("confirm")}
                >
                  {t.confirm}
                </Button>
                {item.can_cancel === true && <Button
                  disabled={decide.isPending}
                  onClick={() => decide.mutate("cancel")}
                >
                  {t.cancel}
                </Button>}
              </div>
            </>
          )}
          {canDecide && item.preview.can_confirm !== false && <DecisionDeferral key={item.version} item={item} />}
          <Failure
            error={decide.error instanceof DecisionError ? null : decide.error}
          />
          {decide.error instanceof DecisionError && (
            <p role="alert">{decide.error.message}</p>
          )}
          <dl className="live-facts">
            <div>
              <dt>{t.author}</dt>
              <dd>{String(item.preview.created_by_name ?? f3.actorMissing)}</dd>
            </div>
            <div>
              <dt>{t.approver}</dt>
              <dd>
                {typeof item.preview.confirmed_by_name === "string" ? (
                  item.preview.confirmed_by_name
                ) : (
                  <Missing reason={t.statuses.draft} />
                )}
              </dd>
            </div>
          </dl>
          <section>
            <h4>{t.execution}</h4>
            <p role="status">
              {item.status === "dry_run_ok"
                ? t.dryRun
                : item.error || t.statuses[item.status]}
            </p>
          </section>
          <section>
            <h4>{t.readback}</h4>
            {query.data?.readback ? (
              <Snapshot value={query.data.readback} />
            ) : (
              <p className="muted">
                {query.data?.readback_reason ?? t.noReadback}
              </p>
            )}
          </section>
          <section>
            <h4>{t.timeline}</h4>
            <ol className="autopilot-timeline">
              {query.data?.events.map((event) => (
                <li key={event.id}>
                  <strong>
                    {event.early_return && event.action === "mp_action.draft" ? t.returnedEarly :
                      event.deferred_until && event.action === "mp_action.draft" ? t.returned :
                        t.events[event.action as keyof typeof t.events] ?? event.action}
                  </strong>
                  <span>{event.actor}</span>
                  <DateValue value={event.created_at} time />
                  {event.deferred_until && <span>{t.deferredUntil} <DateValue value={event.deferred_until} /></span>}
                  {event.reason && <span>{event.reason}</span>}
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </Inspector>
  );
}

function SignalTasks({ select }: { select: (item: SearchItem) => void }) {
  const [onlyAttention, setOnlyAttention] = useState(false);
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "signals", onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/signals", {
          params: { query: { only_attention: onlyAttention, cursor: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <Card title={t.signals}>
      <p className="muted">{t.signalHint}</p>
      <State query={query} />
      <AttentionFilter count={query.data?.pages[0]?.attention_total} only={onlyAttention}
        onChange={setOnlyAttention} />
      {query.data &&
        (items.length ? (
          <ul className="live-list">
            {items.map((item) => (
              <li key={item.id}>
                <span>{item.title} <AttentionLabel signal={item.attention} compact /></span>
                <Button
                  size="compact"
                  onClick={() =>
                    select({ kind: "task", id: item.id, title: item.title })
                  }
                >
                  {t.openTask}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noSignals}</p>
        ))}
      {query.hasNextPage && (
        <Button
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
        >
          {t.loadMore}
        </Button>
      )}
    </Card>
  );
}
