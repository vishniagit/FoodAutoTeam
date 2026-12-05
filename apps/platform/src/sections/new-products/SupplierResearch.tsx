import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useScreenState } from "../../experience/Navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Search } from "lucide-react";
import { api } from "../../api/client";
import { pp1 as t } from "../../i18n/pp1";
import { pp2 } from "../../i18n/pp2";
import { SupplierOffers } from "./SupplierOffers";
import { SupplierComparison } from "./SupplierComparison";
import { canManageOffers, canReviewOfferFinance } from "./supplier-offer-ui";
import type { Me } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { Badge, Button, Checkbox, Field, Input, Select, Textarea } from "../../ui/primitives";
import { SectionCard as Card } from "./SectionCard";
import { State, result } from "./request";
import { dateValue, safeLink } from "./model";
import {
  activeRun, candidateMatches, currentRun, fieldValues, reviewOptions, selection,
  type InternalBrief, type PublicBrief, type SupplierBrief, type SupplierCandidate,
  type SupplierEvidence, type SupplierRun, type SupplierWorkspace,
} from "./supplier-research-model";
import "./supplier-research.css";

const workspacePath = "/v3/new-products/ideas/{identity}/supplier-research/briefs" as const;
const all = { value: "all", label: t.all };
const publicFields = Object.keys(t.fields) as (keyof typeof t.fields)[];
const privateFields = Object.keys(t.internal) as (keyof typeof t.internal)[];

function has(me: Me, permission: string) {
  return me.permissions.includes(permission);
}

export function SupplierIdeas({ me }: { me: Me }) {
  const params = new URLSearchParams(location.search);
  const [choice, setChoice] = useState(params.get("selected"));
  const ideas = useQuery({
    queryKey: ["supplier-research", "eligible"],
    queryFn: () => result(api.GET("/v3/supplier-research/ideas")),
  });
  const chosen = ideas.data?.find((idea) => idea.id === choice);
  return (
    <div className="pp1-page stack">
      <State pending={ideas.isPending} error={ideas.error} retry={() => void ideas.refetch()} />
      {ideas.data && (ideas.data.length ? (
        <>
          <Select label={t.selectIdea} value={chosen?.id ?? ""} onChange={setChoice}
            options={ideas.data.map((idea) => ({ value: idea.id, label: idea.title }))} />
          {chosen && (
            <SupplierResearch key={chosen.id} ideaId={chosen.id} me={me}
              linkedRun={choice === params.get("selected") ? params.get("supplierRun") : null} />
          )}
        </>
      ) : <p className="muted">{t.noIdeas}</p>)}
    </div>
  );
}

