import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useRef, useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp2 as t } from "../../i18n/pp2";
import { date, formatMoney } from "../../lib/format";
import type { Me } from "../../shell/model";
import { encodedFile, saveBlob, validFile } from "../../ui/Attachments";
import { Badge, Button, Field, FileInput, Input } from "../../ui/primitives";
import { result } from "./request";
import {
  combineDraft, formDecimal, formInteger, formText, optionalText, quoteTypes, root, today,
  type Basis, type FinanceInput, type Offer, type QuoteField, type QuoteTerms, type Tier,
  type TierField,
} from "./supplier-offer-model";
import { canManageOffers, canReviewOfferFinance, JobStatus, MutationIssue, useOfferJob } from "./supplier-offer-ui";

type Line = NonNullable<Offer["document"]>["lines"][number];
type CostKey = keyof FinanceInput["costs"];
type Cost = FinanceInput["costs"][CostKey];
type Currency = NonNullable<Tier["currency"]>;
const quoteFields = Object.keys(t.fields) as QuoteField[];
const tierFields = Object.keys(t.tiers) as TierField[];
const costKeys = Object.keys(t.costs) as CostKey[];
const overlapKeys = Object.keys(t.overlapChoices) as NonNullable<FinanceInput["replaces_ir23"]>;
const integerFields = new Set<string>(["quantity", "quantity_to", "moq", "multiple", "units_per_pack", "lead_days", "capacity_units"]);
const decimalFields = new Set<string>(["unit_price", "prepayment_pct"]);
const options = {
  price_unit: Object.entries(t.unit),
  open_ended: [["true", t.unlimited]],
};
const manual: Basis = { kind: "manual" };

export function OfferRevision({ offer, me, active, aiEnabled, linkedJob, refresh }: {
  offer: Offer; me: Me; active: boolean; aiEnabled: boolean; linkedJob: string | null; refresh: () => Promise<void>;
}) {
  const editable = active && offer.status === "draft" && canManageOffers(me);
  const finance = canReviewOfferFinance(me);
  const canExtract = editable && Boolean(offer.document?.lines.length);
  const availability = useAIAvailability("supplier_quote_extract", t.aiQuote, canExtract);
  const [jobId, setJobId] = useState(linkedJob);
  const job = useOfferJob(jobId);
  const path = { identity: offer.id };
  const extract = useMutation({
    mutationFn: () => result(api.POST(`${root}/offers/{identity}/extract`, {
      params: { path }, body: { expected_version: offer.version, request_key: crypto.randomUUID() },
    })),
    onSuccess: (answer) => {
      setJobId(answer.job_id ?? null);
      if (!answer.enabled) void refresh();
    },
  });
  return <div className="stack">
    <div className="pp1-actions">
      <Badge>{t.offerStatus[offer.status]}</Badge>
      {offer.confirmed_at && <span className="muted">{date(offer.confirmed_at)}</span>}
    </div>
    <OfferDocument offer={offer} editable={editable} refresh={refresh} />
    {canExtract && <div className="pp1-actions">
      <Button onClick={() => extract.mutate()} disabled={!aiEnabled || !availability.available || extract.isPending ||
        job.data?.status === "queued" || job.data?.status === "running"}>{t.aiQuote}</Button>
      <AIAvailabilityNotice availability={availability} />
      <JobStatus job={job} />
      <MutationIssue error={extract.error} />
    </div>}
    {editable ? <QuoteEditor offer={offer} proposal={job.data?.quote ?? null} refresh={refresh} />
      : <QuoteReview offer={offer} />}
    {finance ? <section aria-label={t.finance} className="pp1-group">
      <h4>{t.finance}</h4>
      {offer.finance ? <FinanceReview offer={offer} /> : <>
        {offer.status === "confirmed" && active && me.permissions.includes("finance.write") && offer.terms.tiers?.some((tier) => tier.currency)
          ? <FinanceForm offer={offer} refresh={refresh} /> : <p className="muted">{t.financeNeedsTerms}</p>}
      </>}
    </section> : <p className="muted">{t.financeOnly}</p>}
  </div>;
}

