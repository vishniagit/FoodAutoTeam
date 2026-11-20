import { ExplainValue } from "../../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../../explain/AttentionFilter";
import { snapshotPeriod } from "../../../explain/screen";
import { pp3 } from "../../../i18n/pp3";
import { sampleHref, type Selection } from "../supplier-selection-model";
import { useQuery } from "@tanstack/react-query";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { api } from "../../../api/client";
import { ScreenBlock, ScreenLayout } from "../../../experience/ScreenLayout";
import { Tabs } from "../../../ui/ContentTabs";
import { ak3 as t } from "../../../i18n/ak3";
import { date, money } from "../../../lib/format";
import {
  Button,
  ButtonGroup,
  Card,
  Input,
  PageHeader,
  Select,
  Textarea,
} from "../../../ui/primitives";
import { result } from "../request";
import { committeeKey, labelForChannel, ticket, type Schema } from "./model";
import { Load, SaveStatus, useCommitteeMutation } from "./shared";
import "./launch.css";

type Plan = Schema["LaunchView"];
type Milestone = Schema["LaunchMilestoneView"];
type Budget = Schema["LaunchBudgetView"];
type Article = Schema["LaunchBudgetLine"]["article"];
type Review = Schema["LaunchReviewView"];
type Link = { href: string; title: string };
type Go = (href: string) => void;
const periods = [30, 60, 90] as const;
const displayMoney = (value: string | null | undefined) =>
  money(value == null ? null : Number(value));
const named = (labels: Record<string, string>, key: string) =>
  labels[key] ?? key;
const params = (identity: string) => ({ path: { identity } });

function LinkTo({ link, go }: { link: Link; go: Go }) {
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

function MilestoneEditor({
  plan,
  row,
  close,
}: {
  plan: Plan;
  row: Milestone;
  close: () => void;
}) {
  const [due, setDue] = useState(row.due_on ?? "");
  const [status, setStatus] = useState(
    row.status as NonNullable<Schema["LaunchMilestoneEdit"]["status"]>,
  );
  const [reason, setReason] = useState("");
  const form = useId();
  const permitted = Object.keys(t.statuses).filter(
    (value) =>
      value !== "done" ||
      (!["sku", "purchase"].includes(row.kind) &&
        !row.kind.startsWith("review_")),
  );
  const save = useCommitteeMutation(
    () =>
      result(
        api.PATCH(
          "/v3/assortment-committee/launches/{identity}/milestones/{kind}",
          {
            params: { path: { identity: plan.id, kind: row.kind } },
            body: {
              ...ticket(row.version),
              ...(due !== (row.due_on ?? "") ? { due_on: due || null } : {}),
              ...(status !== row.status ? { status } : {}),
              reason,
            },
          },
        ),
      ),
    close,
  );
  return (
    <div className="ak3-editor stack">
      <PageHeader
        level={2}
        title={row.label}
        subtitle=""
        action={
          <ButtonGroup>
            <Button onClick={close}>{t.cancel}</Button>
            <Button
              variant="primary"
              type="submit"
              form={form}
              disabled={
                save.isPending ||
                !reason.trim() ||
                (status === row.status && due === (row.due_on ?? ""))
              }
            >
              {t.save}
            </Button>
          </ButtonGroup>
        }
      />
      <form
        id={form}
        className="ak12-form"
        onSubmit={submit(() => save.mutate())}
      >
        <div className="ak3-fields">
          <Input
            type="date"
            label={t.deadline}
            value={due}
            onChange={(event) => setDue(event.target.value)}
          />
          <Select
            label={t.status}
            value={status}
            onChange={(value) => setStatus(value as typeof status)}
            options={permitted.map((value) => ({
              value,
              label: named(t.statuses, value),
            }))}
          />
        </div>
        <Input
          label={t.reason}
          value={reason}
          required
          maxLength={2000}
          onChange={(event) => setReason(event.target.value)}
        />
      </form>
      <SaveStatus mutation={save} />
    </div>
  );
}

const submit = (mutate: () => void) => (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  mutate();
};

function BudgetLines({ lines, plan }: { lines: Budget["lines"]; plan?: Plan }) {
  const filtered = useAttentionFilter(lines, (line) => !!line.attention);
  return (
    <><AttentionFilter {...filtered.controls} /><div className="ak3-budget-lines">
      <div className="ak3-budget-heading" aria-hidden="true">
        {[t.article, t.limit, t.committed, t.actual, t.excess].map((label) => (
          <strong key={label}>{label}</strong>
        ))}
      </div>
      {filtered.rows.map((line) => (
        <dl className="ak3-budget-line" key={line.article}>
          <div>
            <dt>{t.article}</dt>
            <dd>
              <strong>{line.label}</strong>
            </dd>
          </div>
          {(
            [
              ["limit", t.limit],
              ["committed", t.committed],
              ["actual", t.actual],
              ["excess", t.excess],
            ] as const
          ).map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>
                <ExplainValue request={!plan || line[key] == null ? undefined : {
                  source: "new_products", metric: key, period: snapshotPeriod(plan.as_of),
                  filters: { view: "launch", identity: plan.id, article: line.article },
                }} attention={key === (line.excess ? "excess" : "actual") ? line.attention : undefined} label={label}>
                  {key === "excess" && !line[key] ? "—" : displayMoney(line[key])}
                </ExplainValue>
              </dd>
            </div>
          ))}
        </dl>
      ))}
    </div></>
  );
}

