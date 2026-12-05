import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { pp2 as t } from "../../i18n/pp2";
import { date } from "../../lib/format";
import { Badge, Button, Field, Input } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { result, State } from "./request";
import { OfferRevision } from "./SupplierOfferEditor";
import {
  formInteger, formText, localTimestamp, optionalText, queryKey, root, today,
  type EventInput, type Offer, type Rfq, type RfqList, type Target,
} from "./supplier-offer-model";
import type { SupplierBrief } from "./supplier-research-model";
import { canManageOffers, JobStatus, MutationIssue, useOfferJob } from "./supplier-offer-ui";
import "./supplier-offer.css";

const eventDate = new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow", dateStyle: "short", timeStyle: "short" });

export function SupplierOffers({ brief, me, current }: { brief: SupplierBrief; me: Me; current: boolean }) {
  const client = useQueryClient();
  const cacheKey = queryKey(brief.id);
  const linked = new URLSearchParams(location.search);
  const [rfqId, setRfqId] = useState(linked.get("supplierRFQ") ?? "");
  const [newRfq, setNewRfq] = useState(false);
  const section = useRef<HTMLElement>(null);
  const list = useQuery({
    queryKey: [...cacheKey, "rfqs"],
    retry: false,
    queryFn: () => result(api.GET(`${root}/idea-rfqs`, { params: { query: { brief_id: brief.id } } })),
  });
  const manage = canManageOffers(me);
  const requests = list.data?.items ?? [];
  const rfq = requests.find((item) => item.id === rfqId) ?? requests[0];
  const requestCounts = new Map<string, number>();
  for (const item of requests) {
    requestCounts.set(item.candidate_id, (requestCounts.get(item.candidate_id) ?? 0) + 1);
  }
  const loaded = Boolean(list.data);
  useEffect(() => {
    if (rfqId && loaded && new URLSearchParams(location.search).has("supplierJob"))
      section.current?.scrollIntoView({ block: "start" });
  }, [rfqId, loaded]);

  const refresh = () => client.invalidateQueries({ queryKey: cacheKey });
  return <section className="pp1-group pp2" ref={section} aria-label={t.rfq} data-pp2="rfq">
    <State pending={list.isPending} error={list.error} retry={() => void list.refetch()} />
    {list.data && <>
      {!list.data.candidates.length && <p className="muted">{t.shortlist}</p>}
      {manage && current && list.data.candidates.length > 0 && !newRfq &&
        <Button onClick={() => setNewRfq(true)}>{t.newRequest}</Button>}
      {newRfq && <NewRequest brief={brief} list={list.data} onCancel={() => setNewRfq(false)} onCreated={async (item) => {
        setRfqId(item.id);
        setNewRfq(false);
        await refresh();
      }} />}
      {requests.length ? <Field label={t.request}>
        <select className="select" value={rfq?.id ?? ""} onChange={(event) => setRfqId(event.currentTarget.value)}>
          {requests.map((item) => <option key={item.id} value={item.id}>
            {item.candidate_name}
            {(requestCounts.get(item.candidate_id) ?? 0) > 1 && ` · ${t.requestStatus[item.status]} · ${date(item.deadline)}`}
          </option>)}
        </select>
      </Field> : <p className="muted">{t.noRequests}</p>}
      {rfq && <RequestDetails key={rfq.id} rfq={rfq} briefId={brief.id} me={me} list={list.data}
        linkedOffer={linked.get("supplierOffer")} linkedJob={linked.get("supplierRFQ") === rfq.id ? linked.get("supplierJob") : null} />}
    </>}
  </section>;
}

function NewRequest({ brief, list, onCreated, onCancel }: {
  brief: SupplierBrief; list: RfqList; onCreated: (item: Rfq) => Promise<void>; onCancel: () => void;
}) {
  const [key] = useState(() => crypto.randomUUID());
  const create = useMutation({
    mutationFn: (form: FormData) => result(api.POST(`${root}/idea-rfqs`, { body: {
      request_key: key, expected_revision: brief.revision, brief_id: brief.id, shortlist_id: list.shortlist_id!,
      candidate_id: formText(form, "candidate"), sample_units: formInteger(form, "sample"), deadline: formText(form, "deadline"),
      target: list.target ?? {
        units: Number(formText(form, "units")), packing: formText(form, "packing"),
        delivery_point: formText(form, "point"), vat: formText(form, "vat") as Target["vat"],
      },
    } })),
    onSuccess: onCreated,
  });
  return <form className="stack pp2-surface" onSubmit={(event) => {
    event.preventDefault();
    create.mutate(new FormData(event.currentTarget));
  }}>
    <Field label={t.candidate}>
      <select className="select" name="candidate" required defaultValue="">
        <option value="" disabled>{t.choose}</option>
        {list.candidates.map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.name}</option>)}
      </select>
    </Field>
    <div className="pp2-fields">
      <Input name="sample" label={t.sample} type="number" min={1} max={1e9} step={1} />
      <Input name="deadline" label={t.deadline} type="date" defaultValue={brief.internal_rfq_brief?.target_date}
        min={today()} required />
      {list.target ? <TargetFacts target={list.target} /> : <>
        <Input name="units" label={t.series} type="number" min={1} max={1e9} step={1} required />
        <Input name="packing" label={t.packing} defaultValue={brief.public_search_brief.format} maxLength={500} required />
        <Input name="point" label={t.point} defaultValue={brief.internal_rfq_brief?.delivery} maxLength={500} required />
        <Field label={t.vat}>
          <select className="select" name="vat" required defaultValue="">
            <option value="" disabled>{t.choose}</option>
            <option value="net">{t.net}</option>
            <option value="gross">{t.gross}</option>
          </select>
        </Field>
      </>}
    </div>
    <MutationIssue error={create.error} />
    <div className="pp1-actions">
      <Button type="submit" variant="primary" disabled={create.isPending}>{t.create}</Button>
      <Button variant="ghost" type="button" onClick={onCancel}>{t.cancelEdit}</Button>
    </div>
  </form>;
}

