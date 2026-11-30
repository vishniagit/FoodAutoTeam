import { ExplainValue } from "../../../explain/ExplainValue";
import { snapshotPeriod } from "../../../explain/screen";
import { useId, useState } from "react";
import { api } from "../../../api/client";
import { ak12 as t } from "../../../i18n/ak12";
import { Button, Checkbox, Input, Textarea } from "../../../ui/primitives";
import { result } from "../request";
import { criteria, ticket, type Criterion } from "./model";
import { MutatingForm, SaveStatus, useCommitteeMutation } from "./shared";
import { type Item, type Choice, choices } from "./AgendaItem";

export function Ballot({ item }: { item: Item }) {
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

export function ScoreCard({ item }: { item: Item }) {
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
