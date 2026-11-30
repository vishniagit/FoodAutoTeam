import { pp3 } from "../../../i18n/pp3";
import { sampleHref, type Selection } from "../supplier-selection-model";
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api } from "../../../api/client";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { Tabs } from "../../../ui/ContentTabs";
import { ak3 as t } from "../../../i18n/ak3";
import { date, money } from "../../../lib/format";
import { Button, Card, PageHeader } from "../../../ui/primitives";
import { result } from "../request";
import { committeeKey, type Schema } from "./model";
import { Load } from "./shared";
import "./launch.css";
import { MilestoneEditor } from "./LaunchMilestones";
import { BudgetPanel } from "./LaunchBudget";
import { ReviewPeriod } from "./LaunchReviews";

export type Plan = Schema["LaunchView"];

export type Milestone = Schema["LaunchMilestoneView"];

export type Budget = Schema["LaunchBudgetView"];

export type Article = Schema["LaunchBudgetLine"]["article"];

export type Review = Schema["LaunchReviewView"];

type Link = { href: string; title: string };

export type Go = (href: string) => void;

const periods = [30, 60, 90] as const;

export const displayMoney = (value: string | null | undefined) =>
  money(value == null ? null : Number(value));

export const named = (labels: Record<string, string>, key: string) =>
  labels[key] ?? key;

export const params = (identity: string) => ({ path: { identity } });

export function LinkTo({ link, go }: { link: Link; go: Go }) {
  return (
    <a
      href={link.href}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
          return;
        event.preventDefault();
        go(link.href);
      }}
    >
      {link.title}
    </a>
  );
}

export function LaunchById({
  id,
  go,
  focus,
}: {
  id: string;
  go: Go;
  focus?: string | null;
}) {
  const query = useQuery({
    queryKey: [...committeeKey, "launch", id],
    queryFn: () =>
      result(
        api.GET("/v3/assortment-committee/launches/{identity}", {
          params: params(id),
        }),
      ),
  });
  return query.data ? (
    <Launch plan={query.data} go={go} focus={focus} />
  ) : (
    <Load pending={query.isPending} error={query.error} retry={query.refetch} />
  );
}

export function IdeaLaunch({
  ideaId,
  go,
  children,
}: {
  ideaId: string;
  go: Go;
  children: ReactNode;
}) {
  const [launch, setLaunch] = useState(false);
  const query = useQuery({
    queryKey: [...committeeKey, "idea-launch", ideaId],
    queryFn: () =>
      result(
        api.GET("/v3/new-products/ideas/{identity}/committee/launch", {
          params: params(ideaId),
        }),
      ),
  });
  if (!query.data) return <>{children}</>;
  return (
    <Tabs
      value={launch ? "launch" : "materials"}
      onChange={(value) => setLaunch(value === "launch")}
      label={t.launch}
      items={[
        {
          value: "materials",
          label: t.materials,
          focusable: false,
          content: !launch ? children : null,
        },
        {
          value: "launch",
          label: t.launch,
          content: launch ? <Launch plan={query.data} go={go} /> : null,
        },
      ]}
    />
  );
}

export function Launch({
  plan,
  go,
  focus,
}: {
  plan: Plan;
  go: Go;
  focus?: string | null;
}) {
  const [editing, setEditing] = useState<Milestone | null>(null);
  return (
    <div className="ak3-launch stack">
      <PageHeader
        level={2}
        title={t.launch}
        subtitle={
          plan.launched_on
            ? `Старт продаж · ${date(plan.launched_on)}`
            : t.reviewWaiting
        }
      />
      <ScreenLayout page="new-products:committee-launch">
        <ScreenBlock
          id="launch-milestones"
          title={t.milestones}
          defaultWidth="full"
        >
          <Card title={t.milestones}>
            <div className="ak3-milestones">
              <table className="ak3-table ak3-wide">
                <thead>
                  <tr>
                    {[
                      t.milestone,
                      t.responsible,
                      t.deadline,
                      t.status,
                      t.edit,
                    ].map((label) => (
                      <th scope="col" key={label}>
                        {label === t.edit ? (
                          <span className="sr-only">{label}</span>
                        ) : (
                          label
                        )}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {plan.milestones.map((row) => (
                    <tr
                      key={row.kind}
                      data-focused={row.kind === focus || undefined}
                    >
                      <th scope="row">
                        <MilestoneName row={row} go={go} choices={plan.supplier_selections ?? []} />
                      </th>
                      <td>{row.assignee || t.secretary}</td>
                      <td>{row.due_on ? date(row.due_on) : t.waitingDate}</td>
                      <td>{named(t.statuses, row.status)}</td>
                      <td>
                        {row.can_edit && (
                          <Button
                            size="compact"
                            onClick={() => setEditing(row)}
                            aria-label={`${t.edit} · ${row.label}`}
                          >
                            {t.edit}
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <ul className="ak3-narrow ak12-list">
                {plan.milestones.map((row) => (
                  <li
                    key={row.kind}
                    data-focused={row.kind === focus || undefined}
                  >
                    <div>
                      <MilestoneName row={row} go={go} choices={plan.supplier_selections ?? []} />
                      <small>
                        {[
                          row.assignee || t.secretary,
                          row.due_on ? date(row.due_on) : t.waitingDate,
                          named(t.statuses, row.status),
                        ].join(" · ")}
                      </small>
                    </div>
                    {row.can_edit && (
                      <Button
                        size="compact"
                        onClick={() => setEditing(row)}
                        aria-label={`${t.edit} · ${row.label}`}
                      >
                        {t.edit}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
            {editing && (
              <MilestoneEditor
                key={editing.kind}
                plan={plan}
                row={editing}
                close={() => setEditing(null)}
              />
            )}
          </Card>
        </ScreenBlock>
        {plan.budget && (
          <ScreenBlock id="launch-budget" title={t.budget} defaultWidth="full">
            <BudgetPanel plan={plan} budget={plan.budget} go={go} />
          </ScreenBlock>
        )}
        <ScreenBlock id="launch-reviews" title={t.reviews} defaultWidth="full">
          <Card title={t.reviews}>
            <div className="ak3-reviews">
              {periods.map((days) => (
                <ReviewPeriod key={days} plan={plan} days={days} />
              ))}
            </div>
          </Card>
        </ScreenBlock>
      </ScreenLayout>
    </div>
  );
}

function MilestoneName({ row, go, choices }: { row: Milestone; go: Go; choices: Selection[] }) {
  return (
    <div className="ak3-milestone-name">
      <strong>{row.label}</strong>
      {row.link && (
        <small>
          <LinkTo link={row.link} go={go} />
        </small>
      )}
      {row.kind === "sample" && choices.map((choice) => <small key={choice.id} data-pp3="launch-choice">
        {pp3.assignments[choice.assignment]} · {choice.name} · {choice.sample_id && choice.sample_status
          ? <LinkTo go={go} link={{ title: pp3.states[choice.sample_status], href: sampleHref(choice.sample_id) }} />
          : pp3.noSample}
      </small>)}
      {row.reason && <small className="muted">{row.reason}</small>}
    </div>
  );
}

export { reviewDue } from "./LaunchReviews";
