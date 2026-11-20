import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { snapshotPeriod } from "../../explain/screen";
import { type ExplainRequest } from "../../explain/model";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp3 as selectionCopy } from "../../i18n/pp3";
import { pp2 as t } from "../../i18n/pp2";
import { Button, Field, PageHeader } from "../../ui/primitives";
import { result, State } from "./request";
import { SelectionDialog, SelectionLinks } from "./SupplierSelection";
import { SampleRequestDialog } from "./SupplierResearchSamples";
import { sampleHref, selectionMetrics, type Selection, type SelectionComparison } from "./supplier-selection-model";
import { TargetFacts } from "./SupplierOffers";
import { criteria, queryKey, root, selectedPair, type Candidate, type Comparison } from "./supplier-offer-model";

type Criterion = keyof typeof t.metrics;
type Projection = ReturnType<typeof criteria>[number];
const numeric = new Set<Criterion>(["lead", "min", "capacity", "prepayment", "tco", "unit", "ir23", "delta", "margin", "goal", "gap"]);

export function SupplierComparison({ briefId }: { briefId: string }) {
  const comparison = useQuery({
    queryKey: [...queryKey(briefId), "comparison"],
    retry: false,
    queryFn: () => result(api.GET(`${root}/comparisons/{brief_id}`, { params: { path: { brief_id: briefId } } })),
  });
  return <section className="pp1-group pp2" aria-label={t.comparison} data-pp2="comparison">
    <State pending={comparison.isPending} error={comparison.error} retry={() => void comparison.refetch()} />
    {comparison.data && <ComparisonView data={comparison.data} briefId={briefId} />}
  </section>;
}

