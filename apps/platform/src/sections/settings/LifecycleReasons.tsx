import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, Checkbox, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Failure } from "../../ui/Operations";
import { useStatusReasons } from "../products/status-api";
import { decisionResult } from "../autopilot/decision-result";
import { calcKey, useCalculationSettings } from "./calculation-model";
import { calculations as c } from "./calculation-copy";
import { lifecycleReasonCopy as t } from "./lifecycle-reason-copy";

export const reasonKey = "catalog.lifecycle_reasons";
type Reason = components["schemas"]["StatusReason"];
type Draft = Omit<Reason, "id" | "system" | "resume_days"> & { id: string; days: string };

export default function LifecycleReasons({ me }: { me: Me }) {
  const canWrite = me.permissions.includes("calc_settings.write") &&
    (me.effective_roles ?? me.roles).some(role => role === "head" || role === "admin");
  const settings = useCalculationSettings(canWrite);
  const query = useStatusReasons(me, canWrite);
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft>();
  const [previous, setPrevious] = useState<Reason>();
  const [version, setVersion] = useState(0);
  const [preview, setPreview] = useState(false);
  const parameter = settings.data?.sections.flatMap(section => section.parameters).find(p => p.key === reasonKey);
  const save = useMutation({
    mutationFn: (value: Draft) => {
      const rows = JSON.parse(String(parameter?.value ?? "{}")) as Record<string, unknown>;
      rows[value.id] = { label: value.label.trim(), hidden: value.hidden, action: value.action,
        resume_days: value.action === "paused" && value.days !== "" ? Number(value.days) : null };
      return decisionResult(api.PUT("/v3/settings/calculations", {
        body: { version, changes: { [reasonKey]: JSON.stringify(rows) } },
      }));
    },
    onSuccess: data => {
      client.setQueryData(calcKey, data);
      void client.invalidateQueries({ queryKey: ["platform", "products"] });
      setDraft(undefined);
    },
  });
  const edit = (row?: Reason) => {
    setPrevious(row);
    setVersion(settings.data?.version ?? 0);
    setPreview(false);
    save.reset();
    setDraft(row ? { ...row, days: row.resume_days?.toString() ?? "" } :
      { id: "", label: "", hidden: false, action: null, days: "" });
  };
  const canSave = draft && /^[a-z][a-z0-9_]{1,29}$/.test(draft.id) && draft.label.trim() &&
    (previous || !query.data?.some(row => row.id === draft.id)) &&
    (draft.action !== "paused" || !draft.days || (/^\d+$/.test(draft.days) && Number(draft.days) <= 3650));
  return <Card title={t.title}>
    <div className="stack">
      <QueryState pending={query.isPending || canWrite && settings.isPending} error={query.error || settings.error}
        retry={() => { void query.refetch(); if (canWrite) void settings.refetch(); }} />
      {query.data && <ul className="calculation-history">{query.data.map(row => <li key={row.id}>
        <strong>{row.label}</strong>
        <span>{row.action ? t.actions[row.action] : t.chooseAction}
          {row.action === "paused" && ` · ${row.resume_days === null ? t.chooseDate : t.days(row.resume_days)}`}
        </span>
        {row.hidden && <Badge>{t.hidden}</Badge>}
        {canWrite && <Button size="compact" disabled={!parameter} aria-label={t.editLabel(row.label)} onClick={() => edit(row)}>{t.edit}</Button>}
      </li>)}</ul>}
      {canWrite && <Button disabled={!parameter || !query.data} onClick={() => edit()}>{t.add}</Button>}
    </div>
    {draft && <Dialog open title={previous ? t.edit : t.add} description={preview ? c.reviewText : t.hint}
      onOpenChange={open => { if (!open && !save.isPending) setDraft(undefined); }}>
      <div className="stack">
        {preview ? <>
          <p>{previous?.label ?? c.unset} → {draft.label.trim()}</p>
          <p>{previous?.action ? t.actions[previous.action] : c.unset} → {draft.action ? t.actions[draft.action] : c.unset}</p>
          <p>{previous?.resume_days == null ? c.unset : t.days(previous.resume_days)} → {draft.action === "paused" && draft.days ? t.days(Number(draft.days)) : c.unset}</p>
          <p>{previous?.hidden ? t.hidden : t.visible} → {draft.hidden ? t.hidden : t.visible}</p>
          <div className="calculation-actions">
            <Button variant="primary" disabled={save.isPending} onClick={() => save.mutate(draft)}>{c.confirm}</Button>
            <Button disabled={save.isPending} onClick={() => { setPreview(false); save.reset(); }}>{c.cancel}</Button>
          </div>
        </> : <>
          <Input label={t.code} value={draft.id} readOnly={!!previous} maxLength={30}
            autoCapitalize="none" onChange={event => setDraft({ ...draft, id: event.target.value })} />
          <Input label={t.label} value={draft.label} maxLength={120}
            onChange={event => setDraft({ ...draft, label: event.target.value })} />
          <Select label={t.defaultAction} value={draft.action ?? "none"}
            options={[{ label: c.unset, value: "none" }, ...Object.entries(t.actions).map(([value, label]) => ({ value, label }))]}
            onChange={value => setDraft({ ...draft, action: value === "none" ? null : value as Reason["action"] })} />
          {draft.action === "paused" && <Input label={t.defaultDays} value={draft.days} inputMode="numeric"
            onChange={event => setDraft({ ...draft, days: event.target.value })} />}
          <Checkbox label={t.hide} checked={draft.hidden} onChange={hidden => setDraft({ ...draft, hidden })} showLabel />
          <Button variant="primary" disabled={!canSave} onClick={() => setPreview(true)}>{c.reviewTitle}</Button>
        </>}
        <Failure error={save.error} />
      </div>
    </Dialog>}
  </Card>;
}