function OfferDocument({ offer, editable, refresh }: { offer: Offer; editable: boolean; refresh: () => Promise<void> }) {
  const path = { identity: offer.id };
  const doc = offer.document;
  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (!validFile(file, quoteTypes)) throw new Error(t.uploadInvalid);
      return result(api.POST(`${root}/offers/{identity}/attachments`, {
        params: { path }, body: { file_name: file.name, mime_type: file.type, object_version: offer.version,
          content_base64: await encodedFile(file), note: "" },
      }));
    },
    onSuccess: refresh,
  });
  const download = useMutation({
    mutationFn: async () => {
      const { data, response } = await api.GET(`${root}/offers/{identity}/attachments/download`, { params: { path }, parseAs: "blob" });
      if (!response.ok || !data) throw new Error(t.downloadFailed);
      saveBlob(data, doc!.file_name);
    },
  });
  if (!doc && editable) return <div className="stack">
    <FileInput label={t.upload} hint={t.uploadHint} accept=".pdf,.txt,application/pdf,text/plain"
      disabled={upload.isPending} onFileChange={(file) => { if (file) upload.mutate(file); }} />
    <MutationIssue error={upload.error} />
  </div>;
  if (!doc) return null;
  return <section className="stack pp2-surface" aria-label={t.fragments}>
    <div className="pp1-actions">
      <span>{doc.file_name}</span>
      <Button variant="secondary" disabled={download.isPending} onClick={() => download.mutate()}>{t.download}</Button>
    </div>
    <MutationIssue error={download.error} />
    {doc.reason && <p className="muted">{doc.reason}</p>}
    {doc.lines.length > 0 && <details>
      <summary>{t.fragments}</summary>
      <ul className="pp2-fragments">
        {doc.lines.map((line) => <li key={`${line.page}:${line.line}`}>
          <span className="muted">{t.fragment(line.page, line.line)}</span>
          <span>{line.text}</span>
        </li>)}
      </ul>
    </details>}
  </section>;
}

function scalar(form: FormData, name: string, key: string) {
  if (integerFields.has(key)) return formInteger(form, name);
  if (decimalFields.has(key)) return formDecimal(form, name);
  const value = optionalText(form, name);
  if (key === "open_ended") return value ? true : null;
  return key === "currency" ? value?.toUpperCase() ?? null : value;
}

function termsFrom(form: FormData, ids: string[]): QuoteTerms {
  const basis: Record<string, Basis> = {};
  function value(name: string, key: string, path: string) {
    const data = scalar(form, name, key);
    if (data !== null) basis[path] = formText(form, name + ".kind") === "fragment"
      ? { kind: "fragment", page: Number(formText(form, name + ".page")), line: Number(formText(form, name + ".line")) }
      : manual;
    return data;
  }
  const terms: QuoteTerms = Object.fromEntries(quoteFields.map((key) => [key, value(key, key, key)]));
  terms.tiers = ids.map((id, index) => Object.fromEntries(tierFields.map((key) => [
    key, value(`${id}.${key}`, key, `tiers.${index}.${key}`),
  ])));
  terms.basis = basis;
  return terms;
}

