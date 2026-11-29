import { useRef, useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ApiError, sessionKey } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Checkbox, Input, Select, Textarea } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { decisionResult } from "../autopilot/decision-result";
import { DateValue } from "../../ui/Operations";
import { calculations as t } from "./calculation-copy";
import { priceSources } from "./shop-model";
import {
  batch, calcKey, formatValue, inputValue, matchesCalculation, parseValue, settingId, useCalculationSettings,
  type CalcDifference, type CalcParameter, type CalcScope, type CalcValue, type CalcView,
} from "./calculation-model";
import MatrixFormat from "./MatrixFormat";
import "./calculation-settings.css";

type Entry = components["schemas"]["CalcOverride"];
type Draft = { key: string; scope: CalcScope; raw: string; reset?: boolean };
type Review = { version: number; differences: CalcDifference[]; imported: boolean };
const noGroup = "all";

export default function CalculationSettings({ canSeeSync }: { canSeeSync: boolean }) {
  const query = useCalculationSettings();
  return <div className="calculation-settings">
    <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
    {query.data && <CalculationForm view={query.data} reload={async () => (await query.refetch()).isSuccess} canSeeSync={canSeeSync} />}
  </div>;
}

function CalculationForm({ view, reload, canSeeSync }: {
  view: CalcView;
  reload: () => Promise<boolean>;
  canSeeSync: boolean;
}) {
  const client = useQueryClient();
  const focused = new URLSearchParams(location.search).get("parameter") ?? "";
  const [group, setGroup] = useState(() => view.sections.find(section => section.parameters.some(p => p.key === focused))?.key ?? view.sections[0]?.key ?? noGroup);
  const [panel, setPanel] = useState<"parameters" | "history">("parameters");
  const [search, setSearch] = useState(() => focused);
  const [changedOnly, setChangedOnly] = useState(false);
  const [draft, setDraft] = useState<Record<string, Draft>>({});
  const [baseVersion, setBaseVersion] = useState<number>();
  const [saved, setSaved] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [review, setReview] = useState<Review>();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [transferError, setTransferError] = useState("");
  const upload = useRef<HTMLInputElement>(null);
  const parameters = new Map(view.sections.flatMap(section => section.parameters.map(p => [p.key, p])));
  const differences: CalcDifference[] = [];
  let invalid = false;
  for (const row of Object.values(draft)) {
    const parameter = parameters.get(row.key);
    if (!parameter) continue;
    const current = row.scope ? parameter.marketplaces[row.scope] : parameter;
    if (!current) continue;
    const company = draft[parameter.key];
    const companyValue = company && parseValue(parameter, company.raw);
    const inherited = companyValue === undefined ? parameter.value : companyValue;
    const after = row.reset ? row.scope ? inherited : parameter.default : parseValue(parameter, row.raw);
    if (after === undefined) {
      invalid = true;
      continue;
    }
    const afterOverride = row.scope ? !row.reset : after !== parameter.default;
    if (after === current.value && afterOverride === current.changed) continue;
    differences.push({ key: row.key, scope: row.scope, before: current.value, after,
      reset: !!row.reset, before_override: current.changed, after_override: afterOverride });
  }
  const save = useMutation({
    mutationFn: (change: Review) => decisionResult(api.PUT("/v3/settings/calculations", {
      body: batch(change.version, change.differences, selected),
    })),
    onSuccess: data => {
      client.setQueryData(calcKey, data);
      setDraft({});
      setReview(undefined);
      setBaseVersion(undefined);
      setSaved(true);
      void client.invalidateQueries({ queryKey: sessionKey });
      void client.invalidateQueries({ queryKey: ["platform"], predicate: query => query.queryKey[1] !== calcKey[1] });
    },
  });
  const conflict = save.error instanceof ApiError && save.error.status === 409 ||
    baseVersion !== undefined && view.version !== baseVersion || !!review && review.version !== view.version;
  const locked = save.isPending || reloading || conflict;
  const hasChanged = (p: CalcParameter) => p.changed || Object.values(p.marketplaces).some(entry => entry?.changed);
  const sections = view.sections.filter(section => search.trim() || group === noGroup || section.key === group).map(section => ({
    ...section, parameters: section.parameters.filter(p => matchesCalculation(p, search) && (!changedOnly || hasChanged(p))),
  })).filter(section => section.parameters.length);

  function change(rows: Draft[]) {
    setSaved(false);
    save.reset();
    setBaseVersion(version => version ?? view.version);
    setDraft(current => ({ ...current, ...Object.fromEntries(rows.map(row => [settingId(row.key, row.scope), row])) }));
  }

  function resetParameter(parameter: CalcParameter, scope: CalcScope = "") {
    return { key: parameter.key, scope, raw: inputValue(parameter.default, parameter.kind), reset: true };
  }

  function discard() {
    setDraft({});
    setBaseVersion(undefined);
    setReview(undefined);
    save.reset();
  }

  async function refresh() {
    setReloading(true);
    if (await reload()) discard();
    setReloading(false);
  }

  function openReview(next: Review) {
    setTransferError("");
    save.reset();
    setSelected(new Set(next.differences.map(row => settingId(row.key, row.scope))));
    setReview(next);
  }

  async function download() {
    setTransferError("");
    try {
      const backup = await decisionResult(api.GET("/v3/settings/calculations/export"));
      const url = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.download = "slimteam-parameters.json";
      link.href = url;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setTransferError(t.exportError);
    }
  }

  async function importFile(file: File | undefined) {
    if (!file) return;
    setTransferError("");
    try {
      if (file.size > 512_000) throw new Error(t.importError);
      const document = JSON.parse(await file.text()) as components["schemas"]["CalcBackup"];
      const data = await decisionResult(api.POST("/v3/settings/calculations/import/preview", { body: document }));
      openReview({ ...data, imported: true });
    } catch (error) {
      setTransferError(error instanceof ApiError ? error.message : t.importError);
    }
  }

  const saveError = save.error && <p role="alert">{save.error instanceof ApiError ? save.error.message || t.validation : t.error}</p>;
  return <>
    <div className="calculation-toolbar">
      <h2>{t.title}</h2>
      <div className="calculation-links">
        <a href="/settings?tab=attention">{t.attention}</a>
        {canSeeSync && <a href="/settings?tab=synchronizations">{t.sync}</a>}
      </div>
      <Button onClick={() => void download()}>{t.export}</Button>
      {view.can_write && <>
        <Button disabled={locked || !!Object.keys(draft).length} onClick={() => upload.current?.click()}>{t.import}</Button>
        <input ref={upload} type="file" accept=".json,application/json" aria-label={t.importFile} hidden
          onChange={event => { void importFile(event.target.files?.[0]); event.currentTarget.value = ""; }} />
      </>}
    </div>
    {transferError && <p role="alert">{transferError}</p>}
    {!view.can_write && <p className="muted">{t.readonly}</p>}
    <div className="calculation-actions" role="group" aria-label={t.controls}>
      <Button aria-pressed={panel === "parameters"} onClick={() => setPanel("parameters")}>{t.parameters}</Button>
      <Button aria-pressed={panel === "history"} onClick={() => setPanel("history")}>{t.history}</Button>
    </div>
    {view.can_write && panel === "parameters" && <div className="calculation-actions">
      <Button variant="primary" disabled={!differences.length || invalid || locked} onClick={() => openReview({
        version: baseVersion ?? view.version, differences, imported: false,
      })}>{t.save(differences.length)}</Button>
      <Button disabled={!Object.keys(draft).length || save.isPending} onClick={discard}>{t.cancel}</Button>
      {saved && <span role="status">{t.saved}</span>}
    </div>}
    {conflict ? <div role="alert" className="calculation-actions">
      <span>{t.conflict}</span>
      <Button disabled={reloading} onClick={() => void refresh()}>{t.reload}</Button>
    </div> : !review && saveError}
    {panel === "history" ? <History view={view} parameters={parameters} /> : <>
      <div className="calculation-toolbar">
        <Input label={t.search} type="search" value={search} onChange={event => setSearch(event.target.value)} />
        <Checkbox label={t.changedOnly} checked={changedOnly} onChange={setChangedOnly} showLabel />
      </div>
      <div className="calculation-layout">
        <nav className="calculation-groups" aria-label={t.groups}>
          {view.sections.map(section => <Button key={section.key} aria-pressed={group === section.key && !search.trim()}
            onClick={() => { setGroup(section.key); setSearch(""); }}>
            <span>{section.label}</span><Badge>{section.parameters.filter(hasChanged).length}</Badge>
          </Button>)}
        </nav>
        <div className="calculation-sections">
          {!sections.length && <p role="status">{t.noMatches}</p>}
          {sections.map(section => <section key={section.key} aria-label={section.label}>
            <div className="calculation-actions">
              <h3>{section.label}</h3>
              {view.can_write && <Button size="compact" disabled={locked || !view.sections.find(s => s.key === section.key)?.parameters.some(p =>
                hasChanged(p) || Object.values(draft).some(row => row.key === p.key))}
                onClick={() => change(view.sections.find(s => s.key === section.key)!.parameters.flatMap(p => [
                  resetParameter(p), ...Object.keys(p.marketplaces).filter(scope =>
                    p.marketplaces[scope as Exclude<CalcScope, "">]?.changed || draft[settingId(p.key, scope as CalcScope)])
                    .map(scope => resetParameter(p, scope as CalcScope)),
                ]))}>{t.resetGroup}</Button>}
            </div>
            {section.parameters.map(parameter => <ParameterRow key={parameter.key} parameter={parameter}
              draft={draft} canWrite={view.can_write} locked={locked} change={change} reset={resetParameter} />)}
          </section>)}
        </div>
      </div>
    </>}
    {review && <Dialog open onOpenChange={open => { if (!open && !save.isPending) setReview(undefined); }}
      title={review.imported ? t.importTitle : t.reviewTitle} description={review.imported ? t.importText : t.reviewText}>
      {review.differences.length ? <>
        {review.imported && <Checkbox label={t.selectAll} checked={selected.size === review.differences.length}
          onChange={all => setSelected(new Set(all ? review.differences.map(row => settingId(row.key, row.scope)) : []))} showLabel />}
        <ul className="calculation-history calculation-review">
          {review.differences.map(row => {
            const id = settingId(row.key, row.scope);
            const parameter = parameters.get(row.key);
            if (!parameter) return null;
            return <li key={id}>
              {review.imported && <Checkbox label={t.editMarket(parameter.label, t.scopes[row.scope])} checked={selected.has(id)}
                onChange={checked => setSelected(current => {
                  const next = new Set(current);
                  if (checked) next.add(id); else next.delete(id);
                  return next;
                })} />}
              <strong>{parameter.label} · {t.scopes[row.scope]}</strong>
              <ValueChange parameter={parameter} before={row.before} after={
                review.imported && row.scope && row.reset && !selected.has(settingId(row.key)) ? parameter.value : row.after
              } />
            </li>;
          })}
        </ul>
        {saveError}
        <Button variant="primary" disabled={locked || !selected.size} onClick={() => save.mutate(review)}>{t.confirm}</Button>
      </> : <p role="status">{t.same}</p>}
    </Dialog>}
  </>;
}