export function TargetFacts({ target }: { target: Target }) {
  return <p className="muted">{t.units(target.units.toLocaleString("ru-RU"))} · {target.packing} · {target.delivery_point} · {t[target.vat]}</p>;
}

function RequestDetails({ rfq, briefId, list, me, linkedOffer, linkedJob }: {
  rfq: Rfq; briefId: string; list: RfqList; me: Me; linkedOffer: string | null; linkedJob: string | null;
}) {
  const client = useQueryClient();
  const cacheKey = queryKey(briefId);
  const manage = canManageOffers(me);
  const active = rfq.status !== "closed" && rfq.status !== "cancelled";
  const availability = useAIAvailability("supplier_rfq_draft", t.aiLetter, active && manage);
  const [offerId, setOfferId] = useState(linkedOffer ?? "");
  const [editingEvent, setEditingEvent] = useState<EventInput["kind"] | null>(null);
  const [jobId, setJobId] = useState(linkedOffer ? null : linkedJob);
  const [usingAi, setUsingAi] = useState(Boolean(linkedJob && !linkedOffer));
  const [copyState, setCopyState] = useState<string | null>(null);
  const job = useOfferJob(jobId);
  const refresh = () => client.invalidateQueries({ queryKey: cacheKey });
  const draft = useMutation({
    mutationFn: () => result(api.POST(`${root}/idea-rfqs/{identity}/draft`, {
      params: { path: { identity: rfq.id } },
      body: { expected_version: rfq.version, request_key: crypto.randomUUID() },
    })),
    onSuccess: (answer) => {
      setJobId(answer.job_id ?? null);
      setUsingAi(answer.enabled);
      if (!answer.enabled) void refresh();
    },
  });
  const offers = useQuery({
    queryKey: [...cacheKey, "offers", rfq.id],
    retry: false,
    queryFn: () => result(api.GET(`${root}/offers`, { params: { query: { idea_rfq_id: rfq.id } } })),
  });
  const add = useMutation({
    mutationFn: () => result(api.POST(`${root}/offers`, { body: { idea_rfq_id: rfq.id, request_key: crypto.randomUUID() } })),
    onSuccess: async (offer) => { setOfferId(offer.id); await refresh(); },
  });
  const offer = offers.data?.find((item) => item.id === offerId) ?? offers.data?.[0];
  const aiLetter = usingAi ? job.data?.letter : null;
  const subject = aiLetter?.subject ?? rfq.subject;
  const letter = aiLetter?.body ?? rfq.letter;
  const aiVersion = aiLetter ? jobId : null;
  const busy = draft.isPending || job.data?.status === "queued" || job.data?.status === "running";
  return <>
    <div className="pp1-actions">
      <Badge>{t.requestStatus[rfq.status]}</Badge><span className="muted">{date(rfq.deadline)}</span>
    </div>
    <TargetFacts target={rfq.target} />
    <details className="pp2-surface" open={rfq.status === "draft" || rfq.status === "sent"}>
      <summary>{t.letter}</summary>
      <strong>{subject}</strong>
      <p className="pp2-letter">{letter}</p>
      {aiLetter?.missing?.map((line) => <p className="muted" key={line}>{line}</p>)}
      <div className="pp1-actions">
        <Button onClick={async () => {
          try {
            await navigator.clipboard.writeText(`${subject}\n\n${letter}`);
            setCopyState(t.copied);
          } catch { setCopyState(t.copyError); }
        }}>{t.copy}</Button>
        {active && manage && <Button disabled={busy || (!aiLetter && (!list.ai_draft || !availability.available))}
          onClick={() => aiLetter ? setUsingAi(false) : draft.mutate()}>{aiLetter ? t.template : t.aiLetter}</Button>}
      </div>
      {copyState && <p role="status">{copyState}</p>}
      <JobStatus job={job} />
      <MutationIssue error={draft.error} />
      <AIAvailabilityNotice availability={availability} />
    </details>
    <section className="pp1-group" aria-label={t.events}>
      <h3>{t.events}</h3>
      {rfq.events.length ? <ol className="pp2-history">{rfq.events.map((event) => <li key={event.id}>
        <strong>{t.eventLabels[event.kind]}</strong>
        <span className="muted">{eventDate.format(new Date(event.occurred_at))}</span>
        {event.party && <span>{[event.party, event.channel].filter(Boolean).join(" · ")}</span>}
        {event.note && <span>{event.note}</span>}
        {event.offer_id && <Button variant="ghost" onClick={() => setOfferId(event.offer_id!)}>{t.linkOffer}</Button>}
      </li>)}</ol> : <p className="muted">{t.noEvents}</p>}
      {manage && active && <div className="pp1-actions">
        <Button variant={rfq.status === "draft" ? "primary" : "secondary"} onClick={() => setEditingEvent("outgoing")}>{t.sent}</Button>
        {rfq.status !== "draft" && <Button onClick={() => setEditingEvent("incoming")}>{t.incoming}</Button>}
        {rfq.status !== "draft" && <Button variant="ghost" onClick={() => setEditingEvent("close")}>{t.close}</Button>}
        <Button variant="ghost" onClick={() => setEditingEvent("cancel")}>{t.cancel}</Button>
      </div>}
      {editingEvent && <EventForm key={editingEvent} rfq={rfq} kind={editingEvent} offers={offers.data ?? []}
        aiVersion={aiVersion} close={() => setEditingEvent(null)} onSaved={refresh} />}
    </section>
    <section className="pp1-group" aria-label={t.offers}>
      <h3>{t.offers}</h3>
      <State pending={offers.isPending} error={offers.error} retry={() => void offers.refetch()} />
      {offers.data?.length === 0 && <p className="muted">{t.noOffers}</p>}
      {manage && rfq.status !== "cancelled" &&
        <Button disabled={add.isPending || offers.isPending} onClick={() => add.mutate()}>{offer ? t.newRevision : t.newOffer}</Button>}
      <MutationIssue error={add.error} />
      {offer && <>
        <Field label={t.revision}>
          <select className="select" value={offer.id} onChange={(event) => setOfferId(event.currentTarget.value)}>
            {offers.data?.map((item) => <option key={item.id} value={item.id}>
              {item.revision} · {t.offerStatus[item.status]}
            </option>)}
          </select>
        </Field>
        <OfferRevision key={offer.id} offer={offer} me={me} active={rfq.status !== "cancelled"}
          aiEnabled={list.ai_extract} linkedJob={linkedOffer === offer.id ? linkedJob : null} refresh={refresh} />
      </>}
    </section>
  </>;
}