function BudgetPanel({
  plan,
  budget,
  go,
}: {
  plan: Plan;
  budget: Budget;
  go: Go;
}) {
  const [editor, setEditor] = useState<"limits" | "expense" | "overage" | null>(
    null,
  );
  const confirm = useCommitteeMutation(() =>
    result(
      api.POST(
        "/v3/assortment-committee/launches/{identity}/estimate/confirm",
        {
          params: params(plan.id),
          body: ticket(plan.version),
        },
      ),
    ),
  );
  const canRequest =
    budget.can_request_overage &&
    budget.confirmed_at &&
    (budget.lines.some((line) => line.excess) ||
      budget.draft_orders.length > 0) &&
    budget.overage_status !== "pending";
  return (
    <Card
      title={t.budget}
      aside={
        plan.can_estimate ? (
          <Button
            size="compact"
            onClick={() => setEditor(editor === "limits" ? null : "limits")}
          >
            {t.limits}
          </Button>
        ) : undefined
      }
    >
      <div className="stack">
        <p>
          {budget.confirmed_at
            ? `${t.confirmed} · ${date(budget.confirmed_at)}`
            : budget.estimate_version
              ? t.notConfirmed
              : "Лимиты ещё не заданы."}
        </p>
        {budget.basis && <p className="muted">{budget.basis}</p>}
        <BudgetLines lines={budget.lines} plan={plan} />
        <ButtonGroup>
          {plan.can_confirm &&
            !budget.confirmed_at &&
            budget.estimate_version > 0 && (
              <Button
                variant="primary"
                onClick={() => confirm.mutate()}
                disabled={confirm.isPending}
              >
                {t.confirm}
              </Button>
            )}
          {plan.can_confirm && (
            <Button
              onClick={() => setEditor(editor === "expense" ? null : "expense")}
            >
              {t.linkExpense}
            </Button>
          )}
          {canRequest && (
            <Button
              onClick={() => setEditor(editor === "overage" ? null : "overage")}
            >
              {t.request}
            </Button>
          )}
        </ButtonGroup>
        <SaveStatus mutation={confirm} />
        {budget.overage_status && (
          <p>
            {t.excess} · {named(t.approvalStatus, budget.overage_status)}{" "}
            <LinkTo go={go} link={{ href: "/home", title: t.openApproval }} />
          </p>
        )}
        {editor === "limits" && (
          <EstimateEditor
            key={budget.estimate_version}
            plan={plan}
            budget={budget}
            close={() => setEditor(null)}
          />
        )}
        {editor === "expense" && (
          <ExpenseEditor
            plan={plan}
            budget={budget}
            close={() => setEditor(null)}
          />
        )}
        {editor === "overage" && (
          <OverageEditor
            plan={plan}
            budget={budget}
            close={() => setEditor(null)}
          />
        )}
        <BudgetBasis title={t.orders} items={budget.orders} go={go} />
        <BudgetBasis title={t.expenses} items={budget.expenses} go={go} />
      </div>
    </Card>
  );
}

function BudgetBasis({
  title,
  items,
  go,
}: {
  title: string;
  items: Budget["orders"];
  go: Go;
}) {
  if (!items.length) return null;
  return (
    <details>
      <summary>
        {title} · {items.length}
      </summary>
      <ul className="ak12-list">
        {items.map((row) => (
          <li key={row.id}>
            <LinkTo
              go={go}
              link={{
                href: row.href,
                title: `${date(row.day)} · ${displayMoney(row.amount)}`,
              }}
            />
          </li>
        ))}
      </ul>
    </details>
  );
}

function Editor({
  title,
  close,
  mutation,
  children,
  action = t.save,
}: {
  title: string;
  close: () => void;
  mutation: { isPending: boolean; error: Error | null; mutate: () => void };
  children: ReactNode;
  action?: string;
}) {
  const form = useId();
  return (
    <div className="ak3-editor stack">
      <PageHeader
        level={2}
        title={title}
        subtitle=""
        action={
          <ButtonGroup>
            <Button onClick={close}>{t.cancel}</Button>
            <Button
              variant="primary"
              type="submit"
              form={form}
              disabled={mutation.isPending}
            >
              {action}
            </Button>
          </ButtonGroup>
        }
      />
      <form id={form} className="ak12-form" onSubmit={submit(mutation.mutate)}>
        {children}
      </form>
      <SaveStatus mutation={mutation} />
    </div>
  );
}

