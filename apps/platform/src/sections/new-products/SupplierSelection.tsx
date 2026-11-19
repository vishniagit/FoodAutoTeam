import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp3 as t } from "../../i18n/pp3";
import { record, rows, text } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Field, PageHeader } from "../../ui/primitives";
import { date } from "../../lib/format";
import { committeeKey } from "./committee/model";
import { result, State } from "./request";
import { root, queryKey, type Target } from "./supplier-offer-model";
import { previewFacts, sampleHref, selectionOrderHref, type Preview, type Selection, type SelectionComparison,
  type SelectionInput } from "./supplier-selection-model";

type Action = "select" | "transfer" | "order";
type Method = "suggested" | "existing" | "create";

export function SelectionLinks({ selection, onOrder, evidence }: { selection: Selection; onOrder?: () => void; evidence?: boolean }) {
  return <div className="pp3-selection-links">
    {selection.sample_id && <a href={sampleHref(selection.sample_id)}>{t.samples}</a>}
    {evidence && <a href={`/new-products?${new URLSearchParams({
      kind: "idea", selected: selection.idea_id, supplierRFQ: selection.idea_rfq_id, supplierOffer: selection.offer_id,
    })}`}>{t.sourceRfq}</a>}
    {selection.sku_id && <a href={`/products/${encodeURIComponent(selection.sku_id)}`}>{t.sku}</a>}
    {onOrder && selection.binding_id && selection.assignment === "primary" &&
      <Button size="compact" onClick={onOrder}>{t.orderPreview}</Button>}
  </div>;
}

