import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { pp3 } from "../../../i18n/pp3";
import { options as supplierOptions } from "../../supply/procurement-model";
import { ak12 as t } from "../../../i18n/ak12";
import { date } from "../../../lib/format";
import { Badge, Button, ButtonGroup, Input, Select, Textarea } from "../../../ui/primitives";
import { record as objectRecord } from "../../../ui/Operations";
import { result } from "../request";
import { committeeKey, ticket, type Schema } from "./model";
import { MutatingForm, SaveStatus, useCommitteeMutation } from "./shared";
import { type Item, options } from "./AgendaItem";

export function FinalizeForm({ item }: { item: Item }) {
  const [outcome, setOutcome] = useState<
    NonNullable<Schema["CommitteeFinalize"]["outcome"]> | "auto"
  >("auto");
  const [reason, setReason] = useState("");
  const [conditions, setConditions] = useState<Schema["LaunchCondition"][]>([]);
  const directory = useQuery({
    queryKey: [...committeeKey, "supplier-directory"],
    enabled: conditions.some((condition) => condition.supplier_rule?.kind === "fixed_supplier"),
    queryFn: () => result(api.GET("/v3/supply/procurement/suppliers")),
  });
  const save = useCommitteeMutation(() =>
    result(
      api.POST("/v3/assortment-committee/items/{identity}/finalize", {
        params: { path: { identity: item.id } },
        body: {
          ...ticket(item.version),
          reason,
          outcome: outcome === "auto" ? null : outcome,
          conditions,
        },
      }),
    ),
  );
  const update = (index: number, change: Partial<Schema["LaunchCondition"]>) =>
    setConditions((rows) =>
      rows.map((condition, position) =>
        position === index ? { ...condition, ...change } : condition,
      ),
    );
  const staffOptions = [
    { value: "none", label: t.choose },
    ...item.employee_options.map((person) => ({
      value: person.id,
      label: person.name,
    })),
  ];
  return (
    <div className="ak12-stack">
      <p className="muted">{t.finalizeHint}</p>
      <MutatingForm
        text={t.finalize}
        pending={save.isPending}
        disabled={conditions.some(
          (row) => !row.assignee_id || !row.verifier_id ||
            (row.supplier_rule?.kind === "fixed_supplier" && !row.supplier_rule.supplier_id) ||
            (row.supplier_rule?.kind === "max_unit_tco" && !row.supplier_rule.max_unit_tco),
        )}
        submit={() => save.mutate()}
      >
        <Select
          label={t.outcome}
          value={outcome}
          options={[
            { value: "auto", label: t.ballotResult },
            { value: "rework", label: t.outcomes.rework },
            { value: "reject", label: t.outcomes.reject },
          ]}
          onChange={(value) => {
            setOutcome(value as typeof outcome);
            if (value !== "auto") setConditions([]);
          }}
        />
        <Textarea
          label={t.reason}
          required={outcome !== "auto"}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
        {conditions.map((condition, index) => (
          <fieldset className="ak12-form" key={index}>
            <legend>{t.conditions}</legend>
            <Textarea
              label={t.condition}
              value={condition.description}
              required
              onChange={(event) =>
                update(index, { description: event.target.value })
              }
            />
            <div className="ak12-fields">
              <Select
                label={t.stage}
                options={options(t.conditionsStage)}
                value={condition.stage}
                onChange={(value) =>
                  update(index, {
                    stage: value as Schema["LaunchCondition"]["stage"],
                    ...(value === "before_sku" ? { supplier_rule: null } : {}),
                  })
                }
              />
              <Input
                label={t.deadline}
                type="date"
                value={condition.due_on}
                required
                onChange={(event) =>
                  update(index, { due_on: event.target.value })
                }
              />
              <Select
                label={t.assignee}
                options={staffOptions}
                value={condition.assignee_id || "none"}
                onChange={(value) =>
                  update(index, { assignee_id: value === "none" ? "" : value })
                }
              />
              <Select
                label={t.verifier}
                options={staffOptions}
                value={condition.verifier_id || "none"}
                onChange={(value) =>
                  update(index, { verifier_id: value === "none" ? "" : value })
                }
              />
            </div>
            {condition.stage !== "before_sku" && <div className="ak12-fields">
              <Select label={pp3.rule} value={condition.supplier_rule?.kind ?? "manual"}
                options={[{ value: "manual", label: pp3.noRule }, ...options(pp3.rules)]}
                onChange={(value) => update(index, { supplier_rule: value === "manual" ? null : {
                  kind: value as Schema["SupplierRule-Input"]["kind"],
                } })} />
              {condition.supplier_rule?.kind === "fixed_supplier" &&
                <Select label={pp3.selectExisting} value={condition.supplier_rule.supplier_id ?? "none"}
                  options={[{ value: "none", label: directory.isPending ? pp3.suppliersLoading : t.choose },
                    ...supplierOptions(objectRecord(directory.data?.data).items)]}
                  onChange={(value) => update(index, { supplier_rule: {
                    kind: "fixed_supplier", supplier_id: value === "none" ? null : value,
                  } })} />}
              {condition.supplier_rule?.kind === "max_unit_tco" &&
                <Input label={pp3.unitCost} type="number" min={0} step="0.01" required
                  value={condition.supplier_rule.max_unit_tco ?? ""}
                  onChange={(event) => update(index, { supplier_rule: {
                    kind: "max_unit_tco", max_unit_tco: event.target.value,
                  } })} />}
            </div>}
            <div>
              <Button
                onClick={() =>
                  setConditions((rows) => rows.filter((_, i) => i !== index))
                }
              >
                {t.remove}
              </Button>
            </div>
          </fieldset>
        ))}
        {outcome === "auto" && (
          <div>
            <Button
              disabled={
                !item.employee_options.length || conditions.length >= 20
              }
              onClick={() =>
                setConditions((rows) => [
                  ...rows,
                  {
                    description: "",
                    stage: "before_sku",
                    assignee_id: "",
                    verifier_id: "",
                    due_on: "",
                  },
                ])
              }
            >
              {t.addCondition}
            </Button>
          </div>
        )}
      </MutatingForm>
      <SaveStatus mutation={save} />
    </div>
  );
}

