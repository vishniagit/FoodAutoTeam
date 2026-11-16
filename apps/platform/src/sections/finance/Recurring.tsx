import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import type { components } from "../../api/schema";
import { Badge, Button, Card, Input, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import {
  Failure,
  NoData,
  State,
  Table,
  Value,
  financeKey,
  useWrite,
} from "./shared";
import { exactAmount, moscowDate } from "./model";
import { f } from "./copy";
import { inputCopy } from "./inputCopy";
import { x7 as t } from "./x7-copy";
type Dictionary = components["schemas"]["FinanceDictionary"];
type Expense = components["schemas"]["Expense"];
type Recurring = components["schemas"]["RecurringView"];
export default function RecurringPayments({
  me,
  dictionary,
}: {
  me: Me;
  dictionary: Dictionary;
}) {
  const query = useQuery({
    queryKey: [...financeKey, "recurring"],
    queryFn: () => result(api.GET("/v3/finance/recurring")),
  });
  const [editing, setEditing] = useState<{
    row: Recurring;
    action: "amount" | "pause" | "resume";
  }>();
  const canWrite = me.permissions.includes("finance.write");
  return (
    <>
      <Card title={t.tabs.recurring}>
        {canWrite && <RecurringCreate dictionary={dictionary} />}
        <State query={query} />
        {query.data?.items.length ? (
          <Table tableId="finance.recurring.1"
            caption={t.tabs.recurring}
            headings={[
              f.counterparty,
              f.category,
              f.amount,
              t.day,
              t.starts,
              t.ends,
              f.status,
              f.edit,
            ]}
          >
            {query.data.items.map((row) => (
              <tr key={row.id}>
                <td>{row.counterparty || row.note || f.unknown}</td>
                <td>
                  {dictionary.categories.find(
                    (c) => c.code === row.category_code,
                  )?.name || f.unknown}
                </td>
                <td className="numeric">
                  <Value value={row.amount} />
                </td>
                <td className="numeric">{row.day_of_month}</td>
                <td>{date(row.starts_on)}</td>
                <td>{date(row.ends_on)}</td>
                <td>
                  <Badge tone={row.active ? "success" : "neutral"}>
                    {row.active ? t.active : t.paused}
                  </Badge>
                </td>
                <td>
                  {canWrite && (
                    <div className="row x7-wrap">
                      <Button
                        onClick={() =>
                          setEditing({
                            row,
                            action: row.active ? "pause" : "resume",
                          })
                        }
                      >
                        {row.active ? t.pause : t.resume}
                      </Button>
                      <Button
                        onClick={() => setEditing({ row, action: "amount" })}
                      >
                        {t.editAmount}
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          !query.isPending && <NoData reason={t.noRecurring} />
        )}
      </Card>
      <Dialog
        open={!!editing}
        onOpenChange={(v) => {
          if (!v) setEditing(undefined);
        }}
        title={
          editing?.action === "amount"
            ? t.editAmount
            : editing?.action === "pause"
              ? t.pause
              : t.resume
        }
        description={t.recurringHint}
      >
        {editing && (
          <RecurringEdit
            key={`${editing.row.id}:${editing.action}`}
            {...editing}
            done={() => setEditing(undefined)}
          />
        )}
      </Dialog>
    </>
  );
}
function RecurringEdit({
  row,
  action,
  done,
}: {
  row: Recurring;
  action: "amount" | "pause" | "resume";
  done: () => void;
}) {
  const today = moscowDate();
  const [day, setDay] = useState(
      today < row.starts_on
        ? row.starts_on
        : today > row.ends_on
          ? row.ends_on
          : today,
    ),
    [amount, setAmount] = useState(row.amount);
  const mutation = useWrite(
    () =>
      action === "pause"
        ? result(
            api.DELETE("/v3/finance/recurring/{identity}", {
              params: {
                path: { identity: row.id },
                query: { version: row.version, effective_on: day },
              },
            }),
          )
        : result(
            api.PUT("/v3/finance/recurring/{identity}", {
              params: { path: { identity: row.id } },
              body: {
                version: row.version,
                effective_on: day,
                ...(action === "amount"
                  ? { amount: exactAmount(amount)! }
                  : { active: true }),
              },
            }),
          ),
    done,
  );
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate(undefined);
      }}
    >
      <FormSection>
        <PeriodPicker
          mode="date"
          label={t.effective}
          value={day}
          min={row.starts_on}
          max={row.ends_on}
          required
          onChange={setDay}
        />
        {action === "amount" && (
          <Input
            label={f.amount}
            value={amount}
            inputMode="decimal"
            required
            onChange={(e) => setAmount(e.target.value)}
          />
        )}
        <Failure error={mutation.error} />
        <Button
          variant="primary"
          type="submit"
          disabled={
            mutation.isPending ||
            !day ||
            (action === "amount" &&
              (!exactAmount(amount) || Number(exactAmount(amount)) <= 0))
          }
        >
          {t.confirm}
        </Button>
      </FormSection>
    </form>
  );
}
export function RecurringCreate({
  dictionary,
  expense,
}: {
  dictionary: Dictionary;
  expense?: Expense;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>
        {expense ? t.regular : t.newRecurring}
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.newRecurring}
        description={t.recurringHint}
      >
        {open && (
          <CreateForm
            dictionary={dictionary}
            expense={expense}
            done={() => setOpen(false)}
          />
        )}
      </Dialog>
    </>
  );
}
function CreateForm({
  dictionary,
  expense,
  done,
}: {
  dictionary: Dictionary;
  expense?: Expense;
  done: () => void;
}) {
  const [id] = useState(() => crypto.randomUUID()),
    [amount, setAmount] = useState(expense?.amount || ""),
    [category, setCategory] = useState(expense?.category_code || ""),
    [account, setAccount] = useState(
      expense?.account || (dictionary.accounts || [])[0]?.code || "",
    );
  const [starts, setStarts] = useState(moscowDate()),
    [ends, setEnds] = useState(
      () => `${Number(moscowDate().slice(0, 4)) + 1}${moscowDate().slice(4)}`,
    ),
    [day, setDay] = useState(
      String(Number((expense?.paid_on || moscowDate()).slice(8, 10))),
    );
  const [counterparty, setCounterparty] = useState(expense?.counterparty || ""),
    [note, setNote] = useState(expense?.note || "");
  const chosen = dictionary.categories.find((c) => c.code === category);
  const mutation = useWrite(
    () =>
      result(
        api.POST("/v3/finance/recurring", {
          body: {
            id,
            expense_id: expense?.id,
            amount: exactAmount(amount)!,
            category_code: category,
            kind: chosen!.kind,
            account,
            starts_on: starts,
            ends_on: ends,
            day_of_month: Number(day),
            counterparty,
            note,
          },
        }),
      ),
    done,
  );
  return (
    <form
      className="p6-editor"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate(undefined);
      }}
    >
      <FormSection>
        <Input
          label={f.amount}
          value={amount}
          inputMode="decimal"
          required
          onChange={(e) => setAmount(e.target.value)}
        />
        <Select
          label={f.category}
          value={category}
          onChange={setCategory}
          options={dictionary.categories
            .filter((c) => c.direction !== "in")
            .map((c) => ({ value: c.code, label: c.name }))}
        />
        <Select
          label={inputCopy.account}
          value={account}
          onChange={setAccount}
          options={(dictionary.accounts || []).map((c) => ({
            value: c.code,
            label: c.name,
          }))}
        />
        <Input
          label={t.day}
          type="number"
          min={1}
          max={31}
          value={day}
          required
          onChange={(e) => setDay(e.target.value)}
        />
        <PeriodPicker
          mode="date"
          label={t.starts}
          value={starts}
          required
          onChange={setStarts}
        />
        <PeriodPicker
          mode="date"
          label={t.ends}
          value={ends}
          min={starts}
          required
          onChange={setEnds}
        />
        <Input
          label={f.counterparty}
          value={counterparty}
          maxLength={300}
          onChange={(e) => setCounterparty(e.target.value)}
        />
        <Input
          label={f.comment}
          value={note}
          maxLength={500}
          onChange={(e) => setNote(e.target.value)}
        />
        <Failure error={mutation.error} />
        <Button
          variant="primary"
          type="submit"
          disabled={
            mutation.isPending ||
            !chosen ||
            !account ||
            !exactAmount(amount) ||
            Number(exactAmount(amount)) <= 0
          }
        >
          {f.save}
        </Button>
      </FormSection>
    </form>
  );
}
