import { useId, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { t as ideas } from "./copy";
import { pp3 as t } from "../../i18n/pp3";
import { date, formatMoney } from "../../lib/format";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Field, PageHeader } from "../../ui/primitives";
import { committeeKey } from "./committee/model";
import { result, State } from "./request";
import { formText, root, queryKey, today } from "./supplier-offer-model";
import { sampleHref, trialOrderHref, type Sample, type SampleCommand, type SelectionComparison } from "./supplier-selection-model";
import { record, rows, text } from "../../ui/Operations";
import { withoutLabel } from "./supplier-research-model";
import "./supplier-selection.css";

export const samplesKey = ["supplier-research-samples"] as const;
export const sampleKey = (id: string) => ["supplier-research-sample", id] as const;

export function SampleRequestDialog({ entry, briefId, close }: { entry: SelectionComparison; briefId: string; close: () => void }) {
  const cache = useQueryClient();
  const formId = useId();
  const [requestKey] = useState(() => crypto.randomUUID());
  const create = useMutation({
    mutationFn: (form: FormData) => result(api.POST(`${root}/samples`, {
      body: { offer_id: entry.offer_id, expected_version: entry.offer_version, request_key: requestKey,
        kind: formText(form, "kind") === "trial" ? "trial" : "sample", quantity: Number(formText(form, "quantity")),
        amount: formText(form, "amount").replace(",", "."), due_on: formText(form, "due"), note: formText(form, "note") },
    })),
    onSuccess: (sample) => {
      cache.setQueryData(sampleKey(sample.id), sample);
      void cache.invalidateQueries({ queryKey: queryKey(briefId) });
      void cache.invalidateQueries({ queryKey: samplesKey });
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    create.mutate(new FormData(event.currentTarget));
  }
  return <Dialog open onOpenChange={(open) => { if (!open) close(); }} title={t.sampleRequest} description={t.requestDescription}>
    {create.data ? <div className="stack" role="status">
      <strong>{t.states[create.data.status]}</strong>
      {!create.data.funded && <p>{create.data.kind === "trial" ? t.waitingTrial : t.waitingBudget}</p>}
      <a href={sampleHref(create.data.id)}>{t.samples}</a>
    </div> : <div className="stack pp3-dialog" data-pp3="sample-request">
      <PageHeader level={2} title={t.request} subtitle="" action={<Button form={formId} type="submit" variant="primary" disabled={create.isPending}>{t.submit}</Button>} />
      <form id={formId} className="stack" onSubmit={submit}>
        <Field label={t.kind}><select name="kind">
          {Object.entries(t.kinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></Field>
        <div className="pp3-fields">
          <Field label={t.quantity}><input name="quantity" type="number" min={1} max={10000} required /></Field>
          <Field label={t.amount}><input name="amount" type="number" min={0} step="0.01" required /></Field>
          <Field label={t.due}><input name="due" type="date" min={today()} required /></Field>
        </div>
        <Field label={t.note}><textarea name="note" maxLength={2000} /></Field>
      </form>
      <State pending={create.isPending} error={create.error} retry={() => { if (create.variables) create.mutate(create.variables); }} />
    </div>}
  </Dialog>;
}

export function SupplierResearchSampleList() {
  const listing = useQuery({ queryKey: samplesKey, queryFn: () => result(api.GET(`${root}/samples`)), retry: false });
  return <Card title={t.ideaSamples}>
    <p className="muted">{ideas.ideaSamples}</p>
    <State pending={listing.isPending} error={listing.error} retry={() => void listing.refetch()} />
    {listing.data && (listing.data.length ? <ul className="stack pp3-samples">
      {listing.data.map((sample) => <li key={sample.id}>
        <a href={sampleHref(sample.id)}>{sample.name}</a>
        {" · "}{t.kinds[sample.kind]}{" · "}{t.states[sample.status]}{" · "}{date(sample.due_on)}
      </li>)}
    </ul> : <p className="muted">{t.noIdeaSamples}</p>)}
  </Card>;
}

export function SupplierResearchSample({ identity }: { identity: string }) {
  const sample = useQuery({
    queryKey: sampleKey(identity),
    queryFn: () => result(api.GET(`${root}/samples/{identity}`, { params: { path: { identity } } })),
    retry: false,
  });
  return <div className="stack dashboard-gap pp3-samples" data-pp3="sample">
    <PageHeader level={2} title={t.samples} subtitle="" />
    <State pending={sample.isPending} error={sample.error} retry={() => void sample.refetch()} />
    {sample.data && <SampleCard sample={sample.data} />}
  </div>;
}

function SampleCard({ sample }: { sample: Sample }) {
  const [action, setAction] = useState<SampleCommand["action"] | null>(null);
  const actions = sample.actions.filter((value): value is SampleCommand["action"] => Object.hasOwn(t.actions, value));
  return <Card title={sample.name}>
    <div className="stack">
      <div className="pp3-selection-links">
        <strong>{t.kinds[sample.kind]} · {t.states[sample.status]}</strong>
        <span>{sample.quantity} шт.</span>
        <span>{t.due} · {date(sample.due_on)}</span>
        {sample.amount != null && <span>{t.costShort} · {formatMoney(Number(sample.amount))}</span>}
        {sample.tracking && <span>{t.trackShort} · {withoutLabel(sample.tracking, t.trackShort)}</span>}
        {sample.lot && <span>{t.lot} · {withoutLabel(sample.lot, t.lot)}</span>}
      </div>
      {!sample.funded && <p className="muted">{sample.kind === "sample" ? t.waitingBudget : t.waitingTrial}</p>}
      {sample.trial_order && <a href={trialOrderHref(sample.id)}>{t.orders}</a>}
      {sample.order_id && <a href={`/supply?tab=orders&selected=${encodeURIComponent(sample.order_id)}`}>{t.ordered}</a>}
      {sample.kind === "trial" && !sample.trial_order && !sample.order_id && (sample.reviewers?.length ?? 0) > 0 &&
        <p className="muted">{actions.includes("prepare_trial") ? t.waitTrialSetup : t.waitTrialSku}</p>}
      {sample.quality_name || sample.taster_names.length ? <div className="pp3-selection-links">
        {sample.quality_name && <span>{t.quality} · {sample.quality_name}</span>}
        {sample.taster_names.length > 0 && <span>{t.tasters} · {sample.taster_names.join(", ")}</span>}
      </div> : <small className="muted">{t.noReviewers}</small>}
      <dl className="pp3-checklist">
        {(Object.keys(t.criteria) as (keyof typeof t.criteria)[]).map((criterion) => {
          const score = sample.scores.find((item) => item.criterion === criterion);
          return <div key={criterion}><dt>{t.criteria[criterion]}</dt>
            <dd>{score ? `${score.score}/5 · ${score.comment}` : <span className="muted">—</span>}</dd></div>;
        })}
      </dl>
      <small>{sample.reason || t.noReason}</small>
      <div className="pp3-selection-links">
        {actions.map((value) => <Button key={value} size="compact" onClick={() => setAction(value)}>{t.actions[value]}</Button>)}
      </div>
    </div>
    {action && <SampleEditor sample={sample} action={action} close={() => setAction(null)} />}
  </Card>;
}

function SampleEditor({ sample, action, close }: { sample: Sample; action: SampleCommand["action"]; close: () => void }) {
  const formId = useId();
  const cache = useQueryClient();
  const [requestKey] = useState(() => crypto.randomUUID());
  const [linkExisting, setLinkExisting] = useState(() => Boolean(sample.matches?.length));
  const suppliers = useQuery({
    queryKey: ["pp3-supplier-directory"], enabled: action === "prepare_trial" && linkExisting,
    queryFn: () => result(api.GET("/v3/supply/procurement/suppliers")),
  });
  const save = useMutation({
    mutationFn: (form: FormData) => result(api.POST(`${root}/samples/{identity}/commands`, {
      params: { path: { identity: sample.id } }, body: {
        action, request_key: requestKey, expected_version: sample.version,
        quality_id: formText(form, "quality") || null, tasters: form.getAll("tasters").map(String),
        ...(action === "prepare_trial" && (linkExisting
          ? { supplier_id: formText(form, "supplier") }
          : { card: { name: formText(form, "name"), country: formText(form, "country"), legal_id: formText(form, "registration") } })),
        tracking: formText(form, "tracking"), lot: formText(form, "lot"), reason: formText(form, "reason"),
        scores: action === "evaluate" ? (sample.review_criteria ?? []).map((criterion) => ({
          criterion, score: Number(formText(form, `score-${criterion}`)), comment: formText(form, `comment-${criterion}`),
        })) : [],
      },
    })),
    onSuccess: (value) => {
      cache.setQueryData(sampleKey(sample.id), value);
      void cache.invalidateQueries({ queryKey: ["supplier-offers"] });
      void cache.invalidateQueries({ queryKey: samplesKey });
      void cache.invalidateQueries({ queryKey: committeeKey });
      close();
    },
  });
  return <Dialog open onOpenChange={(open) => { if (!open) close(); }} title={t.actions[action]}
    description={`${sample.name} · ${t.states[sample.status]}`}>
    <div className="stack pp3-dialog" data-pp3="sample-editor">
      <PageHeader level={2} title={action === "evaluate" ? t.checklist : t.kinds[sample.kind]}
        subtitle="" action={<Button form={formId} variant="primary" type="submit" disabled={save.isPending}>{t.submit}</Button>} />
      <form className="stack" id={formId} onSubmit={(event) => {
        event.preventDefault();
        save.mutate(new FormData(event.currentTarget));
      }}>
        {action === "prepare_trial" && <>
          <Field label={t.method}><select value={linkExisting ? "existing" : "create"}
            onChange={(event) => setLinkExisting(event.target.value === "existing")}>
            <option value="existing">{t.existing}</option><option value="create">{t.createCard}</option>
          </select></Field>
          {linkExisting ? <Field label={t.selectExisting}><select name="supplier" required defaultValue="">
            <option value="">{t.choose}</option>
            {rows(record(suppliers.data?.data).items).filter((row) => row.status !== "blocked").map((row) =>
              <option key={text(row.id)} value={text(row.id)}>{text(row.name)}</option>)}
          </select></Field> : <div className="pp3-fields">
            <Field label={t.name}><input name="name" required minLength={3} maxLength={200} defaultValue={sample.suggested_card?.name} /></Field>
            <Field label={t.country}><input name="country" required minLength={2} maxLength={100} defaultValue={sample.suggested_card?.country} /></Field>
            <Field label={t.registration}><input name="registration" maxLength={80} defaultValue={sample.suggested_card?.legal_id} /></Field>
          </div>}
        </>}
        {action === "assign" && <>
          <Field label={t.quality}>
            <select defaultValue={sample.quality_id ?? ""} name="quality" required>
              <option value="">{t.choose}</option>
              {[...(sample.reviewers ?? [])].sort((a, b) => Number(b.quality) - Number(a.quality)).map((person) =>
                <option key={person.id} value={person.id}>{person.name}</option>)}
            </select>
          </Field>
          <fieldset className="pp3-people"><legend>{t.tasters}</legend>
            {sample.reviewers?.map((person) => <label className="row" key={person.id}>
              <input type="checkbox" name="tasters" value={person.id} defaultChecked={sample.tasters.includes(person.id)} />{person.name}
            </label>)}
          </fieldset>
        </>}
        {action === "shipped" && <Field label={t.tracking}><input name="tracking" required minLength={3} maxLength={200} /></Field>}
        {action === "received" && <Field label={t.lot}><input name="lot" required minLength={2} maxLength={200} /></Field>}
        {(action === "accepted" || action === "rejected") &&
          <Field label={t.note}><textarea name="reason" required minLength={3} maxLength={2000} /></Field>}
        {action === "evaluate" && sample.review_criteria?.map((criterion) => <fieldset className="pp3-score" key={criterion}>
          <legend>{t.criteria[criterion]}</legend>
          <Field label={t.score}><select name={`score-${criterion}`} defaultValue="5">
            {[1, 2, 3, 4, 5].map((value) => <option key={value}>{value}</option>)}
          </select></Field>
          <Field label={t.comment}><input name={`comment-${criterion}`} required minLength={3} maxLength={2000} /></Field>
        </fieldset>)}
      </form>
      <State pending={save.isPending} error={save.error} retry={() => { if (save.variables) save.mutate(save.variables); }} />
    </div>
  </Dialog>;
}
