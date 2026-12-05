import { t as ideas } from "./copy";
import { FieldHelp } from "../../help/FieldHelp";
import { lazy, Suspense, useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ms1 } from "../../i18n/ms1";
import { date, formatPct, money } from "../../lib/format";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, Card, FormSection, Input, Kpi, Select, Skeleton } from "../../ui/primitives";
import { p as productCopy } from "../products/copy";
import { benchmarkKeys, calculatorInputs, type CalculatorInputs, type NumericKey } from "./unit-calculator-model";
import "./unit-calculator.css";

const Chart = lazy(() => import("../../ui/LiveChart"));
type Idea = { id: string; category: string; price: string; cost: string; target: string };
type Result = components["schemas"]["CalculatorResult"];
type Defaults = components["schemas"]["CalculatorDefaults"];
type History = components["schemas"]["CalculatorHistoryItem"];
type Provider = "all" | "wb" | "ozon" | "ym";
const fieldLabels = ms1.fields;
const initial: CalculatorInputs = {
  price: "", discount: "0", discount_kind: "seller", cost: "", packaging: "0",
  scheme: "fbo", commission: "0", logistics: "0", storage: "0", turnover_days: "30",
  buyout: "100", reverse_logistics: "0", ads: "0", tax: "usn6", vat: 0, fulfillment: "0", target_margin: null,
};
const previewKey = (idea: Idea | undefined, inputs: string) =>
  ["platform", "new-products", idea?.id, "unit-calculator-preview", inputs];

export default function UnitCalculator({ idea, canSave = false }: { idea?: Idea; canSave?: boolean }) {
  const [open, setOpen] = useState(false);
  const defaults = useQuery({
    queryKey: ["platform", "new-products", idea?.id, "unit-calculator-defaults"],
    enabled: open,
    queryFn: ({ signal }) => result(api.GET("/v3/new-products/unit-calculator/defaults",
      { signal, params: { query: { idea_id: idea?.id } } })),
  });
  return <Card className="ms1-calculator" title={ideas.calcProfit}>
    <div className="stack">
      <p className="muted">{ideas.calcInputs}</p>
      <div><Button aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? ms1.closeCalculator : ideas.openCalculator}</Button></div>
      {open && (defaults.isPending ? <Skeleton rows={3} /> : <>
        {defaults.error && <QueryState pending={false} error={defaults.error} retry={() => void defaults.refetch()} />}
        <CalculatorForm idea={idea} canSave={canSave} seed={defaults.data} />
      </>)}
    </div>
  </Card>;
}

