import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { BidRule, bidForm, bidSettings, validBidForm } from "./BidRule";
import { calculationValues, useCalculationSettings, type CalcView } from "../settings/calculation-model";
import { bidCopy } from "../ads-search/copy";
import { useState, type FormEvent } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { ReplyTriggers, validTriggers, type Trigger, type TriggerRow } from "./ReplyTriggers";
import { Button, Checkbox, Input, Select, Switch } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Failure, State } from "../../ui/Operations";
import { t } from "./copy";
import { decimal, defaultSettings, identifiers, queryKey, type Provider, type Rule, type RuleAccount, type Settings } from "./model";

export function RuleEditor({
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
