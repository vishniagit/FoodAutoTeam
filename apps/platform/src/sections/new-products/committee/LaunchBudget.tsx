import { ExplainValue } from "../../../explain/ExplainValue";
import { AttentionFilter, useAttentionFilter } from "../../../explain/AttentionFilter";
import { snapshotPeriod } from "../../../explain/screen";
import { useId, useState, type ReactNode } from "react";
import { api } from "../../../api/client";
import { ak3 as t } from "../../../i18n/ak3";
import { date } from "../../../lib/format";
import { Button, ButtonGroup, Card, Input, PageHeader, Textarea } from "../../../ui/primitives";
import { result } from "../request";
import { ticket } from "./model";
import { SaveStatus, useCommitteeMutation } from "./shared";
import { type Plan, type Budget, type Go, displayMoney, named, params, LinkTo } from "./Launch";
import { submit } from "./LaunchMilestones";
import { ExpenseEditor, OverageEditor } from "./LaunchExpense";

export function BudgetLines({ lines, plan }: { lines: Budget["lines"]; plan?: Plan }) {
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

export function BudgetPanel({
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

export function Editor({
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

export function orderOptions(orders: Budget["orders"]) {
  return [
    { value: "", label: t.noOrder },
    ...orders.map((order) => ({
      value: order.id,
      label: `${date(order.day)} · ${displayMoney(order.amount)} · ${order.id.slice(0, 8)}`,
    })),
  ];
}