function ValueChange({ parameter, before, after }: { parameter: CalcParameter; before: CalcValue; after: CalcValue }) {
  if (parameter.kind === "json") return <details><summary>{t.before} → {t.after}</summary>
    <pre>{inputValue(before, parameter.kind)}</pre><pre>{inputValue(after, parameter.kind)}</pre>
  </details>;
  return <span>{formatValue(parameter, before)} → {formatValue(parameter, after)}</span>;
}

function History({ view, parameters }: { view: CalcView; parameters: Map<string, CalcParameter> }) {
  const [group, setGroup] = useState(noGroup);
  const entries = view.history.filter(entry => group === noGroup || entry.key.startsWith(group + "."));
  return <>
    <Select label={t.historyGroup} value={group} onChange={setGroup} options={[
      { label: t.allGroups, value: noGroup }, ...view.sections.map(section => ({ label: section.label, value: section.key })),
    ]} />
    {entries.length ? <ol className="calculation-history">{entries.map(entry => {
      const parameter = parameters.get(entry.key);
      if (!parameter) return null;
      return <li key={entry.id}>
        <strong>{parameter.label} · {t.scopes[entry.scope]}</strong>
        <span>{entry.actor}</span><DateValue value={entry.at} time />
        <ValueChange parameter={parameter} before={entry.before} after={entry.after} />
      </li>;
    })}</ol> : <p>{t.emptyHistory}</p>}
  </>;
}