export function SelectionDialog({ candidate, action, prior, briefId, target, close }: {
  candidate: SelectionComparison; action: Action; prior?: Selection; briefId: string;
  target: Target | null | undefined; close: () => void;
}) {
  const cache = useQueryClient();
  const [assignment, setAssignment] = useState<Selection["assignment"]>(prior?.assignment ?? "primary");
  const [method, setMethod] = useState<Method>(prior ? "existing" : "suggested");
  const [supplier, setSupplier] = useState(prior?.supplier_id ?? "");
  const [card, setCard] = useState({ name: "", country: "", legal_id: "" });
  const [reason, setReason] = useState("");
  const sample = prior?.sample_id ?? candidate.sample_id ?? "";
  const [orderTarget, setTarget] = useState(target);
  const [cost, setCost] = useState("");
  const [orderChanged, setOrderChanged] = useState(false);
  const [checked, setChecked] = useState<{ body: SelectionInput; data: Preview } | null>(null);
  const [saved, setSaved] = useState<Selection | null>(null);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [matches, setMatches] = useState<Preview["matches"]>([]);
  const directory = useQuery({
    queryKey: ["pp3-supplier-directory"],
    enabled: action === "select" && method === "existing",
    queryFn: () => result(api.GET("/v3/supply/procurement/suppliers")),
  });
  const supplierOptions = new Map(matches.map((item) => [item.id, item]));
  for (const row of rows(record(directory.data?.data).items)) {
    const id = text(row.id, "");
    if (id && !supplierOptions.has(id)) supplierOptions.set(id, {
      id, name: text(row.name), country: text(row.country), reason: "name", blocked: row.status === "blocked",
    });
  }
  const read = useMutation({
    mutationFn: (body: SelectionInput) => result(api.POST(`${root}/selections/preview`, { body })),
    onSuccess: (data, body) => {
      setChecked({ body, data });
      setMatches(data.matches);
      if (data.card && !card.name) setCard({ ...data.card, legal_id: data.card.legal_id ?? "" });
      setKey(crypto.randomUUID());
    },
  });
  const apply = useMutation({
    mutationFn: () => {
      if (!checked) throw new Error(t.check);
      return result(api.POST(`${root}/selections`, {
        body: { ...checked.body, action, fingerprint: checked.data.fingerprint, request_key: key },
      }));
    },
    onSuccess: (selection) => {
      setSaved(selection);
      void cache.invalidateQueries({ queryKey: queryKey(briefId) });
      void cache.invalidateQueries({ queryKey: committeeKey });
    },
  });
  const clear = () => { setChecked(null); apply.reset(); read.reset(); };
  function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    read.mutate({
      offer_id: candidate.offer_id, idea_id: candidate.idea_id, expected_version: candidate.idea_version,
      assignment, action, reason, sample_id: sample || null,
      supplier_id: method === "existing" ? supplier || null : null,
      card: method === "create" ? card : null,
      target: action === "order" && orderTarget ? orderTarget : null,
      unit_cost: action === "order" && cost ? cost.replace(",", ".") : null,
    });
  }
  const facts = checked ? previewFacts(checked.data) : null;
  const title = action === "transfer" ? t.transfer : action === "order" ? t.orderPreview : t.preview;
  return <Dialog open onOpenChange={(open) => { if (!open) close(); }} title={title}
    description={action === "order" ? t.orderDescription : t.previewDescription}>
    <div className="stack pp3-dialog" data-pp3="preview">
      {saved ? <div className="stack" role="status">
        <strong>{t.saved} · {saved.name}</strong>
        {!saved.sku_id && <small>{t.awaitSku}</small>}
        <SelectionLinks selection={saved} evidence />
      </div> : <>
        <form className="stack" onSubmit={inspect}>
          {action === "select" && <>
            <Field label={t.assignment}>
              <select value={assignment} onChange={(event) => { setAssignment(event.target.value === "reserve" ? "reserve" : "primary"); clear(); }}>
                {Object.entries(t.assignments).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </Field>
            <Field label={t.method}>
              <select value={method} onChange={(event) => {
                const value = event.target.value;
                setMethod(value === "existing" || value === "create" ? value : "suggested"); clear();
              }}>
                <option value="suggested">{t.suggested}</option>
                <option value="existing">{t.existing}</option>
                <option value="create">{t.createCard}</option>
              </select>
            </Field>
            {method === "existing" && <Field label={t.selectExisting}>
              <select required value={supplier} onChange={(event) => { setSupplier(event.target.value); clear(); }}>
                <option value="">{t.choose}</option>
                {[...supplierOptions.values()].map((match) => <option key={match.id} value={match.id} disabled={match.blocked}>{match.name}</option>)}
              </select>
            </Field>}
            {method === "create" && <div className="pp3-fields">
              <Field label={t.name}><input required minLength={3} maxLength={200} value={card.name}
                onChange={(event) => { setCard({ ...card, name: event.target.value }); clear(); }} /></Field>
              <Field label={t.country}><input required minLength={2} maxLength={100} value={card.country}
                onChange={(event) => { setCard({ ...card, country: event.target.value }); clear(); }} /></Field>
              <Field label={t.registration}><input maxLength={80} value={card.legal_id}
                onChange={(event) => { setCard({ ...card, legal_id: event.target.value }); clear(); }} /></Field>
            </div>}
            <Field label={t.reason}><textarea maxLength={2000} value={reason}
              onChange={(event) => { setReason(event.target.value); clear(); }} /></Field>
            {sample && candidate.sample_status && <small>{t.sample} · {t.states[candidate.sample_status]}</small>}
          </>}
          {action === "order" && orderTarget && <div className="pp3-fields">
            <Field label={t.quantity}><input type="number" min={1} value={orderTarget.units} required
              onChange={(event) => { setTarget({ ...orderTarget, units: Number(event.target.value) }); setOrderChanged(true); clear(); }} /></Field>
            <Field label={t.unitCost}><input type="number" min={0.01} step="0.01" value={cost}
              onChange={(event) => { setCost(event.target.value); setOrderChanged(true); clear(); }} /></Field>
            <Field label={t.packing}><input value={orderTarget.packing} required
              onChange={(event) => { setTarget({ ...orderTarget, packing: event.target.value }); setOrderChanged(true); clear(); }} /></Field>
            <Field label={t.delivery}><input value={orderTarget.delivery_point} required
              onChange={(event) => { setTarget({ ...orderTarget, delivery_point: event.target.value }); setOrderChanged(true); clear(); }} /></Field>
          </div>}
          <div className="row pp3-selection-links">
            <Button type="submit" disabled={read.isPending || apply.isPending}>{t.check}</Button>
            {checked && ((action !== "order" && checked.data.can_apply) || checked.data.violations.length > 0) &&
              <Button type="button" variant="primary" onClick={() => apply.mutate()} disabled={apply.isPending}>
                {checked.data.violations.length > 0 ? t.newDecision : action === "transfer" ? t.transfer : t.apply}
              </Button>}
          </div>
        </form>
        <State pending={read.isPending} error={read.error ?? apply.error} retry={() => {
          if (checked && apply.error) apply.mutate();
          else if (read.variables) read.mutate(read.variables);
        }} />
        {checked && facts && <div className="stack" aria-live="polite">
          <PageHeader level={2} title={t.estimate} subtitle={facts.estimate} />
          <p className="muted">{t.versions} · {facts.versions.join(" · ")}</p>
          <Details label={t.missing} lines={checked.data.missing} />
          <Details label={t.conditions} lines={checked.data.violations} />
          <Details label={t.changes} lines={checked.data.changes} />
          <Details label={t.matches} lines={checked.data.matches.length ? checked.data.matches.map((match) =>
            `${match.name} · ${match.country} · ${t.match[match.reason]}${match.blocked ? ` · ${t.blocked}` : ""}`) : [t.noMatches]} />
          {checked.data.order && <>
            <p>{t.draft} · {checked.data.order.quantity} · {facts.order} · {date(checked.data.order.expected_on)}</p>
            {prior && !orderChanged && <a href={selectionOrderHref(prior.id)}>{t.orders}</a>}
          </>}
        </div>}
      </>}
    </div>
  </Dialog>;
}

export function Details({ label, lines }: { label: string; lines: string[] }) {
  return lines.length ? <div className="pp3-facts"><strong>{label}</strong><ul>
    {lines.map((line) => <li key={line}>{line}</li>)}
  </ul></div> : null;
}