function CalculatorForm({ idea, canSave, seed }: { idea?: Idea; canSave: boolean; seed?: Defaults }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<CalculatorInputs>(() => ({
    ...initial, price: idea?.price ?? "", cost: idea?.cost ?? "", target_margin: idea?.target || null,
    commission: seed?.commission?.value ?? initial.commission,
    logistics: seed?.logistics?.value ?? initial.logistics,
    fulfillment: seed?.fulfillment?.value ?? initial.fulfillment,
    turnover_days: String(seed?.turnover_days ?? initial.turnover_days),
    buyout: seed?.buyout ?? initial.buyout,
  }));
  const [category, setCategory] = useState(idea?.category ?? "");
  const [provider, setProvider] = useState<Provider>("all");
  const [sources, setSources] = useState<Partial<Record<NumericKey, string>>>(() => ({
    commission: seed?.commission?.source, logistics: seed?.logistics?.source, fulfillment: seed?.fulfillment?.source,
    price: idea?.price ? ms1.ideaSource : undefined, cost: idea?.cost ? ms1.ideaSource : undefined,
    target_margin: idea?.target ? ms1.ideaSource : undefined,
  }));
  const [restoredKey, setRestoredKey] = useState("");
  const normalized = calculatorInputs(draft);
  const inputKey = normalized ? JSON.stringify(normalized) : "";
  const [debouncedKey, setDebouncedKey] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedKey(inputKey), 300);
    return () => clearTimeout(timer);
  }, [inputKey]);
  const ready = !!inputKey && debouncedKey === inputKey;
  const historyKey = ["platform", "new-products", idea?.id, "unit-calculations"];
  const history = useInfiniteQuery({
    queryKey: historyKey,
    enabled: !!idea,
    initialPageParam: 0,
    queryFn: ({ signal, pageParam }) => result(api.GET("/v3/new-products/ideas/{identity}/unit-calculations",
      { signal, params: { path: { identity: idea!.id }, query: { offset: pageParam } } })),
    getNextPageParam: (page, all) => page.length === 50 ? all.length * 50 : undefined,
  });
  const defaults = useMutation({
    mutationFn: () => result(api.GET("/v3/new-products/unit-calculator/defaults",
      { params: { query: { category, provider, idea_id: idea?.id } } })),
    onSuccess: (data) => {
      setDraft(value => {
        const next = { ...value };
        for (const key of benchmarkKeys) if (data[key]) next[key] = data[key].value;
        return next;
      });
      setSources(value => {
        const next = { ...value };
        for (const key of benchmarkKeys) if (data[key]) next[key] = data[key].source;
        return next;
      });
    },
  });
  const preview = useQuery({
    queryKey: previewKey(idea, inputKey),
    enabled: ready,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    retry: false,
    queryFn: ({ signal }) => result(api.POST("/v3/new-products/unit-calculator",
      { signal, params: { query: { idea_id: idea?.id } }, body: normalized! })),
  });
  const save = useMutation({
    mutationFn: (current: { inputs: CalculatorInputs; requestKey: string; inputKey: string }) =>
      result(api.POST("/v3/new-products/ideas/{identity}/unit-calculations",
        { params: { path: { identity: idea!.id } }, body: { inputs: current.inputs, request_key: current.requestKey } })),
    onSuccess: async (data, current) => {
      client.setQueryData(previewKey(idea, current.inputKey), data.result);
      await client.invalidateQueries({ queryKey: historyKey });
    },
  });
  const saved = !!inputKey && (inputKey === restoredKey || save.isSuccess && save.variables.inputKey === inputKey);

  function restore(entry: History) {
    const key = JSON.stringify(calculatorInputs(entry.inputs));
    client.setQueryData(previewKey(idea, key), entry.result);
    setDebouncedKey(key);
    setRestoredKey(key);
    setDraft(entry.inputs);
    setSources(idea?.target ? { target_margin: ms1.ideaSource } : {});
  }

  function field(key: NumericKey) {
    const showSource = benchmarkKeys.some(item => item === key)
      || (!!idea && ["price", "cost", "target_margin"].includes(key));
    return <Input label={fieldLabels[key]} inputMode="decimal" value={String(draft[key] ?? "").replace(".", ",")}
      readOnly={key === "target_margin" && !!idea}
      labelAside={key === "buyout" ? <FieldHelp title={fieldLabels[key]} text="Укажите долю выкупленных заказов в процентах. При 80 выкупах из 100 укажите 80. Значение влияет на логистику в расчёте на выкупленную единицу." /> : undefined}
      hint={sources[key] ?? (showSource ? ms1.manual : undefined)}
      onChange={event => {
        setDraft({ ...draft, [key]: event.currentTarget.value });
        if (sources[key]) setSources({ ...sources, [key]: undefined });
      }} />;
  }

  return <div className="stack">
    {normalized && preview.data && <CalculatorKpis data={preview.data} />}
    {!normalized && <p role="status">{ms1.invalidInput}</p>}
    {!!normalized && (!ready || preview.isFetching) && <p role="status">{ms1.calculating}</p>}
    {ready && preview.error && <QueryState pending={false} error={preview.error} retry={() => void preview.refetch()} />}
    <form className="ms1-calculator-form" onSubmit={event => event.preventDefault()}>
      <div className="stack">
        <FormSection title={ms1.price}>
          {field("price")}{field("discount")}
          <Select label={fieldLabels.discount_kind} value={draft.discount_kind} onChange={value => setDraft({ ...draft, discount_kind: value as CalculatorInputs["discount_kind"] })}
            options={Object.entries(ms1.discountKind).map(([value, label]) => ({ value, label }))} />
        </FormSection>
        <FormSection title={ms1.taxAndTargets}>
          <Select label={fieldLabels.tax} value={draft.tax} onChange={value => setDraft({ ...draft, tax: value as CalculatorInputs["tax"] })}
            options={Object.entries(ms1.tax).map(([value, label]) => ({ value, label }))} />
          <Select label={fieldLabels.vat} value={String(draft.vat)} onChange={value => setDraft({ ...draft, vat: Number(value) as CalculatorInputs["vat"] })}
            options={[0, 5, 7, 20].map(value => ({ value: String(value), label: value ? value + " %" : ms1.vatNone }))} />
          {field("target_margin")}
        </FormSection>
      </div>
      <FormSection title={ms1.unitCosts}>
        {field("cost")}{field("packaging")}{field("fulfillment")}{field("logistics")}
        {field("storage")}{field("turnover_days")}{field("reverse_logistics")}
      </FormSection>
      <FormSection title={ms1.provider}>
        <Select label={ms1.marketplace} value={provider} onChange={value => setProvider(value as Provider)}
          options={productCopy.markets} />
        <Select label={fieldLabels.scheme} value={draft.scheme} onChange={value => setDraft({ ...draft, scheme: value as CalculatorInputs["scheme"] })}
          options={["fbo", "fbs"].map(value => ({ value, label: value.toUpperCase() }))} />
        {field("commission")}{field("buyout")}{field("ads")}
        <Input label={ms1.category} value={category} placeholder={ms1.fillCategory}
          onChange={event => setCategory(event.currentTarget.value)} />
        <Button type="button" disabled={defaults.isPending || (!category.trim() && !idea?.category)}
          onClick={() => defaults.mutate()}>{ms1.updateDefaults}</Button>
        {defaults.data && benchmarkKeys.every(key => !defaults.data[key]) && <p role="status">{ms1.noDefaults}</p>}
        {defaults.error && <QueryState pending={false} error={defaults.error} retry={() => defaults.mutate()} />}
      </FormSection>
    </form>
    {canSave && idea && <div><Button variant="primary"
      disabled={!ready || !preview.data || preview.isPlaceholderData || saved || save.isPending}
      onClick={() => {
        if (!normalized) return;
        const current = save.variables;
        save.mutate(save.isError && current?.inputKey === inputKey ? current
          : { inputs: normalized, inputKey, requestKey: crypto.randomUUID() });
      }}>{ms1.save}</Button></div>}
    {save.error && <QueryState pending={false} error={save.error} retry={() => save.mutate(save.variables!)} />}
    {saved && <p role="status">{ms1.saved}</p>}
    {normalized && preview.data && <CalculatorOutput data={preview.data} />}
    {idea && <Card title={ms1.history}>
      <QueryState pending={history.isPending} error={history.error} retry={() => void history.refetch()} />
      {history.data && !history.data.pages[0].length && <p className="muted">{ms1.noHistory}</p>}
      <ul className="ms1-calculator-history">
        {history.data?.pages.flat().map(entry => <li key={entry.id}>
          <span>{date(entry.created_at)} · {entry.inputs.scheme.toUpperCase()} · {rub(entry.result.profit)}</span>
          <Button onClick={() => restore(entry)}>{ms1.restore}</Button>
        </li>)}
      </ul>
      {history.hasNextPage && <Button onClick={() => void history.fetchNextPage()} disabled={history.isFetchingNextPage}>{ms1.more}</Button>}
    </Card>}
    <details><summary>{ms1.taxAndTargets}</summary><p>{ms1.taxHint} {ms1.vatHint} {ms1.schemeHint}</p></details>
  </div>;
}

