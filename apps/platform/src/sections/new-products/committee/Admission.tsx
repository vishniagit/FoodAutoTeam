import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { ak12 as t } from "../../../i18n/ak12";
import { date, money } from "../../../lib/format";
import {
  Badge,
  Button,
  ButtonGroup,
  Card,
  Checkbox,
  Input,
  PageHeader,
  Select,
  Textarea,
} from "../../../ui/primitives";
import { result } from "../request";
import { safeLink } from "../model";
import { IRCosts, Sources } from "./AgendaItem";
import {
  committeeKey,
  committeePath,
  inputInstant,
  state,
  ticket,
  type Schema,
} from "./model";
import { Load, MutatingForm, SaveStatus, useCommitteeMutation } from "./shared";

const defaultDeadline = () =>
  new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10);
const options = <T extends string>(labels: Record<T, string>) =>
  (Object.keys(labels) as T[]).map((value) => ({
    value,
    label: labels[value],
  }));

export default function Admission({
  ideaId,
  go,
}: {
  ideaId: string;
  go?: (path: string) => void;
}) {
  const params = { path: { identity: ideaId } };
  const query = useQuery({
    queryKey: [...committeeKey, "case", ideaId],
    queryFn: () =>
      result(
        api.GET("/v3/new-products/ideas/{identity}/committee", { params }),
      ),
  });
  return (
    <div className="ak12-stack">
      {go && (
        <PageHeader
          level={2}
          title={query.data?.title ?? t.review}
          subtitle={t.review}
          action={
            <Button onClick={() => go(committeePath())}>{t.backList}</Button>
          }
        />
      )}
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {query.data && (query.data.managed || query.data.can_manage) && (
        <CaseEditor current={query.data} />
      )}
    </div>
  );
}

type Form =
  Schema["Triage"]["action"] | "market" | "finance" | "filter" | "concept";

function CaseEditor({ current }: { current: Schema["CaseView"] }) {
  const [shown, show] = useState<Form | null>(null);
  const params = { path: { identity: current.idea_id } };
  type TriageArgs = Pick<Schema["Triage"], "action" | "reason" | "due_at">;
  const triage = useCommitteeMutation(
    (body: TriageArgs) =>
      result(
        api.POST("/v3/new-products/ideas/{identity}/committee/triage", {
          params,
          body: { ...ticket(current.version), ...body },
        }),
      ),
    () => show(null),
  );
  const button = (kind: Form, label: string) => (
    <Button key={kind} onClick={() => show(shown === kind ? null : kind)}>
      {label}
    </Button>
  );
  return (
    <Card title={t.review}>
      <div className="ak12-stack">
        <div className="row np-wrap">
          <Badge>{state(current.state)}</Badge>
          {current.filter_result && (
            <Badge>
              {t.filters[current.filter_result as keyof typeof t.filters]}
            </Badge>
          )}
        </div>
        {current.reason && <p>{current.reason}</p>}
        {current.changed && <p role="status">{t.stale}</p>}
        {current.due_at && (
          <p>
            {t.deadline} · {date(current.due_at)}
          </p>
        )}
        {current.research_at && (
          <p>
            {t.researchDate} {date(current.research_at)}
          </p>
        )}
        {current.research_reason && (
          <p className="muted">{current.research_reason}</p>
        )}
        {current.research_preview && (
          <details>
            <summary>{t.sourceReport}</summary>
            <div className="ak12-stack">
              <p>{current.research_preview.market}</p>
              {current.research_preview.shelf_price && (
                <p>
                  {t.shelf} ·{" "}
                  {money(current.research_preview.shelf_price.typical_rub)}
                </p>
              )}
              <ul className="ak12-list">
                {current.research_preview.observations.map((row, index) => {
                  const href = safeLink(row.source_url);
                  return (
                    <li key={index}>
                      <span>
                        {row.name} · {row.weight} · {money(row.price_rub)}
                      </span>
                      {href && (
                        <a href={href} target="_blank" rel="noreferrer">
                          {t.source}
                        </a>
                      )}
                    </li>
                  );
                })}
              </ul>
              {current.research_preview.economics && (
                <IRCosts economics={current.research_preview.economics} />
              )}
              <Sources urls={current.research_preview.sources} />
            </div>
          </details>
        )}
        {current.managed && (
          <ul className="ak12-list">
            <li>
              <div>
                <strong>{t.marketReview}</strong>
                <small className="muted">
                  {current.market_review?.conclusion ?? t.noReview}
                </small>
              </div>
            </li>
            <li>
              <div>
                <strong>{t.financeReview}</strong>
                <small className="muted">
                  {current.finance_review?.conclusion ??
                    (current.finance_review
                      ? current.finance_review.confirmed
                        ? t.confirmed
                        : t.reviewed
                      : t.noReview)}
                </small>
              </div>
            </li>
          </ul>
        )}
        <ButtonGroup>
          {!current.managed && current.can_manage && button("enroll", t.enroll)}
          {current.can_submit && button("submit", t.submit)}
          {current.can_triage && button("approve", t.triage)}
          {current.can_triage && button("return", t.return)}
          {current.can_market_review && button("market", t.marketReview)}
          {current.can_finance_review && button("finance", t.financeReview)}
          {current.can_filter && button("filter", t.review)}
          {current.can_edit && button("concept", t.editConcept)}
        </ButtonGroup>
        {(shown === "enroll" ||
          shown === "submit" ||
          shown === "approve" ||
          shown === "return") && (
          <TriageForm
            key={shown}
            action={shown}
            submit={triage.mutate}
            pending={triage.isPending}
          />
        )}
        <SaveStatus mutation={triage} />
        {shown === "market" && current.research_ref && (
          <MarketEditor current={current} close={() => show(null)} />
        )}
        {shown === "finance" && current.research_ref && (
          <FinanceEditor current={current} close={() => show(null)} />
        )}
        {shown === "filter" && (
          <FilterEditor current={current} close={() => show(null)} />
        )}
        {shown === "concept" && (
          <ConceptEditor current={current} close={() => show(null)} />
        )}
      </div>
    </Card>
  );
}