function EstimateEditor({
  plan,
  budget,
  close,
}: {
  plan: Plan;
  budget: Budget;
  close: () => void;
}) {
  const [limits, setLimits] = useState<Record<string, string>>(
    Object.fromEntries(
      budget.lines.map((line) => [line.article, line.limit ?? ""]),
    ),
  );
  const [basis, setBasis] = useState(budget.basis ?? "");
  const save = useCommitteeMutation(
    () =>
      result(
        api.PUT("/v3/assortment-committee/launches/{identity}/estimate", {
          params: params(plan.id),
          body: { ...ticket(plan.version), basis, limits },
        }),
      ),
    close,
  );
  return (
    <Editor title={t.limits} close={close} mutation={save}>
      <div className="ak3-fields">
        {budget.lines.map((line) => (
          <Input
            key={line.article}
            type="number"
            min="0"
            max="100000000"
            step="0.01"
            required
            label={line.label}
            value={limits[line.article]}
            onChange={(event) =>
              setLimits({ ...limits, [line.article]: event.target.value })
            }
          />
        ))}
      </div>
      <Textarea
        label={t.basis}
        required
        value={basis}
        maxLength={2000}
        onChange={(event) => setBasis(event.target.value)}
      />
    </Editor>
  );
}

function orderOptions(orders: Budget["orders"]) {
  return [
    { value: "", label: t.noOrder },
    ...orders.map((order) => ({
      value: order.id,
      label: `${date(order.day)} · ${displayMoney(order.amount)} · ${order.id.slice(0, 8)}`,
    })),
  ];
}

function ExpenseEditor({
  plan,
  budget,
  close,
}: {
  plan: Plan;
  budget: Budget;
  close: () => void;
}) {
  const [article, setArticle] = useState<Article>("samples");
  const [source, setSource] = useState("");
  const [search, setSearch] = useState("");
  const sources = useQuery({
    queryKey: [...committeeKey, "launch-expenses", plan.id, search],
    queryFn: ({ signal }) =>
      result(
        api.GET(
          "/v3/assortment-committee/launches/{identity}/expense-options",
          {
            params: { ...params(plan.id), query: { q: search } },
            signal,
          },
        ),
      ),
  });
  const [order, setOrder] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/launches/{identity}/expenses", {
          params: params(plan.id),
          body: {
            ...ticket(plan.version),
            article,
            source_id: source.trim(),
            order_id: ["batch", "samples"].includes(article) ? order || null : null,
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.linkExpense}
      close={close}
      mutation={{
        ...save,
        mutate: () => {
          if (source) save.mutate();
        },
      }}
    >
      <Select
        label={t.article}
        value={article}
        onChange={(value) => setArticle(value as Article)}
        options={budget.lines.map((line) => ({
          value: line.article,
          label: line.label,
        }))}
      />
      <Input
        label="Поиск операции"
        value={search}
        maxLength={120}
        onChange={(event) => setSearch(event.target.value)}
      />
      <Load
        pending={sources.isPending}
        error={sources.error}
        retry={sources.refetch}
      />
      {sources.data?.length ? (
        <Select
          label="Операция из журнала денег"
          value={source}
          onChange={setSource}
          options={sources.data.map((row) => ({
            value: row.id,
            label: `${date(row.day)} · ${displayMoney(row.amount)} · ${row.label}`,
          }))}
        />
      ) : (
        sources.data && <p>Нет данных · подходящие операции не найдены.</p>
      )}
      {budget.orders.some((item) => item.article === article) && (
        <Select
          label={t.order}
          value={order}
          onChange={setOrder}
          options={orderOptions(budget.orders)}
        />
      )}
    </Editor>
  );
}

function OverageEditor({
  plan,
  budget,
  close,
}: {
  plan: Plan;
  budget: Budget;
  close: () => void;
}) {
  const [order, setOrder] = useState(
    budget.draft_orders.length === 1 ? budget.draft_orders[0].id : "",
  );
  const [reason, setReason] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/launches/{identity}/overage", {
          params: params(plan.id),
          body: { ...ticket(plan.version), reason, order_id: order || null },
        }),
      ),
    close,
  );
  return (
    <Editor title={t.excess} close={close} mutation={save} action={t.request}>
      {budget.draft_orders.length > 0 && (
        <Select
          label={t.order}
          value={order}
          onChange={setOrder}
          options={orderOptions(budget.draft_orders)}
        />
      )}
      <Textarea
        label={t.overageReason}
        required
        maxLength={2000}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
    </Editor>
  );
}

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

function ReviewPeriod({ plan, days }: { plan: Plan; days: Review["days"] }) {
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
