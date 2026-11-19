import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp2 as t } from "../../i18n/pp2";
import { Field } from "../../ui/primitives";
import { result, State } from "./request";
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
    {comparison.data && <ComparisonView data={comparison.data} />}
  </section>;
}

function ComparisonView({ data }: { data: Comparison }) {
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const { candidates, finance_visible: finance } = data;
  const { left, right, alternatives } = selectedPair(candidates, first, second);
  const rows = new Map(candidates.map((item) => [
    item.candidate_id, new Map(criteria(item, finance).map((entry) => [entry.key, entry])),
  ]));
  const metrics = (Object.keys(t.metrics) as Criterion[]).filter((key) =>
    [...rows.values()].some((row) => row.has(key)));
  return <>
    {data.target ? <TargetFacts target={data.target} /> : <p className="muted">{t.noTarget}</p>}
    {finance ? data.market_research_ref && <p className="muted">{t.internal}</p> : <p className="muted">{t.financeOnly}</p>}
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
          <tbody>{metrics.map((metric) => <tr key={metric}>
            <th scope="row">{t.metrics[metric]}</th>
            {candidates.map((item) => <td key={item.candidate_id} className={numeric.has(metric) ? "pp2-number" : undefined}><Metric entry={rows.get(item.candidate_id)?.get(metric)} /></td>)}
          </tr>)}</tbody>
        </table>
      </div>
      <div className="pp2-narrow stack">
        {right && <div className="pp2-fields pp2-candidate-pickers">
          <CandidatePicker label={t.firstCandidate} value={left.candidate_id} items={candidates} change={setFirst} />
          <CandidatePicker label={t.secondCandidate} value={right.candidate_id} items={alternatives} change={setSecond} />
        </div>}
        <dl className="pp2-metrics">
          {metrics.map((metric) => <div key={metric}>
            <dt>{t.metrics[metric]}</dt>
            <dd className={right ? "pp2-pair" : undefined}>
              <Metric entry={rows.get(left.candidate_id)?.get(metric)} />
              {right && <Metric entry={rows.get(right.candidate_id)?.get(metric)} />}
            </dd>
          </div>)}
        </dl>
      </div>
    </>}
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

function Metric({ entry }: { entry?: Projection }) {
  return <div className="pp2-metric">
    <span className={entry?.value ? undefined : "muted"}>{entry?.value ?? t.unavailable}</span>
    {entry?.note && <small className="muted">{entry.note}</small>}
  </div>;
}
