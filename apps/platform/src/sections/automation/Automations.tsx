import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { SidePanel } from "../../ui/SidePanel";
import { Button, EmptyState, Input, Select, Switch } from "../../ui/primitives";
import { DateValue, State } from "../../ui/Operations";
import { k10 as t } from "./copy";
import { k10Result, useFields } from "./data";
import { K10Failure } from "./Failure";
import {
  automationKey,
  availableFields,
  cleanRule,
  eventEntity,
  exampleRule,
  validRule,
  type Catalog,
  type Condition,
  type Rule,
  type RuleInput,
  type Runs,
  type Trial,
} from "./model";
import { AutomationActions } from "./AutomationActions";
import "./k10.css";

export default function Automations({ me }: { me: Me }) {
  const writable = me.permissions.includes("automation.write");
  const query = useQuery({
    queryKey: automationKey,
    enabled: writable,
    queryFn: (): Promise<Catalog> =>
      k10Result<Catalog>(api.GET("/v3/automations")),
  });
  const [editing, setEditing] = useState<{
      rule?: Rule;
      body: RuleInput;
    }>(),
    [history, setHistory] = useState<Rule>();
  const client = useQueryClient();
  const toggle = useMutation({
    mutationFn: (rule: Rule) =>
      k10Result(
        api.PATCH("/v3/automations/{identity}", {
          params: { path: { identity: rule.id } },
          body: { version: rule.version, active: !rule.active },
        }),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: automationKey }),
  });
  if (!writable)
    return <EmptyState title={t.automations} reason={t.readOnly} />;
  const start = (index?: number) =>
    setEditing({
      body:
        index == null
          ? {
              name: "",
              trigger: query.data?.triggers[0]?.id ?? "",
              conditions: [],
              actions: [],
              active: true,
            }
          : { ...exampleRule(index), name: t.examples[index] },
    });
  return (
    <section className="stack k10-page" aria-label={t.automations}>
      <div className="row-between">
        <div>
          <h2>{t.automations}</h2>
          <p className="muted">{t.ruleHint}</p>
        </div>
        <Button disabled={!query.data} onClick={() => start()}>
          {t.newRule}
        </Button>
      </div>
      <State query={query} />
      <K10Failure error={toggle.error} />
      {query.data && !query.data.items.length && (
        <>
          <EmptyState title={t.emptyRules} reason={t.emptyRulesReason} />
          <div className="stack">
            {t.examples.map((label, index) => (
              <Button
                className="k10-example"
                key={label}
                onClick={() => start(index)}
              >
                {label}
              </Button>
            ))}
          </div>
        </>
      )}
      {query.data?.items.map((rule) => (
        <article className="k10-rule" key={rule.id}>
          <div className="k10-rule-title">
            <strong>{rule.name}</strong>
            <Switch
              label={rule.active ? t.active : t.inactive}
              checked={rule.active}
              disabled={toggle.isPending}
              onChange={() => toggle.mutate(rule)}
            />
          </div>
          <p>
            {t.when}:{" "}
            {query.data.triggers.find((trigger) => trigger.id === rule.trigger)
              ?.label ?? rule.trigger}
          </p>
          <div className="k10-meta">
            <span>
              {t.runs} <ExplainValue request={countRequest("work_queue", { view: "automations", rule_id: rule.id, status: "done" })}>
                {new Intl.NumberFormat("ru-RU").format(rule.run_count)}
              </ExplainValue>
            </span>
            <span>
              {t.lastRun}:{" "}
              {rule.last_run_at ? (
                <DateValue value={rule.last_run_at} time />
              ) : (
                t.never
              )}
            </span>
          </div>
          <p className={rule.last_error ? "k10-error" : "muted"}>
            {rule.last_error ? `${t.lastError}: ${rule.last_error}` : t.noError}
          </p>
          <div className="k10-actions">
            <Button
              onClick={() =>
                setEditing({
                  rule,
                  body: {
                    name: rule.name,
                    trigger: rule.trigger,
                    conditions: rule.conditions,
                    actions: rule.actions,
                    active: rule.active,
                  },
                })
              }
              aria-label={`${t.edit}: ${rule.name}`}
            >
              {t.edit}
            </Button>
            <Button
              onClick={() => setHistory(rule)}
              aria-label={`${t.history}: ${rule.name}`}
            >
              {t.history}
            </Button>
          </div>
        </article>
      ))}
      {editing && query.data && (
        <RuleEditor
          initial={editing.body}
          rule={editing.rule}
          catalog={query.data}
          close={() => setEditing(undefined)}
        />
      )}
      {history && (
        <RuleHistory rule={history} close={() => setHistory(undefined)} />
      )}
    </section>
  );
}
function RuleEditor({
  initial,
  rule,
  catalog,
  close,
}: {
  initial: RuleInput;
  rule?: Rule;
  catalog: Catalog;
  close: () => void;
}) {
  const [draft, setDraft] = useState(initial),
    [invalid, setInvalid] = useState(false),
    [trialResult, setTrialResult] = useState<Trial>();
  const entity = eventEntity(draft.trigger);
  const taskFields = useFields("task", entity === "task"),
    productFields = useFields("product", entity === "product");
  const fieldsQuery = entity === "task" ? taskFields : productFields;
  const fields = entity ? (fieldsQuery.data?.items ?? []) : [];
  const fieldsReady =
    !draft.actions.some((a) => a.type === "set_field") || fieldsQuery.isSuccess;
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      rule
        ? k10Result(
            api.PATCH("/v3/automations/{identity}", {
              params: { path: { identity: rule.id } },
              body: { ...cleanRule(draft), version: rule.version },
            }),
          )
        : k10Result(api.POST("/v3/automations", { body: cleanRule(draft) })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: automationKey });
      close();
    },
    onError: () => client.invalidateQueries({ queryKey: automationKey }),
  });
  const trial = useMutation({
    mutationFn: (): Promise<Trial> =>
      k10Result<Trial>(
        api.POST("/v3/automations/trial", { body: cleanRule(draft) }),
      ),
    onSuccess: setTrialResult,
  });
  function change(next: RuleInput) {
    setDraft(next);
    setTrialResult(undefined);
    setInvalid(false);
    trial.reset();
    save.reset();
  }
  function validate() {
    const valid = fieldsReady && validRule(draft, catalog, fields);
    setInvalid(!valid);
    return valid;
  }
  const trigger = catalog.triggers.find(
    (trigger) => trigger.id === draft.trigger,
  );
  const busy = save.isPending || trial.isPending;
  return (
    <SidePanel
      open
      close={() => {
        if (!busy) close();
      }}
      title={rule?.name ?? t.newRule}
      description={t.ruleHint}
      footer={
        <Button
          disabled={busy}
          onClick={() => {
            if (validate()) save.mutate();
          }}
        >
          {t.save}
        </Button>
      }
    >
      <form
        className="k10-editor"
        onSubmit={(e) => {
          e.preventDefault();
          if (validate()) save.mutate();
        }}
      >
        <fieldset disabled={busy}>
          <legend>{t.name}</legend>
          <div className="stack">
            <Input
              label={t.name}
              value={draft.name}
              maxLength={120}
              required
              onChange={(e) => change({ ...draft, name: e.target.value })}
            />
            <Switch
              label={t.active}
              checked={draft.active}
              onChange={(active) => change({ ...draft, active })}
            />
          </div>
        </fieldset>
        <fieldset disabled={busy}>
          <legend>{t.when}</legend>
          <Select
            label={t.when}
            value={draft.trigger}
            options={catalog.triggers.map((v) => ({
              value: v.id,
              label: v.label,
            }))}
            onChange={(trigger) =>
              change({
                ...draft,
                trigger,
                conditions: [],
                actions: draft.actions.filter((a) => a.type !== "set_field"),
              })
            }
          />
        </fieldset>
        <fieldset disabled={busy}>
          <legend>{t.if}</legend>
          <Conditions
            conditions={draft.conditions ?? []}
            catalog={catalog}
            trigger={draft.trigger}
            change={(conditions) => change({ ...draft, conditions })}
          />
        </fieldset>
        <fieldset disabled={busy}>
          <legend>{t.then}</legend>
          <AutomationActions
            actions={draft.actions}
            catalog={catalog}
            fields={availableFields(fields, draft)}
            eventFields={trigger?.fields ?? []}
            entityAllowed={!!entity}
            change={(actions) => change({ ...draft, actions })}
          />
        </fieldset>
        {entity && draft.actions.some((a) => a.type === "set_field") && (
          <State query={fieldsQuery} />
        )}
        {invalid && <p role="alert">{t.invalidRule}</p>}
        <K10Failure error={save.error} />
        <section className="stack">
          <Button
            type="button"
            disabled={busy}
            onClick={() => {
              if (validate()) trial.mutate();
            }}
          >
            {t.trial}
          </Button>
          <small className="muted">{t.trialHint}</small>
          <K10Failure error={trial.error} />
          {trialResult && (
            <div role="status" className="stack">
              <strong>
                {t.trialResult(trialResult.matched, trialResult.checked)}
              </strong>
              {!trialResult.examples.length && <p>{t.noMatches}</p>}
              {trialResult.examples.slice(0, 10).map((example, i) => (
                <article className="k10-rule" key={i}>
                  <DateValue value={example.at} time />
                  {Object.entries(example.fields).map(([key, value]) => (
                    <span key={key}>
                      {trigger?.fields.find((f) => f.id === key)?.label ?? key}:{" "}
                      {String(value)}
                    </span>
                  ))}
                </article>
              ))}
            </div>
          )}
        </section>
      </form>
    </SidePanel>
  );
}
function Conditions({
  conditions,
  trigger,
  catalog,
  change,
}: {
  conditions: Condition[];
  trigger: string;
  catalog: Catalog;
  change: (conditions: Condition[]) => void;
}) {
  const fields = catalog.triggers.find((t) => t.id === trigger)?.fields ?? [];
  const patch = (i: number, condition: Condition) =>
    change(conditions.map((old, j) => (i === j ? condition : old)));
  return (
    <div className="stack">
      {!conditions.length && <p className="muted">{t.noConditions}</p>}
      {conditions.map((condition, i) => {
        const field = fields.find((f) => f.id === condition.field),
          noValue = ["empty", "not_empty"].includes(condition.op);
        const choices =
          field?.type === "role"
            ? catalog.roles
            : field?.type === "status"
              ? catalog.statuses
              : undefined;
        return (
          <fieldset key={i}>
            <legend>
              {t.condition} {i + 1}
            </legend>
            <div className="stack">
              <Select
                label={`${t.field} ${i + 1}`}
                value={condition.field}
                options={fields.map((f) => ({ value: f.id, label: f.label }))}
                onChange={(field) => patch(i, { field, op: "eq", value: "" })}
              />
              <Select
                label={`${t.operator} ${i + 1}`}
                value={condition.op}
                options={catalog.operators.map((op) => ({
                  value: op.id,
                  label: op.label,
                }))}
                onChange={(op) =>
                  patch(i, {
                    ...condition,
                    op: op as Condition["op"],
                    value: ["empty", "not_empty"].includes(op) ? null : "",
                  })
                }
              />
              {!noValue &&
                (choices ? (
                  <Select
                    label={`${t.value} ${i + 1}`}
                    value={condition.value || "none"}
                    options={[
                      { value: "none", label: t.value },
                      ...choices.map((v) => ({ value: v.id, label: v.label })),
                    ]}
                    onChange={(value) =>
                      patch(i, {
                        ...condition,
                        value: value === "none" ? "" : value,
                      })
                    }
                  />
                ) : (
                  <Input
                    label={`${t.value} ${i + 1}`}
                    value={condition.value ?? ""}
                    maxLength={200}
                    inputMode={field?.type === "number" ? "decimal" : undefined}
                    onChange={(e) =>
                      patch(i, { ...condition, value: e.target.value })
                    }
                  />
                ))}
              <Button
                type="button"
                onClick={() => change(conditions.filter((_, n) => n !== i))}
              >
                {t.remove}: {t.condition} {i + 1}
              </Button>
            </div>
          </fieldset>
        );
      })}
      <Button
        type="button"
        disabled={conditions.length >= 10 || !fields.length}
        onClick={() =>
          change([...conditions, { field: fields[0].id, op: "eq", value: "" }])
        }
      >
        {t.addCondition}
      </Button>
    </div>
  );
}
function RuleHistory({ rule, close }: { rule: Rule; close: () => void }) {
  const query = useQuery({
    queryKey: [...automationKey, rule.id, "runs"],
    queryFn: (): Promise<Runs> =>
      k10Result<Runs>(
        api.GET("/v3/automations/{identity}/runs", {
          params: { path: { identity: rule.id } },
        }),
      ),
  });
  const filtered = useAttentionFilter(query.data?.items ?? [], (row) => !!row.attention);
  return (
    <SidePanel open close={close} title={t.history} description={rule.name}>
      <State query={query} />
      {query.data && !query.data.items.length && (
        <EmptyState title={t.emptyHistory} reason={t.historyReason} />
      )}
      <AttentionFilter {...filtered.controls} />
      {filtered.rows.map((run) => (
        <article className="k10-rule" key={run.event_key}>
          <strong>{run.status === "done" ? t.done : t.failedRun}</strong>
          <AttentionLabel signal={run.attention} />
          <DateValue value={run.at} time />
          <p className="k10-error">
            {typeof run.detail === "string"
              ? run.detail
              : Object.entries(run.detail)
                  .map(
                    ([key, value]) =>
                      `${key}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`,
                  )
                  .join(" · ")}
          </p>
        </article>
      ))}
    </SidePanel>
  );
}