function TriageForm({
  action,
  submit,
  pending,
}: {
  action: Schema["Triage"]["action"];
  submit: (
    data: Pick<Schema["Triage"], "action" | "reason" | "due_at">,
  ) => void;
  pending: boolean;
}) {
  const [reason, setReason] = useState("");
  const [due, setDue] = useState(defaultDeadline);
  const label = {
    enroll: t.enroll,
    submit: t.submit,
    approve: t.triage,
    return: t.return,
  }[action];
  return (
    <MutatingForm
      text={label}
      pending={pending}
      submit={() =>
        submit({
          action,
          reason,
          due_at:
            action === "approve"
              ? inputInstant(`${due}T18:00`, "Europe/Moscow")
              : null,
        })
      }
    >
      {action !== "enroll" && (
        <Textarea
          label={t.reason}
          value={reason}
          required={action === "return"}
          onChange={(event) => setReason(event.target.value)}
        />
      )}
      {action === "approve" && (
        <Input
          label={t.deadline}
          type="date"
          value={due}
          required
          onChange={(event) => setDue(event.target.value)}
        />
      )}
    </MutatingForm>
  );
}

function ConceptEditor({
  current,
  close,
}: {
  current: Schema["CaseView"];
  close: () => void;
}) {
  const [title, setTitle] = useState(current.title);
  const [concept, setConcept] = useState(current.concept ?? "");
  const [category, setCategory] = useState(current.category ?? "");
  const [audience, setAudience] = useState(current.audience ?? "");
  const mutation = useCommitteeMutation(
    () =>
      result(
        api.PUT("/v3/new-products/ideas/{identity}/committee/concept", {
          params: { path: { identity: current.idea_id } },
          body: {
            ...ticket(current.version),
            title,
            concept,
            category,
            audience,
          },
        }),
      ),
    close,
  );
  return (
    <>
      <MutatingForm
        pending={mutation.isPending}
        submit={() => mutation.mutate()}
      >
        <Input
          label={t.titleField}
          value={title}
          required
          minLength={3}
          maxLength={200}
          onChange={(event) => setTitle(event.target.value)}
        />
        <Textarea
          label={t.concept}
          value={concept}
          required
          minLength={3}
          maxLength={4000}
          onChange={(event) => setConcept(event.target.value)}
        />
        <div className="ak12-fields">
          <Input
            label={t.category}
            value={category}
            maxLength={100}
            onChange={(event) => setCategory(event.target.value)}
          />
          <Input
            label={t.audience}
            value={audience}
            maxLength={300}
            onChange={(event) => setAudience(event.target.value)}
          />
        </div>
      </MutatingForm>
      <SaveStatus mutation={mutation} />
    </>
  );
}