function EventForm({ rfq, kind, offers, aiVersion, close, onSaved }: {
  rfq: Rfq; kind: EventInput["kind"]; offers: Offer[]; aiVersion: string | null;
  close: () => void; onSaved: () => Promise<void>;
}) {
  const [key] = useState(() => crypto.randomUUID());
  const correspondence = kind === "outgoing" || kind === "incoming";
  const event = useMutation({
    mutationFn: (data: FormData) => result(api.POST(`${root}/idea-rfqs/{identity}/events`, {
      params: { path: { identity: rfq.id } },
      body: {
        kind, occurred_at: new Date(formText(data, "date")).toISOString(), request_key: key,
        expected_version: rfq.version, party: optionalText(data, "party"), channel: optionalText(data, "channel"),
        note: optionalText(data, "note"), offer_id: optionalText(data, "offer"),
        draft_job_id: kind === "outgoing" ? aiVersion : null,
        letter_hash: kind === "outgoing" && !aiVersion ? rfq.letter_hash : null,
      },
    })),
    onSuccess: async () => { await onSaved(); close(); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    event.mutate(new FormData(e.currentTarget));
  }
  return <form className="stack pp2-surface" onSubmit={submit}>
    <div className="pp2-fields">
      <Input name="date" label={t.date} type="datetime-local" defaultValue={localTimestamp()} required />
      {correspondence && <>
        <Input name="party" label={t.party} required maxLength={250} />
        <Input name="channel" label={t.channel} required maxLength={80} />
      </>}
      {kind === "incoming" && offers.length > 0 && <Field label={t.linkOffer}>
        <select className="select" name="offer" defaultValue="">
          <option value="">{t.noLink}</option>
          {offers.map((item) => <option key={item.id} value={item.id}>{item.revision}</option>)}
        </select>
      </Field>}
      <Input name="note" label={t.eventNote} maxLength={1500} />
    </div>
    <MutationIssue error={event.error} />
    <div className="pp1-actions">
      <Button type="submit" variant="primary" disabled={event.isPending}>{t.saveEvent}</Button>
      <Button type="button" variant="ghost" onClick={close}>{t.cancelEdit}</Button>
    </div>
  </form>;
}