function SourcedField({ label, name, field, value, basis, lines }: {
  label: string; name: string; field: QuoteField | TierField;
  value: string | number | boolean | null | undefined; basis?: Basis; lines: Line[];
}) {
  const [kind, setKind] = useState(basis?.kind ?? "manual");
  const [page, setPage] = useState(basis?.kind === "fragment" ? String(basis.page) : "");
  const [line, setLine] = useState(basis?.kind === "fragment" ? String(basis.line) : "");
  const choices = field === "open_ended" || field === "price_unit" ? options[field] : undefined;
  const integer = integerFields.has(field);
  const selected = kind === "fragment" ? lines.find((item) => item.page === Number(page) && item.line === Number(line)) : undefined;
  return <div className="pp2-field">
    {choices ? <Field label={label}>
      <select className="select" name={name} defaultValue={String(value ?? "")}>
        <option value="">{t.unavailable}</option>
        {choices.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </Field> : <Input name={name} label={label} defaultValue={String(value ?? "")}
      type={integer ? "number" : field === "valid_until" ? "date" : "text"}
      min={field === "lead_days" ? 0 : 1} max={field === "lead_days" ? 3650 : 1e9}
      inputMode={decimalFields.has(field) ? "decimal" : undefined}
      maxLength={field === "currency" ? 3 : 500} step={integer ? 1 : undefined} />}
    {lines.length ? <div className="pp2-basis">
      <Field label={t.basisFor(label)}>
        <select name={name + ".kind"} value={kind} className="select"
          onChange={(e) => setKind(e.currentTarget.value === "fragment" ? "fragment" : "manual")}>
          <option value="manual">{t.manual}</option>
          <option value="fragment">{t.fromFragment}</option>
        </select>
      </Field>
      {kind === "fragment" && <>
        <div className="pp2-fields">
          <Input type="number" min={1} name={name + ".page"} label={t.pageFor(label)}
            value={page} onChange={(event) => setPage(event.currentTarget.value)} required />
          <Input type="number" min={1} name={name + ".line"} label={t.lineFor(label)}
            value={line} onChange={(event) => setLine(event.currentTarget.value)} required />
        </div>
        {selected && <p className="pp2-evidence">{selected.text}</p>}
      </>}
    </div> : null}
  </div>;
}

function QuoteEditor({ offer, proposal, refresh }: {
  offer: Offer; proposal: { terms: QuoteTerms; missing?: string[]; conflicts?: string[] } | null;
  refresh: () => Promise<void>;
}) {
  const [terms, setTerms] = useState(offer.terms);
  const [generation, setGeneration] = useState(0);
  const [tierRows, setTierRows] = useState(() => (terms.tiers ?? []).map((_, initialIndex) => ({
    id: crypto.randomUUID(), initialIndex,
  })));
  const tiers = tierRows.map(({ id }) => id);
  const [saved, setSaved] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const path = { identity: offer.id };
  const save = useMutation({
    mutationFn: async ({ data, confirm }: { data: FormData; confirm: boolean }) => {
      const edited = await result(api.PATCH(`${root}/offers/{identity}`, {
        params: { path }, body: { expected_version: offer.version, source: optionalText(data, "source"),
          terms: termsFrom(data, tiers) },
      }));
      if (confirm) await result(api.POST(`${root}/offers/{identity}/confirm`, {
        params: { path }, body: { expected_version: edited.version },
      }));
      return confirm;
    },
    onSuccess: (confirm) => setSaved(!confirm),
    onSettled: refresh,
  });
  const lines = offer.document?.lines ?? [];
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const confirm = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "confirm";
    save.mutate({ data: new FormData(e.currentTarget), confirm });
  }
  function apply() {
    if (!form.current || !proposal) return;
    const merged = combineDraft(termsFrom(new FormData(form.current), tiers), proposal.terms);
    setTerms(merged);
    setTierRows((merged.tiers ?? []).map((_, initialIndex) => ({
      id: tiers[initialIndex] ?? crypto.randomUUID(), initialIndex,
    })));
    setGeneration((version) => version + 1);
  }
  return <form className="stack" ref={form} onSubmit={submit} onChange={() => setSaved(false)}>
    {proposal && <div className="stack pp2-surface">
      <Button type="button" onClick={apply}>{t.aiApply}</Button>
      {[...proposal.missing ?? [], ...proposal.conflicts ?? []].map((text, i) => <p key={i} className="muted">{text}</p>)}
    </div>}
    <Input name="source" label={t.source} defaultValue={offer.source ?? ""} maxLength={500} />
    <div className="stack" key={generation}>
      <h4>{t.terms}</h4>
      <div className="pp2-fields">
        {quoteFields.map((key) => <SourcedField key={key} name={key} field={key} label={t.fields[key]}
          value={terms[key]} basis={terms.basis?.[key]} lines={lines} />)}
      </div>
      {tierRows.map(({ id, initialIndex }, index) => <fieldset key={id} className="pp2-surface stack">
        <legend>{t.tier} {index + 1}</legend>
        <div className="pp2-fields">
          {tierFields.map((key) => <SourcedField key={key} name={`${id}.${key}`} field={key} label={t.tiers[key]}
            value={terms.tiers?.[initialIndex]?.[key]} basis={terms.basis?.[`tiers.${initialIndex}.${key}`]} lines={lines} />)}
        </div>
        <Button type="button" variant="ghost" onClick={() => setTierRows((rows) => rows.filter((row) => row.id !== id))}>
          {t.removeTier}
        </Button>
      </fieldset>)}
    </div>
    <MutationIssue error={save.error} />
    {saved && <p role="status" className="muted">{t.saved}</p>}
    <div className="pp1-actions">
      <Button type="button" disabled={tiers.length >= 20} onClick={() => setTierRows((rows) => [...rows, { id: crypto.randomUUID(), initialIndex: -1 }])}>{t.addTier}</Button>
      <Button type="submit" disabled={save.isPending}>{t.save}</Button>
      <Button type="submit" value="confirm" variant="primary" disabled={save.isPending}>{t.confirm}</Button>
    </div>
  </form>;
}