const rub = (value?: string | null) => money(value == null ? null : Number(value));
const pct = (value?: string | null) => formatPct(value == null ? null : Number(value));

function CalculatorKpis({ data }: { data: Result }) {
  return <>
    {data.reason && <p role="status">{data.reason}</p>}
    <div className="kpi-grid ms1-calculator-kpis" data-count={6}>
      <Kpi label={ms1.profit} value={rub(data.profit)} />
      <Kpi label={ms1.margin} value={pct(data.margin)} />
      <Kpi label={ms1.roi} value={pct(data.roi)} />
      <Kpi label={ms1.breakEven} value={rub(data.break_even_price)} />
      <Kpi label={ms1.maxDiscount} value={pct(data.max_discount)}
        hint={data.max_discount == null && !data.reason ? ms1.unattainable : undefined} />
      <Kpi label={ms1.targetDiscount} value={pct(data.max_target_discount)}
        hint={data.target_margin == null ? ms1.notSet : ms1.target(pct(data.target_margin))}
        hintTitle={data.max_target_discount == null && !data.reason ? ms1.unattainable : undefined} />
    </div>
  </>;
}

function CalculatorOutput({ data }: { data: Result }) {
  const byKey: Record<string, string> = ms1.waterfallLabels;
  const waterfall = data.waterfall.filter(line => Number(line.amount) !== 0);
  return <div className="stack">
    <p>{ms1.sellerPrice} {rub(data.seller_price)} · {ms1.buyerPrice} {rub(data.buyer_price)}</p>
    {!!waterfall.length && <Card title={ms1.waterfall}>
      <Suspense fallback={<Skeleton rows={4} />}>
        <Chart id="new-products.unit-calculator" type="waterfall" label={ms1.waterfall} unit={ms1.rubles} waterfallUnit="source"
          labels={[...waterfall.map(line => byKey[line.key] ?? line.key), ms1.waterfallLabels.profit]}
          values={[...waterfall.map(line => Number(line.amount)), data.profit == null ? null : Number(data.profit)]} />
      </Suspense>
    </Card>}
  </div>;
}
