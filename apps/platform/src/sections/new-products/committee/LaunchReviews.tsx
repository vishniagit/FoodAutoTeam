import { useState } from "react";
import { api } from "../../../api/client";
import { ak3 as t } from "../../../i18n/ak3";
import { date } from "../../../lib/format";
import { Button, Select, Textarea } from "../../../ui/primitives";
import { result } from "../request";
import { labelForChannel, ticket, type Schema } from "./model";
import { useCommitteeMutation } from "./shared";
import { type Plan, type Review, displayMoney, named, params } from "./Launch";
import { BudgetLines, Editor } from "./LaunchBudget";

export function reviewDue(
  start: string | null | undefined,
  days: number,
  today: string,
) {
  if (!start) return false;
  const eligible = new Date(`${start}T00:00:00Z`);
  eligible.setUTCDate(eligible.getUTCDate() + days);
  return eligible.toISOString().slice(0, 10) <= today;
}

export function ReviewPeriod({ plan, days }: { plan: Plan; days: Review["days"] }) {
  const records = plan.reviews.filter((record) => record.days === days);
  const [editing, setEditing] = useState(false);
  const due = reviewDue(plan.launched_on, days, plan.as_of);
  const recent = records[0];
  return (
    <section className="ak3-period stack">
      <div className="ak3-period-heading">
        <h3>{t.period(days)}</h3>
        {plan.can_review && due && (
          <Button size="compact" onClick={() => setEditing(!editing)}>
            {editing ? t.cancel : t.snapshot}
          </Button>
        )}
      </div>
      {recent ? (
        <ReviewSnapshot record={recent} />
      ) : (
        <p className="muted">
          {due ? t.noReview : plan.launched_on ? t.reviewDue : t.reviewWaiting}
        </p>
      )}
      {editing && (
        <ReviewEditor plan={plan} days={days} close={() => setEditing(false)} />
      )}
      {records.length > 1 && (
        <details>
          <summary>
            {t.older} · {records.length - 1}
          </summary>
          {records.slice(1).map((record) => (
            <ReviewSnapshot key={record.id} record={record} />
          ))}
        </details>
      )}
    </section>
  );
}

function ReviewSnapshot({ record }: { record: Review }) {
  return (
    <div className="ak3-snapshot stack">
      <small>
        {date(record.start)} — {date(record.end)} · Срез{" "}
        {date(record.captured_at)}
      </small>
      {record.channels.map((channel) => (
        <div className="ak3-channel" key={channel.channel}>
          <strong>
            {channel.channel === "unspecified"
              ? "Канал не указан"
              : labelForChannel(channel.channel)}
          </strong>
          <div className="ak3-review-metrics">
            {(Object.keys(t.metrics) as (keyof typeof t.metrics)[])
              .filter((metric) => metric in channel.missing_days)
              .map((metric) => {
                const plan = channel.plan[metric],
                  fact = channel.fact[metric],
                  missing = channel.missing_days[metric];
                const format = (value: string) =>
                  metric === "units"
                    ? new Intl.NumberFormat("ru-RU").format(Number(value))
                    : displayMoney(value);
                return (
                  <dl key={metric}>
                    <dt>
                      <strong>{t.metrics[metric]}</strong>
                    </dt>
                    <dd>
                      {plan != null ? `План · ${format(plan)}` : t.noPlan}
                    </dd>
                    {fact != null && (
                      <dd>
                        {t.actual} · {format(fact)}
                      </dd>
                    )}
                    {missing > 0 && (
                      <dd className="muted">{t.noFacts(missing)}</dd>
                    )}
                  </dl>
                );
              })}
          </div>
          <small>
            Дни запаса ·{" "}
            {channel.days_of_stock == null
              ? "нет данных"
              : Number(channel.days_of_stock).toLocaleString("ru-RU")}
          </small>
          {channel.category_missing_days != null && (
            <small>
              Маржа категории · {displayMoney(channel.category_margin)}
              {channel.category_missing_days > 0 &&
                ` · ${t.noFacts(channel.category_missing_days)}`}
              {channel.category_share_pct != null &&
                ` · Доля товара ${Number(channel.category_share_pct).toLocaleString("ru-RU")} %`}
            </small>
          )}
        </div>
      ))}
      {record.budget.length > 0 && (
        <details>
          <summary>{t.budget}</summary>
          <BudgetLines lines={record.budget} />
        </details>
      )}
      {record.decision && (
        <p>
          <strong>{named(t.decisions, record.decision)}</strong>
          {record.note && ` · ${record.note}`}
        </p>
      )}
    </div>
  );
}

function ReviewEditor({
  plan,
  days,
  close,
}: {
  plan: Plan;
  days: Review["days"];
  close: () => void;
}) {
  const [decision, setDecision] = useState("");
  const [note, setNote] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/launches/{identity}/reviews", {
          params: params(plan.id),
          body: {
            ...ticket(plan.version),
            days,
            decision: (decision ||
              null) as Schema["LaunchReviewCommand"]["decision"],
            note,
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.period(days)}
      close={close}
      mutation={save}
      action={t.snapshot}
    >
      <Select
        label={t.decision}
        value={decision}
        onChange={setDecision}
        options={[
          { value: "", label: "Сохранить факты" },
          ...Object.entries(t.decisions).map(([value, label]) => ({
            value,
            label,
          })),
        ]}
      />
      <Textarea
        label={t.conclusion}
        required
        value={note}
        maxLength={2000}
        onChange={(event) => setNote(event.target.value)}
      />
    </Editor>
  );
}