function QuoteReview({ offer }: { offer: Offer }) {
  const values = offer.terms;
  const lineMap = new Map(offer.document?.lines.map((line) => [`${line.page}:${line.line}`, line.text]));
  const field = (label: string, key: string, value: string | number | boolean | null | undefined) => {
    if (value == null) return null;
    const basis = values.basis?.[key];
    return <div key={key}>
      <dt className="muted">{label}</dt>
      <dd>
        {String(value)}
        <small className="muted">{basis?.kind === "fragment" ? t.fragment(basis.page, basis.line) : t.manual}</small>
        {basis?.kind === "fragment" && <span className="pp2-evidence">{lineMap.get(`${basis.page}:${basis.line}`)}</span>}
      </dd>
    </div>;
  };
  return <div className="stack">
    {offer.source && <p>{offer.source}</p>}
    <dl className="pp1-facts">
      {quoteFields.map((key) => {
        const v = values[key];
        const display = key === "price_unit" && values.price_unit ? t.unit[values.price_unit]
          : key === "valid_until" && values.valid_until ? date(values.valid_until) : v;
        return field(t.fields[key], key, display);
      })}
    </dl>
    {values.tiers?.map((tier, index) => <div key={index} className="pp2-surface">
      <h4>{t.tier} {index + 1}</h4>
      <dl className="pp1-facts">{tierFields.map((key) => field(t.tiers[key], `tiers.${index}.${key}`,
        key === "open_ended" ? tier.open_ended ? t.unlimited : null :
          key === "unit_price" && tier.currency === "RUB" && tier.unit_price != null ? formatMoney(Number(tier.unit_price)) : tier[key]))}</dl>
    </div>)}
  </div>;
}