function FilterEditor({
  current,
  close,
}: {
  current: Schema["CaseView"];
  close: () => void;
}) {
  const [outcome, setOutcome] =
    useState<Schema["AdmissionFilter"]["outcome"]>("pass");
  const [reason, setReason] = useState("");
  const [due, setDue] = useState(defaultDeadline);
  const mutation = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/new-products/ideas/{identity}/committee/filter", {
          params: { path: { identity: current.idea_id } },
          body: {
            ...ticket(current.version),
            outcome,
            reason,
            due_at:
              outcome === "rework"
                ? inputInstant(`${due}T18:00`, "Europe/Moscow")
                : null,
          },
        }),
      ),
    close,
  );
  return (
    <>
      <MutatingForm
        pending={mutation.isPending}
        submit={() => mutation.mutate()}
      >
        <Select
          label={t.outcome}
          value={outcome}
          options={options(t.filters)}
          onChange={(value) => setOutcome(value as typeof outcome)}
        />
        <Textarea
          label={t.reason}
          value={reason}
          required
          maxLength={2000}
          onChange={(event) => setReason(event.target.value)}
        />
        {outcome === "rework" && (
          <Input
            label={t.deadline}
            type="date"
            value={due}
            required
            onChange={(event) => setDue(event.target.value)}
          />
        )}
      </MutatingForm>
      <SaveStatus mutation={mutation} />
    </>
  );
}

function MarketEditor({
  current,
  close,
}: {
  current: Schema["CaseView"];
  close: () => void;
}) {
  const [checked, setChecked] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [inputs, setInputs] = useState({
    conclusion: current.market_review?.conclusion ?? "",
    category_exception: "",
    conflict_disclosure: "",
    risks: "",
    cannibalization: "",
    packaging: "",
    manual_forecast: "",
    forecast_basis: "",
  });
  const [factor, setFactor] = useState("");
  const [planned, setPlanned] = useState<Record<string, string>>({});
  const channels = ["wb", "ozon", "ym", "other"] as const;
  const [analogs, setAnalogs] = useState<Schema["Analog"][]>([]);
  const changeAnalog = (index: number, patch: Partial<Schema["Analog"]>) =>
    setAnalogs((rows) =>
      rows.map((value, position) =>
        index === position ? { ...value, ...patch } : value,
      ),
    );
  const mutation = useCommitteeMutation(
    () =>
      result(
        api.PUT("/v3/new-products/ideas/{identity}/committee/market-review", {
          params: { path: { identity: current.idea_id } },
          body: {
            ...ticket(current.version),
            ...inputs,
            research_ref: current.research_ref!,
            price_verified: checked,
            critical_blocker: blocked,
            analogs,
            planned_units: Object.fromEntries(Object.entries(planned).filter(([, value]) => value !== "").map(([key, value]) => [key, Number(value)])),
            season_start_factor: factor || null,
          },
        }),
      ),
    close,
  );
  const field = (
    name: keyof typeof inputs,
    label: string,
    required = false,
  ) => (
    <Textarea
      key={name}
      label={label}
      value={inputs[name]}
      required={required}
      maxLength={2000}
      onChange={(event) => setInputs({ ...inputs, [name]: event.target.value })}
    />
  );
  return (
    <>
      <MutatingForm
        pending={mutation.isPending}
        submit={() => mutation.mutate()}
      >
        {field("conclusion", t.marketReview, true)}
        <Checkbox
          label={t.pricesVerified}
          showLabel
          checked={checked}
          onChange={setChecked}
        />
        {field("category_exception", t.categoryException)}
        <Checkbox
          label={t.criticalBlocker}
          showLabel
          checked={blocked}
          onChange={setBlocked}
        />
        <div className="ak12-fields">
          {field("risks", t.risks)}
          {field("cannibalization", t.cannibalization)}
          {field("packaging", t.packaging)}
          {field("conflict_disclosure", t.conflict)}
        </div>
        <fieldset className="ak12-form">
          <legend>{t.forecast}</legend>
          {analogs.map((analog, index) => (
            <div className="ak12-fields" key={index}>
              <Input
                label={t.sku}
                value={analog.sku_id}
                required
                onChange={(event) =>
                  changeAnalog(index, { sku_id: event.target.value })
                }
              />
              <Select
                label={t.channel}
                value={analog.channel}
                options={options(t.channels)}
                onChange={(value) =>
                  changeAnalog(index, {
                    channel: value as Schema["Analog"]["channel"],
                  })
                }
              />
              <Input
                label={t.evidence}
                value={analog.selection_basis}
                required
                onChange={(event) =>
                  changeAnalog(index, { selection_basis: event.target.value })
                }
              />
              <div>
                <Button
                  onClick={() =>
                    setAnalogs((rows) => rows.filter((_, i) => i !== index))
                  }
                >
                  {t.remove}
                </Button>
              </div>
            </div>
          ))}
          <div>
            <Button
              disabled={analogs.length >= 12}
              onClick={() =>
                setAnalogs((rows) => [
                  ...rows,
                  { sku_id: "", channel: "wb", selection_basis: "" },
                ])
              }
            >
              {t.analogue}
            </Button>
          </div>
          <Input
            label={t.seasonFactor}
            type="number"
            min="0.01"
            max="10"
            step="0.01"
            value={factor}
            onChange={(event) => setFactor(event.target.value)}
          />
          {field("forecast_basis", t.evidence)}
          {field("manual_forecast", t.manualForecast)}
          <details>
            <summary>План продаж в штуках</summary>
            {channels.map(channel => <fieldset key={channel}>
              <legend>{t.channels[channel]}</legend>
              <div className="ak12-fields">
                {[30, 60, 90].map(days => {
                  const key = `${channel}:${days}`;
                  return <Input key={key} type="number" min="0" max="10000000" step="1"
                    label={`${days} дней`} value={planned[key] ?? ""}
                    onChange={event => setPlanned({ ...planned, [key]: event.target.value })} />;
                })}
              </div>
            </fieldset>)}
          </details>
        </fieldset>
      </MutatingForm>
      <SaveStatus mutation={mutation} />
    </>
  );
}