export function SupplierResearch({ ideaId, me, linkedRun }: { ideaId: string; me: Me; linkedRun?: string | null }) {
  const client = useQueryClient();
  const root = useRef<HTMLDivElement>(null);
  const key = ["supplier-research", ideaId];
  const path = { identity: ideaId };
  const workspace = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => result(api.GET(workspacePath, { signal, params: { path } })),
    refetchInterval: (query) => query.state.data?.quota.active_count ? 2500 : false,
    retry: false,
  });
  const privateOffers = canManageOffers(me) || canReviewOfferFinance(me);
  const [section, setSection] = useScreenState<"research" | "rfq" | "comparison">(
    `supplier-research:${ideaId}`,
    (params) => privateOffers && params.has("supplierRFQ") ? "rfq" : "research",
  );
  const [chosenRun, setChosenRun] = useState<string | null>(null);
  const [revision, setRevision] = useState<number | null>(null);
  const data = workspace.data;
  const latest = data?.briefs[0];
  const brief = data?.briefs.find((entry) => entry.revision === revision) ?? latest;
  const run = data?.runs.find((entry) => entry.id === (chosenRun ?? linkedRun)) ?? data?.runs[0];
  const active = data?.runs.find((entry) => activeRun(entry.status));
  const canEdit = has(me, "ideas.write") || has(me, "procurement.write");
  const canReview = has(me, "procurement.write");
  const eligible = data && ["committee", "approved"].includes(data.idea_stage);
  const current = latest?.idea_version === data?.idea_version ? latest : undefined;
  const confirmed = data?.briefs.find((entry) => entry.idea_version === data.idea_version && entry.status === "confirmed");
  const availability = useAIAvailability("supplier_deep_research", t.find, canEdit && section === "research");
  const canStart = availability.available && Boolean(eligible && confirmed && data?.quota.can_start);
  const confirm = useMutation({
    mutationFn: (draft: SupplierBrief) => result(api.POST("/v3/supplier-research/briefs/{identity}/confirm", {
      params: { path: { identity: draft.id } }, body: { expected_revision: draft.revision },
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const start = useMutation({
    mutationFn: ({ draft, reason }: { draft: SupplierBrief; reason?: string }) => result(api.POST(
      "/v3/supplier-research/briefs/{identity}/runs", {
        params: { path: { identity: draft.id } },
        body: { expected_revision: draft.revision, request_key: crypto.randomUUID(), refresh_reason: reason },
      },
    )),
    onSuccess: async (value) => {
      setChosenRun(value.id);
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const cancel = useMutation({
    mutationFn: (value: SupplierRun) => result(api.POST("/v3/supplier-research/runs/{identity}/actions", {
      params: { path: { identity: value.id } },
      body: { action: "cancel", request_key: crypto.randomUUID(), expected_version: value.version },
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const [reason, setReason] = useState<string | null>(null);
  const ready = Boolean(data);
  useEffect(() => {
    if (linkedRun && ready) root.current?.scrollIntoView({ block: "start" });
  }, [linkedRun, ready]);
  const offerBrief = brief?.status === "confirmed" || brief?.status === "superseded" ? brief : confirmed;
  const progress = active ?? (run?.status === "failed" ? run : undefined);

  return (
    <div ref={root} data-pp1>
      <Card title={t.title}>
        <div className="pp1-actions" role="group" aria-label={pp2.navigation}>
          {(["research", ...(privateOffers ? ["rfq" as const] : []), "comparison"] as const).map((key) => (
            <Button key={key} variant={section === key ? "secondary" : "ghost"} aria-pressed={section === key}
              onClick={() => setSection(key)}>{pp2[key]}</Button>
          ))}
        </div>
        {section === "research" && <p className="muted">{t.scope}</p>}
        <State pending={workspace.isPending} error={workspace.error} retry={() => void workspace.refetch()} />
        {data && section !== "research" && <>
          {data.briefs.filter((entry) => entry.status !== "draft").length > 1 && <Select label={t.brief}
            value={String(offerBrief?.revision ?? "")} onChange={(value) => setRevision(Number(value))}
            options={data.briefs.filter((entry) => entry.status !== "draft").map((entry) => ({
              value: String(entry.revision), label: `${t.brief} ${entry.revision} · ${t.stages[entry.status]}`,
            }))} />}
          {!offerBrief ? <p className="muted">{pp2.currentBrief}</p>
            : section === "comparison" ? <SupplierComparison key={offerBrief.id} briefId={offerBrief.id} />
              : privateOffers && <SupplierOffers key={offerBrief.id} brief={offerBrief} me={me}
                current={Boolean(eligible && confirmed?.id === offerBrief.id)} />}
        </>}
        {data && section === "research" && (
          <>
            <div className="pp1-actions">
              <Button variant="primary" disabled={!canStart || start.isPending}
                onClick={() => confirmed && start.mutate({ draft: confirmed })}>
                <Search size={16} aria-hidden="true" /> {t.find}
              </Button>
              <span className="muted">{t.quota(data.quota.remaining, data.quota.daily_limit)}</span>
            </div>
            <AIAvailabilityNotice availability={availability} />
            {!active && (!eligible || !confirmed) && <p className="muted">{t.eligibility}</p>}
            {!active && availability.available && data.quota.reason && <p className="muted">{data.quota.reason}</p>}
            {progress && <AiProgress
              phase={aiPhase(progress.status)} since={progress.started_at ?? progress.created_at}
              label={progress.status === "running" ? t.running : progress.status === "queued" ? t.queued : t.failure}
              error={progress.error} detail={progress.phase ? `${t.phases[progress.phase]} · ${t.leave}` : t.leave} expected={data.quota.expected}
              onRetry={progress.status === "failed" && canStart && !start.isPending && confirmed
                ? () => start.mutate({ draft: confirmed }) : undefined}
              onStop={active && canEdit && !cancel.isPending ? () => cancel.mutate(active) : undefined}
            />}
            <MutationError error={start.error ?? confirm.error ?? cancel.error} />
            <section className="pp1-group" aria-label={t.publicBrief}>
              {data.briefs.length > 1 && <Select label={t.brief}
                value={String(brief?.revision)}
                onChange={(value) => setRevision(Number(value))}
                options={data.briefs.map((b) => ({ value: String(b.revision), label: `${t.brief} ${b.revision} · ${t.stages[b.status]}` }))} />}
              {brief && <div className="pp1-actions">
                <Badge>{`${t.brief} ${brief.revision} · ${t.stages[brief.status]}`}</Badge>
                {brief.market_research_ref && <span className="muted">{t.researchBasis}</span>}
              </div>}
              {latest && !current && <p className="muted">{t.staleBrief}</p>}
              {brief && <BriefFacts brief={brief} />}
              {canEdit && !has(me, "ideas.write") && current?.status === "draft" && <p className="muted">{t.awaitingApproval}</p>}
              {!brief && !canEdit && <p className="muted">{t.missingBrief}</p>}
              {canEdit && (
                <BriefForm key={`${data.idea_version}:${latest?.revision ?? 0}`} data={data} ideaId={ideaId}
                  privateFieldsAllowed={canReview} onSaved={() => setRevision(null)} />
              )}
              {has(me, "ideas.write") && current?.id === brief?.id && brief?.status === "draft" &&
                <Button variant="secondary" disabled={confirm.isPending} onClick={() => confirm.mutate(brief)}>{t.approve}</Button>}
            </section>
            {data.hints.length > 0 && (
              <details className="pp1-group">
                <summary>{t.hints}</summary>
                <ul>{data.hints.map((hint) => <li key={hint.name + hint.source}>{hint.name} · {hint.source}</li>)}</ul>
              </details>
            )}
            <section className="pp1-group" aria-label={t.history}>
              {data.runs.length ? <Select label={t.history} value={run?.id ?? ""} onChange={setChosenRun}
                options={data.runs.map((r) => ({
                  value: r.id,
                  label: t.historyRun(dateValue(r.created_at), r.brief_version, t.runs[r.status]),
                }))} /> : <p className="muted">{t.emptyHistory}</p>}
              {run && <div className="pp1-actions">
                <Badge tone={run.status === "partial" || run.status === "failed" ? "warning" : "neutral"}>{t.runs[run.status]}</Badge>
                {run.finished_at && <span className="muted">{dateValue(run.finished_at)}</span>}
              </div>}
              {run?.refresh_reason && <p className="muted">{t.refreshReason} · {run.refresh_reason}</p>}
              {run && !currentRun(run, data) && <p className="muted">{t.staleRun}</p>}
              {run && (run.status === "done" || run.status === "partial") && (
                <RunCandidates key={run.id} run={run} ideaId={ideaId} canReview={canReview && currentRun(run, data)} />
              )}
              {run && !activeRun(run.status) && canStart && confirmed && (
                <>
                  {run.status === "partial" && <Button variant="secondary" onClick={() => start.mutate({ draft: confirmed })}
                    disabled={start.isPending}>{t.retry}</Button>}
                  {reason === null ? <Button variant="ghost" onClick={() => setReason("")}>{t.refresh}</Button> : (
                    <form className="stack" onSubmit={(event) => {
                      event.preventDefault();
                      start.mutate({ draft: confirmed, reason: reason.trim() }, { onSuccess: () => setReason(null) });
                    }}>
                      <Input label={t.refreshReason} value={reason} required minLength={3} maxLength={350}
                        onChange={(event) => setReason(event.target.value)} />
                      <Button type="submit" disabled={start.isPending || reason.trim().length < 3}>{t.refresh}</Button>
                    </form>
                  )}
                </>
              )}
            </section>
            {data.shortlist_ref && (
              <PublishedShortlist key={data.shortlist_ref.id} id={data.shortlist_ref.id} />
            )}
          </>
        )}
      </Card>
    </div>
  );
}

function MutationError({ error }: { error: Error | null }) {
  return error ? <p role="alert" className="field-error">{error.message}</p> : null;
}

function BriefFacts({ brief }: { brief: SupplierBrief }) {
  const entries = publicFields.flatMap((key) => {
    const value = brief.public_search_brief[key];
    return value ? [[t.fields[key], value]] : [];
  });
  const privateEntries = privateFields.flatMap((key) => {
    const value = brief.internal_rfq_brief?.[key];
    return value ? [[t.internal[key], value]] : [];
  });
  return (
    <details>
      <summary>{t.view}</summary>
      <dl className="pp1-facts">
        {[...entries, [t.geography, t.regions[brief.public_search_brief.geography ?? "russia"]], ...privateEntries]
          .map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
    </details>
  );
}

function BriefForm({ data, ideaId, privateFieldsAllowed, onSaved }: {
  data: SupplierWorkspace; ideaId: string; privateFieldsAllowed: boolean; onSaved: () => void;
}) {
  const client = useQueryClient();
  const latest = data.briefs[0];
  const [editing, setEditing] = useState(false);
  const [brief, setBrief] = useState<PublicBrief>(latest?.public_search_brief ?? data.suggestion);
  const [privateBrief, setPrivate] = useState<InternalBrief>(latest?.internal_rfq_brief ?? { documents: "", delivery: "", target_date: "", notes: "" });
  const save = useMutation({
    mutationFn: () => result(api.POST(workspacePath, {
      params: { path: { identity: ideaId } },
      body: { idea_version: data.idea_version, expected_revision: latest?.revision ?? 0,
        request_key: crypto.randomUUID(), public_search_brief: brief,
        internal_rfq_brief: privateFieldsAllowed ? privateBrief : undefined,
        market_research_ref: data.market_research_ref },
    })),
    onSuccess: async () => {
      setEditing(false);
      onSaved();
      await client.invalidateQueries({ queryKey: ["supplier-research", ideaId] });
    },
  });
  if (!editing) return <Button variant="secondary" onClick={() => setEditing(true)}>{latest ? t.edit : t.form}</Button>;
  return (
    <form className="pp1-form stack" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
      <p className="muted">{t.publicHint}</p>
      {publicFields.map((key) => (
        <Input key={key} label={t.fields[key]} maxLength={350} required={key === "product"}
          minLength={key === "product" ? 2 : undefined} value={brief[key] ?? ""}
          onChange={(event) => setBrief({ ...brief, [key]: event.target.value })} />
      ))}
      <Field label={t.geography}>
        <select value={brief.geography ?? "russia"} onChange={(event) => setBrief({
          ...brief, geography: event.target.value === "eaeu" ? "eaeu" : "russia",
        })}>
          <option value="russia">{t.regions.russia}</option>
          <option value="eaeu">{t.regions.eaeu}</option>
          <option value="china" disabled>{t.china}</option>
        </select>
      </Field>
      {privateFieldsAllowed && <details className="pp1-group">
        <summary>{t.privateBrief}</summary>
        <p className="muted">{t.privateHint}</p>
        {privateFields.map((key) => (
          <Input key={key} label={t.internal[key]} maxLength={350} value={privateBrief[key] ?? ""}
            onChange={(event) => setPrivate({ ...privateBrief, [key]: event.target.value })} />
        ))}
      </details>}
      <MutationError error={save.error} />
      <Button type="submit" variant="primary" disabled={save.isPending}>{save.isPending ? t.working : t.save}</Button>
    </form>
  );
}

function RunCandidates({ run, ideaId, canReview }: { run: SupplierRun; ideaId: string; canReview: boolean }) {
  const client = useQueryClient();
  const path = { identity: run.id };
  const key = ["supplier-research", ideaId, "candidates", run.id];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => result(api.GET("/v3/supplier-research/runs/{identity}/candidates", { signal, params: { path } })),
  });
  const [kind, setKind] = useState("all");
  const [country, setCountry] = useState("all");
  const [status, setStatus] = useState("all");
  const [picked, setPicked] = useState<Set<string>>(() => new Set());
  const items = query.data?.items ?? [];
  const countries = [...new Set(items.flatMap((item) => fieldValues(item, "country")))];
  const filtered = items.filter((item) => candidateMatches(item, kind, country, status, picked));
  const choices = selection(items, picked);
  const publish = useMutation({
    mutationFn: () => result(api.POST("/v3/supplier-research/shortlists", {
      body: { run_id: run.id, expected_version: run.version, request_key: crypto.randomUUID(), entries: choices },
    })),
    onSuccess: async () => {
      setPicked(new Set());
      await client.invalidateQueries({ queryKey: ["supplier-research", ideaId] });
    },
  });
  return (
    <>
      <State pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
      {run.notes.length > 0 && <details className="pp1-group">
        <summary>{t.check}</summary>
        <ul>{run.notes.map((note, index) => <li key={index}>{note}</li>)}</ul>
      </details>}
      {query.data && (
        <>
          {items.length === 0 ? <p className="muted">{t.emptyCandidates}</p> : (
            <>
              <p className="muted">{t.orientation}</p>
              <div className="pp1-filters">
                <Select label={t.filterKind} value={kind} onChange={setKind} options={[
                  all, { value: "manufacturer", label: t.factory }, { value: "stm", label: t.privateLabel },
                  { value: "unknown", label: t.unknown },
                ]} />
                <Select label={t.filterGeography} value={country} onChange={setCountry}
                  options={[all, ...countries.map((value) => ({ value, label: value }))]} />
                <Select label={t.filterStatus} value={status} onChange={setStatus} options={[
                  all, ...reviewOptions, ...(canReview ? [{ value: "picked", label: t.inList }] : []),
                ]} />
              </div>
              {!filtered.length ? <p className="muted">{t.noMatch}</p> : (
                <div className="pp1-candidates" role="table" aria-label={t.candidates}>
                  <div className="pp1-table-head pp1-row" role="row">
                    <span role="columnheader">{t.candidate}</span>
                    <span role="columnheader">{t.field.country}</span>
                    <span role="columnheader">{t.field.moq}</span>
                    <span role="columnheader">{t.review}</span>
                  </div>
                  {filtered.map((item) => <CandidateRow key={item.id} item={item} canReview={canReview}
                    reviewed={() => client.invalidateQueries({ queryKey: key })}
                    checked={picked.has(item.id)} toggle={() => setPicked((old) => {
                      const next = new Set(old);
                      if (next.has(item.id)) next.delete(item.id);
                      else next.add(item.id);
                      return next;
                    })} />)}
                </div>
              )}
              {canReview && <>
                <MutationError error={publish.error} />
                <Button variant="primary" disabled={!choices.length || publish.isPending} onClick={() => publish.mutate()}>
                  {t.publish}
                </Button>
              </>}
            </>
          )}
          <SourceSummary sources={query.data.sources} />
          {query.data.leads.length > 0 && <details className="pp1-group">
            <summary>{t.unverified}</summary>
            <ul>{[...new Set(query.data.leads.map((lead) => lead.name))].map((name) => <li key={name}>{name}</li>)}</ul>
          </details>}
        </>
      )}
    </>
  );
}

function CandidateRow({ item, canReview, reviewed, checked, toggle }: {
  item: SupplierCandidate; canReview: boolean; reviewed: () => Promise<void>; checked: boolean; toggle: () => void;
}) {
  return (
    <div className="pp1-candidate" role="rowgroup">
      <div className="pp1-row" role="row">
        <div role="cell"><strong>{item.name}</strong></div>
        <div role="cell"><span className="pp1-mobile-label">{t.field.country}</span>
          {fieldValues(item, "country", t.field.country).join(" / ") || t.missing}
        </div>
        <div role="cell"><span className="pp1-mobile-label">{t.field.moq}</span>
          {fieldValues(item, "moq", t.field.moq).join(" / ") || t.missing}
        </div>
        <div role="cell"><Badge tone={item.status === "verified" ? "success" : item.status === "clarify" ? "warning" : "neutral"}>
          {t.reviewState[item.status]}
        </Badge></div>
      </div>
      <div role="row"><div role="cell" aria-colspan={4} className="pp1-candidate-detail">
        <details>
          <summary>{t.evidence}</summary>
          <EvidenceList evidence={item.evidence} />
        </details>
        {item.comment && <p className="muted">{item.comment}</p>}
        {canReview && (
          <details>
            <summary>{t.review}</summary>
            <ReviewForm key={item.version} item={item} reviewed={reviewed} />
          </details>
        )}
        {canReview && item.status === "verified" && (
          <Checkbox label={t.select(item.name)} checked={checked} onChange={toggle} showLabel />
        )}
      </div></div>
    </div>
  );
}

function ReviewForm({ item, reviewed }: { item: SupplierCandidate; reviewed: () => Promise<void> }) {
  const initial = item.status === "new" ? "verified" : item.status;
  const [status, setStatus] = useState<(typeof reviewOptions)[number]["value"]>(initial);
  const [comment, setComment] = useState(item.comment);
  const save = useMutation({
    mutationFn: () => result(api.PATCH("/v3/supplier-research/candidates/{identity}", {
      params: { path: { identity: item.id } },
      body: { expected_version: item.version, status, comment, request_key: crypto.randomUUID() },
    })),
    onSuccess: reviewed,
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    save.mutate();
  };
  return (
    <form className="pp1-form stack" onSubmit={submit}>
      <Select label={t.review} value={status} onChange={(value) => {
        const selected = reviewOptions.find((option) => option.value === value);
        if (selected) setStatus(selected.value);
      }} options={reviewOptions} />
      <Textarea label={t.comment} rows={2} required minLength={3} maxLength={1500}
        value={comment} onChange={(event) => setComment(event.target.value)} />
      <MutationError error={save.error} />
      <Button type="submit" disabled={save.isPending || comment.trim().length < 3}>{t.checkButton}</Button>
    </form>
  );
}

function EvidenceList({ evidence }: { evidence: SupplierEvidence[] }) {
  return (
    <dl className="pp1-facts">
      {evidence.map((row) => (
        <div key={row.id}>
          <dt>{t.field[row.field]}</dt>
          <dd>
            <span>{row.value ?? t.missing}</span>
            {row.confidence && <Badge>{t.confidence[row.confidence]}</Badge>}
            {row.status === "conflict" && <span className="muted">{t.conflict}</span>}
            {row.excerpt && row.excerpt !== row.value && <q>{row.excerpt}</q>}
            {row.source && <SourceLink source={row.source} />}
            {row.what_to_check && <span className="muted">{row.what_to_check}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

type Source = NonNullable<SupplierEvidence["source"]>;

function SourceLink({ source }: { source: Source }) {
  const href = safeLink(source.url);
  return (
    <span className="pp1-source">
      {source.status === "opened" && href ? <a href={href} target="_blank" rel="noreferrer">
        {source.title || new URL(href).hostname} <ExternalLink size={12} aria-hidden="true" />
      </a> : source.title}
      <span className="muted"> · {dateValue(source.retrieved_at)}</span>
    </span>
  );
}

function SourceSummary({ sources }: { sources: Source[] }) {
  const unavailable = sources.filter((source) => source.status !== "opened");
  const opened = sources.filter((source) => source.status === "opened");
  return (
    <>
      {opened.length > 0 && <details className="pp1-group">
        <summary>{t.sources}</summary>
        <ul>{opened.map((source) => <li key={source.id}><SourceLink source={source} /></li>)}</ul>
      </details>}
      {unavailable.length > 0 && <details className="pp1-group">
        <summary>{t.unavailable}</summary>
        <ul>{unavailable.map((source) => <li key={source.id}>
          {source.title} · {t.unavailableStatus[source.status]}
        </li>)}</ul>
      </details>}
    </>
  );
}

function PublishedShortlist({ id }: { id: string }) {
  const [expanded, setExpanded] = useState(false);
  const shortlist = useQuery({
    queryKey: ["supplier-research", "shortlist", id],
    enabled: expanded,
    queryFn: () => result(api.GET("/v3/supplier-research/shortlists/{identity}", { params: { path: { identity: id } } })),
  });
  return (
    <section className="pp1-group" aria-label={t.shortlist}>
      <Badge tone="success">{t.published}</Badge>
      <details onToggle={(event) => setExpanded(event.currentTarget.open)}>
        <summary>{t.shortlistRead}</summary>
        {expanded && <State pending={shortlist.isPending} error={shortlist.error} retry={() => void shortlist.refetch()} />}
        {shortlist.data?.entries.map((entry) => <div key={entry.candidate_id} className="pp1-group">
          <strong>{entry.name}</strong><p className="muted">{entry.rationale}</p>
          <details><summary>{t.evidence}</summary><EvidenceList evidence={entry.evidence} /></details>
        </div>)}
      </details>
    </section>
  );
}