function CostForm({ code }: { code: CostKey }) {
  const [treatment, setTreatment] = useState("");
  return <fieldset className="pp2-surface stack">
    <legend>{t.costs[code]}</legend>
    <Field label={t.costTreatment}>
      <select className="select" name={code + ".treatment"} required value={treatment} onChange={(e) => setTreatment(e.currentTarget.value)}>
        <option value="" disabled>{t.choose}</option>
        {Object.entries(t.treatment).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </Field>
    {treatment === "add" && <Input label={t.costAmount} name={code + ".amount"} required inputMode="decimal" />}
    <Input label={t.costBasis} name={code + ".basis"} required maxLength={500} />
  </fieldset>;
}

function FinanceForm({ offer, refresh }: { offer: Offer; refresh: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const currencies = [...new Set(offer.terms.tiers?.map((tier) => tier.currency).filter((code): code is Currency => code != null))];
  const finance = useMutation({
    mutationFn: (form: FormData) => {
      const inputs: FinanceInput = {
        currency: formText(form, "currency") as Currency,
        rate: formDecimal(form, "rate") ?? "", rate_on: formText(form, "rateOn"), rate_source: formText(form, "rateSource"),
        price_includes_vat: formText(form, "vat") === "yes", vat_pct: formDecimal(form, "vatRate") ?? "",
        tax_basis: formText(form, "taxBasis"), tax_version: formText(form, "taxVersion"),
        costs: Object.fromEntries(costKeys.map((key) => [key, {
          treatment: formText(form, key + ".treatment") as Cost["treatment"],
          amount_rub: formDecimal(form, key + ".amount"), basis: formText(form, key + ".basis"),
        }])) as FinanceInput["costs"],
        replaces_ir23: overlapKeys.filter((key) => form.has(key)),
      };
      return result(api.POST(`${root}/offers/{identity}/finance`, {
        params: { path: { identity: offer.id } }, body: { expected_version: offer.version, inputs },
      }));
    },
    onSuccess: refresh,
  });
  if (!open) return <Button onClick={() => setOpen(true)}>{t.financeOpen}</Button>;
  return <form className="stack" onSubmit={(event) => { event.preventDefault(); finance.mutate(new FormData(event.currentTarget)); }}>
    <div className="pp2-fields">
      <Field label={t.rateCurrency}>
        <select className="select" name="currency" defaultValue={currencies[0]} required>
          {currencies.map((code) => <option key={code} value={code}>{code}</option>)}
        </select>
      </Field>
      <Input label={t.rate} name="rate" defaultValue={currencies.length === 1 && currencies[0] === "RUB" ? "1" : ""}
        required inputMode="decimal" />
      <Input label={t.rateOn} name="rateOn" type="date" max={today()} required />
      <Input label={t.rateSource} name="rateSource" required maxLength={500} />
      <Field label={t.vatInPrice}>
        <select className="select" name="vat" required defaultValue="">
          <option value="" disabled>{t.choose}</option>
          <option value="yes">{t.yes}</option><option value="no">{t.no}</option>
        </select>
      </Field>
      <Input label={t.vatRate} name="vatRate" required inputMode="decimal" />
      <Input label={t.taxBasis} name="taxBasis" required maxLength={500} />
      <Input label={t.taxVersion} name="taxVersion" required maxLength={500} />
    </div>
    <p className="muted">{t.costHint}</p>
    <div className="pp2-fields">
      {costKeys.map((key) => <CostForm key={key} code={key} />)}
    </div>
    <fieldset className="stack pp2-surface">
      <legend>{t.overlap}</legend>
      {overlapKeys.map((key) => <label key={key} className="pp2-check"><input name={key} type="checkbox" />{t.overlapChoices[key]}</label>)}
    </fieldset>
    <MutationIssue error={finance.error} />
    <div className="pp1-actions">
      <Button type="submit" variant="primary" disabled={finance.isPending}>{t.financeConfirm}</Button>
      <Button type="button" variant="ghost" onClick={() => setOpen(false)}>{t.cancelEdit}</Button>
    </div>
  </form>;
}

function FinanceReview({ offer }: { offer: Offer }) {
  const inputs = offer.finance!;
  return <div className="stack">
    <p className="muted">{t.financeDone} · {date(offer.finance_at)}</p>
    <p>{inputs.rate} ₽/{inputs.currency} · {date(inputs.rate_on)} · {inputs.rate_source}</p>
    <p>{inputs.tax_version} · {inputs.tax_basis}</p>
    <dl className="pp1-facts">
      {costKeys.map((key) => <div key={key}>
        <dt>{t.costs[key]}</dt>
        <dd>{inputs.costs[key].amount_rub != null ? formatMoney(Number(inputs.costs[key].amount_rub)) : t.treatment[inputs.costs[key].treatment]}
          <small className="muted">{inputs.costs[key].basis}</small>
        </dd>
      </div>)}
    </dl>
  </div>;
}