function ParameterRow({ parameter, draft, canWrite, locked, change, reset }: {
  parameter: CalcParameter;
  draft: Record<string, Draft>;
  canWrite: boolean;
  locked: boolean;
  change: (rows: Draft[]) => void;
  reset: (parameter: CalcParameter, scope?: CalcScope) => Draft;
}) {
  function row(entry: Entry, scope: CalcScope, metadata?: ReactNode) {
    const edit = draft[settingId(parameter.key, scope)];
    const raw = edit?.reset && scope ? draft[parameter.key]?.raw ?? inputValue(parameter.value, parameter.kind) :
      edit?.raw ?? inputValue(entry.value, parameter.kind);
    const parsed = parseValue(parameter, raw);
    const label = scope ? t.editMarket(parameter.label, t.scopes[scope]) : parameter.label;
    const update = (value: string) => change([{ key: parameter.key, scope, raw: value }]);
    return <div className="calculation-parameter" key={scope || parameter.key}>
      <div className="calculation-value">
        <ValueField parameter={parameter} raw={raw} value={entry.value} label={label} writable={canWrite}
          locked={locked} invalid={parsed === undefined} update={update} />
        {canWrite && parameter.unit && <span className="muted">{parameter.unit}</span>}
      </div>
      <div className="calculation-default">
        {metadata}
        {scope && !entry.changed && !edit && <span className="muted">{t.inherits}</span>}
        {entry.changed && <><Badge tone="info">{t.changed}</Badge><span>{entry.changed_by}</span><DateValue value={entry.changed_at} time /></>}
        {canWrite && <Button size="compact" aria-label={t.resetLabel(label)}
          disabled={locked || (scope ? !!edit?.reset || !entry.changed && !edit : raw === inputValue(parameter.default, parameter.kind))}
          onClick={() => change([reset(parameter, scope)])}>{scope ? t.resetMarket : t.reset}</Button>}
      </div>
    </div>;
  }
  return <div className="calculation-row" id={parameter.key}>
    {row(parameter, "", <span className="muted">{t.default} · {formatValue(parameter, parameter.default)}</span>)}
    <details className="calculation-help">
      <summary>{t.details}</summary>
      <p>{parameter.description}</p>
      <p className="muted">{parameter.key}</p>
      <div className="calculation-links"><strong>{t.screen}</strong>{parameter.uses.map(use =>
        <a key={use.label} href={use.href}>{use.label}</a>)}</div>
      {parameter.minimum && <p>{t.limits} · {formatValue(parameter, parameter.minimum)}–{formatValue(parameter, parameter.maximum)} · {formatValue(parameter, parameter.step)}</p>}
    </details>
    {!!parameter.scopes.length && <details className="calculation-help">
      <summary>{t.marketplaces}</summary>
      {Object.entries(parameter.marketplaces).map(([scope, entry]) => entry && row(entry, scope as CalcScope))}
    </details>}
  </div>;
}