function ComparisonView({ data, briefId }: { data: Comparison; briefId: string }) {
  const [dialog, setDialog] = useState<{ action: "select" | "transfer" | "order"; candidate: SelectionComparison; prior?: Selection } | null>(null);
  const [sample, setSample] = useState<SelectionComparison | null>(null);
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const { finance_visible: finance } = data;
  const filtered = useAttentionFilter(data.candidates, (candidate) => !!candidate.attention);
  const candidates = filtered.rows;
  const explain = (item: Candidate, key: Criterion): ExplainRequest | undefined => {
    const metric = { tco: "tco_batch", unit: "tco_unit", margin: "margin_pct" }[key as "tco" | "unit" | "margin"];
    if (!finance || !metric) return;
    return { source: "new_products", metric, period: snapshotPeriod(item.economics?.rate_on),
      filters: { view: "quote", identity: briefId, candidate: item.candidate_id } };
  };
  const { left, right, alternatives } = selectedPair(candidates, first, second);
  const rows = new Map(candidates.map((item) => [
    item.candidate_id, new Map(criteria(item, finance).map((entry) => [entry.key, entry])),
  ]));
  const metrics = (Object.keys(t.metrics) as Criterion[]).filter((key) =>
    [...rows.values()].some((row) => row.has(key)));
  return <>
    <PageHeader level={2} title={t.comparison} subtitle="" />
    {data.target ? <TargetFacts target={data.target} /> : <p className="muted">{t.noTarget}</p>}
    {finance ? data.market_research_ref && <p className="muted">{t.internal}</p> : <p className="muted">{t.financeOnly}</p>}
    <AttentionFilter {...filtered.controls} />
    {candidates.length === 0 ? <p className="muted">{t.noComparison}</p> : <>
      <div className="pp2-wide" tabIndex={0} role="region" aria-label={t.comparisonLabel}>
        <table className="pp2-matrix">
          <colgroup>
            <col className="pp2-criterion" />
            {candidates.map((item) => <col key={item.candidate_id} />)}
          </colgroup>
          <thead><tr>
            <th scope="col">{t.comparisonLabel}</th>
            {candidates.map((item) => <th key={item.candidate_id} scope="col">{item.name}</th>)}
          </tr></thead>
          <tbody>
            <tr><th scope="row">{selectionCopy.sample}</th>{candidates.map((item) =>
              <td key={item.candidate_id}><SampleMetric item={item} /></td>)}</tr>
            <tr><th scope="row">{selectionCopy.conditions}</th>{candidates.map((item) =>
              <td key={item.candidate_id}><ConditionMetric item={item} /></td>)}</tr>
            {metrics.map((metric) => <tr key={metric}>
            <th scope="row">{t.metrics[metric]}</th>
            {candidates.map((item) => <td key={item.candidate_id} className={numeric.has(metric) ? "pp2-number" : undefined}><Metric entry={rows.get(item.candidate_id)?.get(metric)} request={explain(item, metric)} attention={metric === "margin" ? item.attention : undefined} /></td>)}
          </tr>)}
          </tbody>
        </table>
      </div>
      <div className="pp2-narrow stack">
        {right && <div className="pp2-fields pp2-candidate-pickers">
          <CandidatePicker label={t.firstCandidate} value={left.candidate_id} items={candidates} change={setFirst} />
          <CandidatePicker label={t.secondCandidate} value={right.candidate_id} items={alternatives} change={setSecond} />
        </div>}
        <dl className="pp2-metrics">
          <div><dt>{selectionCopy.sample}</dt><dd className={right ? "pp2-pair" : undefined}>
            <SampleMetric item={left} />{right && <SampleMetric item={right} />}
          </dd></div>
          <div><dt>{selectionCopy.conditions}</dt><dd className={right ? "pp2-pair" : undefined}>
            <ConditionMetric item={left} />{right && <ConditionMetric item={right} />}
          </dd></div>
          {metrics.map((metric) => <div key={metric}>
            <dt>{t.metrics[metric]}</dt>
            <dd className={right ? "pp2-pair" : undefined}>
              <Metric entry={rows.get(left.candidate_id)?.get(metric)} request={explain(left, metric)} attention={metric === "margin" ? left.attention : undefined} />
              {right && <Metric entry={rows.get(right.candidate_id)?.get(metric)} request={explain(right, metric)} attention={metric === "margin" ? right.attention : undefined} />}
            </dd>
          </div>)}
        </dl>
      </div>
      <div className="pp3-actions">
        {candidates.map((item) => {
          const entry = item.selection;
          if (!entry || (!entry.can_select && !entry.current.length)) return null;
          const selected = entry.current.some((current) => current.offer_id === entry.offer_id);
          return <div className="pp3-candidate-actions" key={item.candidate_id}>
            <strong>{item.name}</strong>
            <div className="pp3-selection-links">
              {entry.can_select && !selected &&
                <Button size="compact" onClick={() => setDialog({ action: "select", candidate: entry })}>{selectionCopy.select}</Button>}
              {entry.can_sample && <Button size="compact" onClick={() => setSample(entry)}>
                {entry.sample_id ? selectionCopy.newSample : selectionCopy.request}
              </Button>}
            </div>
            {entry.current.map((current) => <div className="pp3-selection-links" key={current.id}>
              <span>{selectionCopy.assignments[current.assignment]}</span>
              {!current.binding_id && !entry.draft_sku_id && <span className="muted">{selectionCopy.awaitSku}</span>}
              <SelectionLinks selection={current} evidence={entry.can_select || finance} onOrder={entry.can_select && current.offer_id === entry.offer_id
                ? () => setDialog({ action: "order", candidate: entry, prior: current }) : undefined} />
              {entry.can_select && entry.draft_sku_id && !current.binding_id && current.offer_id === entry.offer_id &&
                <Button size="compact" onClick={() => setDialog({ action: "transfer", candidate: entry, prior: current })}>
                  {selectionCopy.transfer}
                </Button>}
            </div>)}
          </div>;
        })}
      </div>
    </>}
    {dialog && <SelectionDialog {...dialog} briefId={briefId} target={data.target} close={() => setDialog(null)} />}
    {sample && <SampleRequestDialog entry={sample} briefId={briefId} close={() => setSample(null)} />}
  </>;
}

function CandidatePicker({ label, value, items, change }: {
  label: string; value: string; items: Candidate[]; change: (id: string) => void;
}) {
  return <Field label={label}>
    <select className="select" value={value} onChange={(event) => change(event.currentTarget.value)}>
      {items.map((item) => <option key={item.candidate_id} value={item.candidate_id}>{item.name}</option>)}
    </select>
  </Field>;
}

function Metric({ entry, request, attention }: { entry?: Projection; request?: ExplainRequest; attention?: Candidate["attention"] }) {
  return <div className="pp2-metric">
    <ExplainValue request={request} attention={attention}><span className={entry?.value ? undefined : "muted"}>{entry?.value ?? t.unavailable}</span></ExplainValue>
    {entry?.note && <small className="muted">{entry.note}</small>}
  </div>;
}

function SampleMetric({ item }: { item: Candidate }) {
  const metrics = selectionMetrics(item.selection);
  return <div className="pp2-metric">
    {item.selection?.sample_id && metrics.sample ? <a href={sampleHref(item.selection.sample_id)}>{metrics.sample}</a>
      : <span className="muted">{selectionCopy.noSample}</span>}
    {metrics.rating && <small>{metrics.rating}</small>}
  </div>;
}

function ConditionMetric({ item }: { item: Candidate }) {
  const { conditions } = selectionMetrics(item.selection);
  return <span className={conditions ? undefined : "muted"}>{conditions ?? selectionCopy.noConditions}</span>;
}
