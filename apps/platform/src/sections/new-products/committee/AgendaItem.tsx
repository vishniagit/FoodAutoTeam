import { ExplainValue } from "../../../explain/ExplainValue";
import { snapshotPeriod } from "../../../explain/screen";
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api } from "../../../api/client";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { pp3 } from "../../../i18n/pp3";
import { options as supplierOptions } from "../../supply/procurement-model";
import { ak3 } from "../../../i18n/ak3";
import { Tabs } from "../../../ui/ContentTabs";
import { LaunchById } from "./Launch";
import { ak12 as t } from "../../../i18n/ak12";
import { date, formatPct, money } from "../../../lib/format";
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
import { record as objectRecord } from "../../../ui/Operations";
import { safeLink } from "../model";
import { result } from "../request";
import {
  committeeKey,
  committeePath,
  criteria,
  labelForChannel,
  state,
  ticket,
  type Criterion,
  type Schema,
} from "./model";
import { Load, MutatingForm, SaveStatus, useCommitteeMutation } from "./shared";

type Item = Schema["ItemView"];
type Choice = Schema["Vote"]["choice"];
const choices = Object.keys(t.choices) as Choice[];
const options = <T extends string>(labels: Record<T, string>) =>
  (Object.keys(labels) as T[]).map((value) => ({
    value,
    label: labels[value],
  }));

