import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ApiError } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Input } from "../../ui/primitives";
import { decisionResult } from "../autopilot/decision-result";
import { DateValue } from "../../ui/Operations";
import { calculations as t } from "./calculation-copy";
import {
  calcKey, formatValue, inputValue, matchesCalculation, parseValue, useCalculationSettings,
  type CalcParameter, type CalcValue, type CalcView,
} from "./calculation-model";
import "./calculation-settings.css";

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
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [baseVersion, setBaseVersion] = useState<number>();
  const [saved, setSaved] = useState(false);
  const [reloading, setReloading] = useState(false);
  const parameters = new Map(view.sections.flatMap(section => section.parameters.map(p => [p.key, p])));
  const changes: Record<string, CalcValue> = {};
  let invalid = false;
  for (const [key, raw] of Object.entries(draft)) {
    const parameter = parameters.get(key);
    if (!parameter) continue;
    const parsed = parseValue(parameter, raw);
    if (parsed === undefined) invalid = true;
    else if (parsed !== parameter.value) changes[key] = parsed;
  }
  const keys = Object.keys(changes);
  const save = useMutation({
    mutationFn: () => {
      const version = baseVersion ?? view.version;
      return keys.every(key => changes[key] === parameters.get(key)?.default)
        ? decisionResult(api.POST("/v3/settings/calculations/reset", { body: { version, keys } }))
        : decisionResult(api.PUT("/v3/settings/calculations", { body: { version, changes } }));
    },
    onSuccess: data => {
      client.setQueryData(calcKey, data);
      setDraft({});
      setBaseVersion(undefined);
      setSaved(true);
      void client.invalidateQueries({ queryKey: ["platform"], predicate: query => query.queryKey[1] !== calcKey[1] });
    },
  });
  const conflict = save.error instanceof ApiError && save.error.status === 409 ||
    baseVersion !== undefined && view.version !== baseVersion;
  const locked = save.isPending || reloading || conflict;
  const sections = view.sections.map(section => ({
    ...section, parameters: section.parameters.filter(parameter => matchesCalculation(parameter, search)),
  })).filter(section => section.parameters.length);

  function change(key: string, value: string) {
    setSaved(false);
    save.reset();
    setBaseVersion(version => version ?? view.version);
    setDraft(current => ({ ...current, [key]: value }));
  }

  function discard() {
    setDraft({});
    setBaseVersion(undefined);
    save.reset();
  }

  async function refresh() {
    setReloading(true);
    if (await reload()) discard();
    setReloading(false);
  }

  return <>
    <div className="calculation-toolbar">
      <h2>{t.title}</h2>
      <Input label={t.search} type="search" value={search} onChange={event => setSearch(event.target.value)} />
      <div className="calculation-links">
        <a href="/settings?tab=attention">{t.attention}</a>
        {canSeeSync && <a href="/settings?tab=synchronizations">{t.sync}</a>}
      </div>
    </div>
    {!view.can_write && <p className="muted">{t.readonly}</p>}
    {view.can_write && <div className="calculation-actions">
      <Button variant="primary" disabled={!keys.length || invalid || locked} onClick={() => save.mutate()}>{t.save(keys.length)}</Button>
      <Button disabled={!Object.keys(draft).length || locked} onClick={discard}>{t.cancel}</Button>
      {saved && <span role="status">{t.saved}</span>}
    </div>}
    {conflict ? <div role="alert" className="calculation-actions">
      <span>{t.conflict}</span>
      <Button disabled={reloading} onClick={() => void refresh()}>{t.reload}</Button>
    </div> : save.error && <p role="alert">{save.error instanceof ApiError && save.error.status === 422 ? save.error.message || t.validation : t.error}</p>}
    {!sections.length && <p role="status">{t.noMatches}</p>}
    {sections.map((section, index) => <details key={`${section.key}:${!!search.trim()}`} open={!!search.trim() || index === 0}>
      <summary>{section.label}</summary>
      {section.parameters.map(parameter => <ParameterRow key={parameter.key} parameter={parameter}
        raw={draft[parameter.key] ?? inputValue(parameter.value)} canWrite={view.can_write} locked={locked}
        change={value => change(parameter.key, value)} />)}
    </details>)}
    <details>
      <summary>{t.history}</summary>
      {!view.history.length ? <p>{t.emptyHistory}</p> : <ol className="calculation-history">
        {view.history.map(entry => {
          const parameter = parameters.get(entry.key);
          if (!parameter) return null;
          return <li key={entry.id}>
            <strong>{parameter.label}</strong>
            <span>{entry.actor}</span>
            <DateValue value={entry.at} time />
            <span>{formatValue(parameter, entry.before)} → {formatValue(parameter, entry.after)}</span>
          </li>;
        })}
      </ol>}
    </details>
  </>;
}

function ParameterRow({ parameter, raw, canWrite, locked, change }: {
  parameter: CalcParameter;
  raw: string;
  canWrite: boolean;
  locked: boolean;
  change: (value: string) => void;
}) {
  const parsed = parseValue(parameter, raw);
  const simple = parameter.kind !== "bool" && parameter.kind !== "enum";
  return <div className="calculation-parameter">
    <div className="calculation-value">
      {simple || !canWrite ? <Input
        label={parameter.label} inputMode={parameter.kind === "int" || parameter.kind === "days" ? "numeric" : "decimal"}
        value={canWrite ? raw : formatValue(parameter, parameter.value)}
        readOnly={!canWrite} disabled={locked} aria-invalid={canWrite && parsed === undefined || undefined}
        onChange={event => change(event.target.value)}
      /> : <label className="calculation-select">
        {parameter.label}
        <select value={raw} disabled={locked} onChange={event => change(event.target.value)}>
          {parameter.kind === "bool" ? <>
            <option value="true">{t.yes}</option><option value="false">{t.no}</option>
          </> : parameter.options.map(option => <option key={option}>{option}</option>)}
        </select>
      </label>}
      {canWrite && parameter.unit && <span className="muted">{parameter.unit}</span>}
    </div>
    <div className="calculation-default">
      <span className="muted">{t.default} · {formatValue(parameter, parameter.default)}</span>
      {parameter.changed && <Badge tone="info">{t.changed}</Badge>}
      {canWrite && <Button size="compact" aria-label={t.resetLabel(parameter.label)} disabled={locked || parsed === parameter.default}
        onClick={() => change(inputValue(parameter.default))}>{t.reset}</Button>}
    </div>
    {canWrite && parsed === undefined && <span className="calculation-error" role="status">{t.invalid}</span>}
    <details className="calculation-help">
      <summary>{t.details}</summary>
      <p>{parameter.description}</p>
      <p><strong>{t.screen}</strong> · {parameter.screen}</p>
      {simple && <p>{t.limits} · {formatValue(parameter, parameter.minimum)}–{formatValue(parameter, parameter.maximum)} · {formatValue(parameter, parameter.step)}</p>}
    </details>
  </div>;
}