function ValueField({ parameter, raw, value, label, writable, locked, invalid, update }: {
  parameter: CalcParameter;
  raw: string;
  value: CalcValue;
  label: string;
  writable: boolean;
  locked: boolean;
  invalid: boolean;
  update: (value: string) => void;
}) {
  if (parameter.key === "catalog.matrix_workbook") return <MatrixFormat raw={raw} label={label} disabled={!writable || locked} change={update} />;
  if (parameter.kind === "json") return <Textarea label={label} value={raw} readOnly={!writable} disabled={locked}
    error={invalid ? t.invalidJson : undefined} onChange={event => update(event.target.value)} rows={3} />;
  if (writable && (parameter.kind === "bool" || parameter.kind === "enum")) {
    const options = parameter.kind === "bool" ? [{ value: "true", label: t.yes }, { value: "false", label: t.no }] :
      parameter.options.map(option => ({ value: option, label: parameter.key === "shop.price_source" ? priceSources[option] ?? option : option }));
    return <Select label={label} value={raw} options={options} disabled={locked} onChange={update} />;
  }
  return <Input label={label} inputMode={parameter.kind === "int" || parameter.kind === "days" ? "numeric" : "decimal"}
    value={writable ? raw : parameter.key === "shop.price_source" ? priceSources[String(value)] ?? String(value) : formatValue(parameter, value)} readOnly={!writable} disabled={locked}
    error={writable && invalid ? t.invalid : undefined} onChange={event => update(event.target.value)} />;
}