export default function AgendaItem({
  id,
  go,
  launchTab,
}: {
  id: string;
  go: (path: string) => void;
  launchTab: boolean;
}) {
  const query = useQuery({
    queryKey: [...committeeKey, "item", id],
    queryFn: () =>
      result(
        api.GET("/v3/assortment-committee/items/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    refetchInterval: 8000,
  });
  const item = query.data;
  const launchId = item?.decision?.launch_id;
  const tabs = launchId && (
    <Tabs value={launchTab ? "launch" : "materials"} label={ak3.launch}
      onChange={(value) => go(committeePath({ item: id, ...(value === "launch" ? { itemTab: value } : {}) }))}
      items={[{ value: "materials", label: ak3.materials }, { value: "launch", label: ak3.launch }]} />
  );
  return (
    <div className="stack dashboard-gap">
      <PageHeader
        title={item?.title ?? t.item}
        level={2}
        subtitle={item ? state(item.state) : ""}
        action={
          item ? (
            <Button
              onClick={() => go(committeePath({ meeting: item.meeting_id }))}
            >
              {t.backMeeting}
            </Button>
          ) : undefined
        }
      />
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {tabs}
      {launchId && launchTab && <LaunchById id={launchId} go={go} />}
      {item && !(launchId && launchTab) && (
        <>
          {item.changed && <p role="status">{t.stale}</p>}
          <ScreenLayout page="new-products:committee-item">
            {item.can_vote && (
              <ScreenBlock
                id="committee-ballot"
                title={t.ballot}
                defaultWidth="full"
              >
                <Card title={t.ballot}>
                  <Ballot item={item} />
                </Card>
              </ScreenBlock>
            )}
            {item.decision && (
              <ScreenBlock
                id="committee-decision"
                title={t.outcome}
                defaultWidth="full"
              >
                <Card title={t.outcome}>
                  <Decision item={item} allowVerification />
                </Card>
              </ScreenBlock>
            )}
            {item.can_finalize && (
              <ScreenBlock
                id="committee-finalize"
                title={t.outcome}
                defaultWidth="full"
              >
                <Card title={t.outcome}>
                  <FinalizeForm item={item} />
                </Card>
              </ScreenBlock>
            )}
            {item.can_manage && (
              <ScreenBlock
                id="committee-item-actions"
                title={t.agenda}
                defaultWidth="full"
              >
                <Card title={t.agenda}>
                  <ItemActions item={item} />
                </Card>
              </ScreenBlock>
            )}
            <ScreenBlock
              id="committee-market"
              title={t.market}
              defaultWidth="full"
            >
              <Card title={t.market}>
                <Market item={item} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-economics"
              title={t.economics}
              defaultWidth="full"
            >
              <Card title={t.economics}>
                <Economics material={item.material} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-forecast"
              title={t.forecast}
              defaultWidth="full"
            >
              <Card title={t.forecast}>
                <Forecast material={item.material} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-risks"
              title={t.risks}
              defaultWidth="full"
            >
              <Card title={t.risks}>
                <div className="ak12-stack">
                  {item.material.risks.length ? (
                    <ul>
                      {item.material.risks.map((risk, index) => (
                        <li key={index}>{risk}</li>
                      ))}
                    </ul>
                  ) : (
                    <p>{t.noteMissing}</p>
                  )}
                  {item.material.conflict_disclosure && (
                    <p>
                      {t.conflict}: {item.material.conflict_disclosure}
                    </p>
                  )}
                </div>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-cannibalization"
              title={t.cannibalization}
              defaultWidth="full"
            >
              <Card title={t.cannibalization}>
                <p>{item.material.cannibalization || t.noteMissing}</p>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-packaging"
              title={t.packaging}
              defaultWidth="full"
            >
              <Card title={t.packaging}>
                <p>{item.material.packaging || t.noteMissing}</p>
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-suppliers"
              title={t.suppliers}
              defaultWidth="full"
            >
              <Card title={t.suppliers}>
                {item.material.shortlist ? <>
                  <p className="muted">Опубликованная версия {item.material.shortlist.revision}</p>
                  <ul className="ak12-list">{item.material.shortlist.entries.map(supplier =>
                    <li key={supplier.candidate_id}><div><strong>{supplier.name}</strong>
                      <p>{supplier.rationale}</p></div></li>)}</ul>
                </> : <p>Нет данных · к пункту повестки не привязан опубликованный список.</p>}
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-score"
              title={t.score}
              defaultWidth="full"
            >
              <Card title={t.score}>
                <ScoreCard item={item} />
              </Card>
            </ScreenBlock>
            <ScreenBlock
              id="committee-votes"
              title={t.votes}
              defaultWidth="full"
            >
              <Card title={t.votes}>
                <Votes item={item} />
              </Card>
            </ScreenBlock>
            {item.can_vote && (
              <ScreenBlock
                id="committee-to-vote"
                title={t.ballot}
                defaultWidth="full"
              >
                <Card title={t.ballot}>
                  <Button
                    onClick={() =>
                      document
                        .querySelector("#committee-ballot-form")
                        ?.scrollIntoView({ block: "center" })
                    }
                  >
                    {t.backBallot}
                  </Button>
                </Card>
              </ScreenBlock>
            )}
          </ScreenLayout>
        </>
      )}
    </div>
  );
}

function Market({ item }: { item: Item }) {
  const material = item.material,
    shelf = material.shelf_price;
  return (
    <div className="ak12-stack">
      <p>{material.concept}</p>
      {(material.category || material.audience) && (
        <p className="muted">
          {[material.category, material.audience].filter(Boolean).join(" · ")}
        </p>
      )}
      <p>{material.market}</p>
      <p>
        <strong>{t.shelf}</strong>
        {" · "}
        {shelf
          ? [
              shelf.typical_rub != null ? money(shelf.typical_rub) : null,
              shelf.low_rub != null && shelf.high_rub != null
                ? `${money(shelf.low_rub)} – ${money(shelf.high_rub)}`
                : null,
            ]
              .filter(Boolean)
              .join(" · ") || t.noteMissing
          : t.noteMissing}
      </p>
      {shelf?.note && <p className="muted">{shelf.note}</p>}
      <p className="muted">
        {t.researchDate} {date(material.research_at)}
      </p>
      {material.observations.length ? (
        <ul className="ak12-list">
          {material.observations.map((row, index) => {
            const source = safeLink(row.source_url);
            return (
              <li key={index}>
                <div>
                  <strong>{row.name}</strong>
                  <small className="muted">
                    {[
                      labelForChannel(row.marketplace),
                      row.weight,
                      money(row.price_rub),
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
                {source && (
                  <a href={source} target="_blank" rel="noreferrer">
                    {t.source}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">{t.noteMissing}</p>
      )}
      <p>
        <strong>{t.marketReview}</strong> · {material.market_review.conclusion}
      </p>
      <Sources urls={material.sources} />
    </div>
  );
}

export function Sources({ urls }: { urls: string[] }) {
  if (!urls.length) return null;
  return (
    <details>
      <summary>
        {t.sources} · {urls.length}
      </summary>
      <ul>
        {urls.map((url, index) => {
          const href = safeLink(url);
          return href ? (
            <li className="ak12-meta" key={index}>
              <a href={href} target="_blank" rel="noreferrer">
                {href}
              </a>
            </li>
          ) : null;
        })}
      </ul>
    </details>
  );
}

function Economics({ material }: { material: Item["material"] }) {
  const idea = material.idea_economics;
  return (
    <div className="ak12-stack">
      <p>
        <strong>{t.financeReview}</strong> ·{" "}
        {material.finance_review?.conclusion ??
          (material.finance_review?.confirmed ? t.confirmed : t.noReview)}
      </p>
      {material.finance_hidden && <p className="muted">{t.economicsHidden}</p>}
      {idea && (
        <p>
          {t.ideaEstimate} · {t.margin} {money(Number(idea.profit))} (
          {formatPct(Number(idea.margin_pct))})
        </p>
      )}
      {material.ir23_economics && (
        <IRCosts economics={material.ir23_economics} />
      )}
      {material.scenarios.map((scenario) => (
        <details key={`${scenario.channel}:${scenario.scenario}`}>
          <summary>
            {labelForChannel(scenario.channel)} ·{" "}
            {t.scenarioKinds[scenario.scenario]} ·{" "}
            {formatPct(Number(scenario.margin_pct))}
          </summary>
          <ul className="ak12-list">
            <li>
              <span>{t.sellerRevenue}</span>
              <strong>{money(Number(scenario.seller_revenue))}</strong>
            </li>
            {(Object.keys(t.expenses) as (keyof typeof t.expenses)[]).map(
              (key) => (
                <li key={key}>
                  <span>{t.expenses[key]}</span>
                  <strong>
                    {scenario[key] == null
                      ? t.noteMissing
                      : money(Number(scenario[key]))}
                  </strong>
                </li>
              ),
            )}
            <li>
              <span>{t.margin}</span>
              <strong>{money(Number(scenario.margin_rub))}</strong>
            </li>
            <li>
              <span>{t.breakEven}</span>
              <strong>
                {scenario.break_even_units ?? scenario.break_even_reason}
              </strong>
            </li>
            <li>
              <span>{t.evidence}</span>
              <strong>{scenario.basis}</strong>
            </li>
          </ul>
        </details>
      ))}
    </div>
  );
}

export function IRCosts({
  economics,
}: {
  economics: Schema["CommitteeIREconomics"];
}) {
  const totals = economics.totals;
  return (
    <details>
      <summary>
        {t.reportEstimate} · {t.margin}{" "}
        {totals.margin_rub == null ? t.noteMissing : money(totals.margin_rub)}
      </summary>
      <ul className="ak12-list">
        {economics.lines.map((line, index) => {
          const href = safeLink(line.source_url);
          return (
            <li key={index}>
              <div>
                <strong>{line.label}</strong>
                <small className="muted">
                  {line.basis === "our_data" ? t.ourData : t.marketData}
                  {line.source ? ` · ${line.source}` : ""}
                </small>
                {line.note && <small className="muted">{line.note}</small>}
                {href && (
                  <a href={href} target="_blank" rel="noreferrer">
                    {t.source}
                  </a>
                )}
              </div>
              <span>{money(totals.line_rub[index])}</span>
            </li>
          );
        })}
        <li>
          <span>{t.fullCost}</span>
          <strong>{money(totals.full_cost)}</strong>
        </li>
        <li>
          <span>{t.breakEvenPrice}</span>
          <strong>{money(totals.break_even_price)}</strong>
        </li>
      </ul>
    </details>
  );
}

function Forecast({ material }: { material: Item["material"] }) {
  const forecast = material.forecast;
  return (
    <div className="ak12-stack">
      <p className="muted">
        {date(forecast.start)} – {date(forecast.end)}
      </p>
      {forecast.reason && <p>{forecast.reason}</p>}
      {forecast.manual && <p>{forecast.manual}</p>}
      {forecast.basis && <p className="muted">{forecast.basis}</p>}
      {!!forecast.analogs.length && (
        <ul className="ak12-list">
          {forecast.analogs.map((row) => (
            <li key={`${row.sku_id}:${row.channel}`}>
              <div>
                <strong>{row.name}</strong>
                <small className="muted">
                  {labelForChannel(row.channel)} · {row.selection_basis}
                </small>
              </div>
              <small>
                {row.covered_days} {t.daysCovered}
                {row.median_daily !== null &&
                  ` · ${row.median_daily} ${t.unitsDaily}`}
                {row.days_of_stock !== null &&
                  ` · ${row.days_of_stock} ${t.stockDays}`}
              </small>
            </li>
          ))}
        </ul>
      )}
      {!!Object.keys(forecast.projections).length && (
        <ul className="ak12-list">
          {Object.entries(forecast.projections).map(([key, values]) => {
            const [channel, days] = key.split(":");
            return (
              <li key={key}>
                <span>
                  {labelForChannel(channel)} · {t.forecastSpan(days)}
                </span>
                <strong>
                  {values.join(" / ")} {t.units}
                </strong>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Ballot({ item }: { item: Item }) {
  const group = useId();
  const [choice, select] = useState<Choice | null>(
    item.my_vote?.choice ?? null,
  );
  const [comment, setComment] = useState(item.my_vote?.comment ?? "");
  const [opinion, setOpinion] = useState(item.my_vote?.special_opinion ?? "");
  const [include, setInclude] = useState(false);
  const save = useCommitteeMutation(() =>
    result(
      api.PUT("/v3/assortment-committee/items/{identity}/vote", {
        params: { path: { identity: item.id } },
        body: {
          ...ticket(item.version),
          choice: choice!,
          comment,
          special_opinion: opinion,
          include_opinion: include,
        },
      }),
    ),
  );
  return (
    <div className="ak12-stack ak12-vote-submit" id="committee-ballot-form">
      {item.my_vote && (
        <p role="status">
          {t.ownVote} · {t.choices[item.my_vote.choice]}
        </p>
      )}
      <MutatingForm
        text={item.my_vote ? t.voteAgain : t.vote}
        pending={save.isPending}
        disabled={!choice}
        submit={() => save.mutate()}
      >
        <fieldset className="ak12-ballot">
          <legend>{t.ownVote}</legend>
          {choices.map((key) => (
            <label key={key}>
              <input
                type="radio"
                name={group}
                value={key}
                checked={choice === key}
                onChange={() => select(key)}
              />
              <span>{t.choices[key]}</span>
            </label>
          ))}
        </fieldset>
        <Textarea
          label={t.comment}
          required
          maxLength={2000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
        />
        <details>
          <summary>{t.specialOpinion}</summary>
          <div className="ak12-stack">
            <Textarea
              label={t.specialOpinion}
              maxLength={2000}
              value={opinion}
              onChange={(event) => setOpinion(event.target.value)}
            />
            <Checkbox
              label={t.includeOpinion}
              showLabel
              checked={include}
              onChange={setInclude}
            />
          </div>
        </details>
      </MutatingForm>
      <SaveStatus mutation={save} />
    </div>
  );
}

function ScoreCard({ item }: { item: Item }) {
  const [active, choose] = useState<Criterion | null>(null);
  return (
    <div className="ak12-stack">
      <p>
        {item.score === null
          ? t.noScore
          : <><ExplainValue request={item.material.finance_hidden ? undefined : {
            source: "new_products", metric: "score", period: snapshotPeriod(),
            filters: { view: "score", identity: item.id },
          }}>{item.score} / 100</ExplainValue> · {t.recommendation} — {t.outcomes[item.recommendation!]}</>}
      </p>
      <ul className="ak12-list">
        {criteria.map((criterion) => {
          const entry = item.scores[criterion];
          const canEdit =
            item.can_score &&
            (criterion !== "margin" || !item.material.finance_hidden);
          return (
            <li key={criterion}>
              <div>
                <strong>{t.criteria[criterion]}</strong>
                <small className="muted">
                  {t.weight} {item.policy?.weights?.[criterion] ?? "—"} % ·{" "}
                  {entry?.score ?? "—"}
                </small>
                {entry?.comment && (
                  <small className="muted">{entry.comment}</small>
                )}
              </div>
              {canEdit && (
                <Button
                  onClick={() =>
                    choose(active === criterion ? null : criterion)
                  }
                >
                  {t.editScore}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      {active && (
        <ScoreEditor
          key={active}
          item={item}
          criterion={active}
          close={() => choose(null)}
        />
      )}
    </div>
  );
}

function ScoreEditor({
  item,
  criterion,
  close,
}: {
  item: Item;
  criterion: Criterion;
  close: () => void;
}) {
  const old = item.scores[criterion];
  const [score, setScore] = useState(
    old?.score == null ? "" : String(old.score),
  );
  const [comment, setComment] = useState(old?.comment ?? "");
  const [basis, setBasis] = useState(old?.basis ?? "");
  const [benchmark, setBenchmark] = useState(old?.benchmark ?? "");
  const save = useCommitteeMutation(
    () =>
      result(
        api.PUT("/v3/assortment-committee/items/{identity}/scores", {
          params: { path: { identity: item.id } },
          body: {
            ...ticket(item.version),
            scores: {
              [criterion]: {
                score: score === "" ? null : Number(score),
                comment,
                basis,
                benchmark,
              },
            },
          },
        }),
      ),
    close,
  );
  return (
    <>
      <MutatingForm pending={save.isPending} submit={() => save.mutate()}>
        <fieldset className="ak12-form">
          <legend>{t.criteria[criterion]}</legend>
          <div className="ak12-fields">
            <Input
              label={t.scoreValue}
              value={score}
              type="number"
              step="1"
              min="0"
              max="5"
              onChange={(event) => setScore(event.target.value)}
            />
            <Input
              label={t.benchmark}
              value={benchmark}
              required={score !== ""}
              onChange={(event) => setBenchmark(event.target.value)}
            />
            <Input
              label={t.evidence}
              value={basis}
              required={score !== ""}
              onChange={(event) => setBasis(event.target.value)}
            />
          </div>
          <Textarea
            label={score === "" ? t.missingReason : t.comment}
            value={comment}
            required
            onChange={(event) => setComment(event.target.value)}
          />
        </fieldset>
      </MutatingForm>
      <SaveStatus mutation={save} />
    </>
  );
}

function FinalizeForm({ item }: { item: Item }) {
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

function ItemActions({ item }: { item: Item }) {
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