const newScenario = (): Schema["CommitteeScenario"] => ({
  channel: "wb",
  scenario: "base",
  seller_revenue: "",
  purchase: "",
  packaging: "",
  delivery: "",
  marketplace_fees: "",
  ads: "",
  returns: "",
  tax: "",
  fixed_cost: null,
  basis: "",
});

function FinanceEditor({
  current,
  close,
}: {
  current: Schema["CaseView"];
  close: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const [conclusion, setConclusion] = useState(
    current.finance_review?.conclusion ?? "",
  );
  const [scenarios, setScenarios] = useState<Schema["CommitteeScenario"][]>([]);
  const mutation = useCommitteeMutation(
    () =>
      result(
        api.PUT("/v3/new-products/ideas/{identity}/committee/finance-review", {
          params: { path: { identity: current.idea_id } },
          body: {
            ...ticket(current.version),
            research_ref: current.research_ref!,
            conclusion,
            confirmed,
            scenarios,
          },
        }),
      ),
    close,
  );
  const update = (index: number, patch: Partial<Schema["CommitteeScenario"]>) =>
    setScenarios((rows) =>
      rows.map((value, position) =>
        index === position ? { ...value, ...patch } : value,
      ),
    );
  return (
    <>
      <MutatingForm
        pending={mutation.isPending}
        submit={() => mutation.mutate()}
      >
        <Textarea
          label={t.financeReview}
          value={conclusion}
          required
          maxLength={2000}
          onChange={(event) => setConclusion(event.target.value)}
        />
        <Checkbox
          label={t.confirmed}
          showLabel
          checked={confirmed}
          onChange={setConfirmed}
        />
        {scenarios.map((row, index) => (
          <fieldset key={index} className="ak12-form">
            <legend>{`${t.scenario} ${index + 1}`}</legend>
            <div className="ak12-fields">
              <Select
                label={t.scenario}
                value={row.scenario}
                options={options(t.scenarioKinds)}
                onChange={(scenario) =>
                  update(index, { scenario: scenario as typeof row.scenario })
                }
              />
              <Select
                label={t.channel}
                value={row.channel}
                options={options(t.channels)}
                onChange={(channel) =>
                  update(index, { channel: channel as typeof row.channel })
                }
              />
              <Input
                label={t.sellerRevenue}
                value={row.seller_revenue}
                type="number"
                min="0.01"
                required
                step="0.01"
                onChange={(event) =>
                  update(index, { seller_revenue: event.target.value })
                }
              />
              {(Object.keys(t.expenses) as (keyof typeof t.expenses)[]).map(
                (name) => (
                  <Input
                    key={name}
                    label={`${t.expenses[name]}, ₽`}
                    value={row[name] ?? ""}
                    type="number"
                    min="0"
                    step="0.01"
                    required={name !== "fixed_cost"}
                    onChange={(event) =>
                      update(index, { [name]: event.target.value || null })
                    }
                  />
                ),
              )}
            </div>
            <Textarea
              label={t.evidence}
              required
              value={row.basis}
              onChange={(event) => update(index, { basis: event.target.value })}
            />
            <div>
              <Button
                onClick={() =>
                  setScenarios((rows) => rows.filter((_, i) => i !== index))
                }
              >
                {t.remove}
              </Button>
            </div>
          </fieldset>
        ))}
        <div>
          <Button
            disabled={scenarios.length >= 12}
            onClick={() => setScenarios((rows) => [...rows, newScenario()])}
          >
            {t.scenarioAdd}
          </Button>
        </div>
      </MutatingForm>
      <SaveStatus mutation={mutation} />
    </>
  );
}