export function ItemActions({ item }: { item: Item }) {
  const [action, setAction] = useState<Schema["ItemAction"]["action"] | null>(
    null,
  );
  const [reason, setReason] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/items/{identity}/actions", {
          params: { path: { identity: item.id } },
          body: { ...ticket(item.version), action: action!, reason },
        }),
      ),
    () => setAction(null),
  );
  return (
    <div className="ak12-stack">
      <ButtonGroup>
        <Button
          onClick={() => setAction(action === "postpone" ? null : "postpone")}
        >
          {t.postpone}
        </Button>
        <Button
          onClick={() => setAction(action === "withdraw" ? null : "withdraw")}
        >
          {t.withdraw}
        </Button>
      </ButtonGroup>
      {action && (
        <MutatingForm
          pending={save.isPending}
          text={action === "postpone" ? t.postpone : t.withdraw}
          submit={() => save.mutate()}
        >
          <Textarea
            label={t.reason}
            value={reason}
            required
            onChange={(event) => setReason(event.target.value)}
          />
        </MutatingForm>
      )}
      <SaveStatus mutation={save} />
    </div>
  );
}

export function Decision({
  item,
  allowVerification = false,
}: {
  item: Item;
  allowVerification?: boolean;
}) {
  const decision = item.decision;
  if (!decision) return <p>{item.reason || t.noteMissing}</p>;
  return (
    <div className="ak12-stack">
      <p>
        <strong>{t.outcomes[decision.outcome]}</strong> · {t.tally}{" "}
        {decision.quorum.counted}/{decision.quorum.minimum}
      </p>
      {decision.reason && <p>{decision.reason}</p>}
      {decision.system_reason && <p>{decision.system_reason}</p>}
      {decision.score != null && (
        <p>
          {t.score} · {decision.score}/100
        </p>
      )}
      {!!decision.conditions.length && (
        <ul className="ak12-list">
          {decision.conditions.map((condition) => (
            <li key={condition.id}>
              <div>
                <strong>{condition.description}</strong>
                <small className="muted">
                  {t.conditionsStage[condition.stage]} ·{" "}
                  {date(condition.due_on)} ·{" "}
                  {condition.status === "verified"
                    ? t.conditionVerified
                    : condition.status === "expired" ? "Основание просрочено" : t.conditionOpen}
                  {condition.valid_until && ` · Действует до ${date(condition.valid_until)}`}
                </small>
                {allowVerification && condition.can_verify && (
                  <VerifyCondition condition={condition} />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function VerifyCondition({
  condition,
}: {
  condition: Schema["ConditionView"];
}) {
  const [evidence, setEvidence] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const save = useCommitteeMutation(() =>
    result(
      api.POST("/v3/assortment-committee/conditions/{identity}/verify", {
        params: { path: { identity: condition.id } },
        body: { ...ticket(condition.version), evidence, valid_until: validUntil || null },
      }),
    ),
  );
  return (
    <div className="ak12-stack">
      <MutatingForm
        pending={save.isPending}
        text={t.verify}
        submit={() => save.mutate()}
      >
        <Textarea
          label={t.evidence}
          required
          value={evidence}
          onChange={(event) => setEvidence(event.target.value)}
        />
        <Input type="date" label="Основание действует до" value={validUntil} onChange={event => setValidUntil(event.target.value)} />
      </MutatingForm>
      <SaveStatus mutation={save} />
    </div>
  );
}

export function Votes({ item }: { item: Item }) {
  if (item.votes.length)
    return (
      <ul className="ak12-list">
        {item.votes.map((vote, index) => (
          <li key={index}>
            <div>
              <strong>
                {vote.member} · {t.choices[vote.choice]}
              </strong>
              <small className="muted">
                {t.voteVersion(vote.revision)} · {date(vote.created_at)}
              </small>
              {vote.comment && <p>{vote.comment}</p>}
              {vote.special_opinion && (
                <p>
                  {t.specialOpinion}: {vote.special_opinion}
                </p>
              )}
            </div>
          </li>
        ))}
      </ul>
    );
  if (item.state === "open")
    return (
      <ul className="ak12-list">
        {item.members
          .filter((member) => member.voting)
          .map((member) => (
            <li key={member.id}>
              <span>{member.name}</span>
              <Badge>{member.responded ? t.voted : t.awaitingVote}</Badge>
            </li>
          ))}
      </ul>
    );
  return <p className="muted">{t.noVotes}</p>;
}
