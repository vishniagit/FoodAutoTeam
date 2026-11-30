import { FormSection } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { useState } from "react";
import { api } from "../../api/client";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f } from "./copy";
import { exactAmount, response, type Expense } from "./model";
import { Failure, useWrite } from "./shared";
import { inputCopy as t } from "./inputCopy";
import { type Dictionary } from "./Expenses";

export function ExpenseEditor({
  row,
  dictionary,
  done,
}: {
  row: Expense;
  dictionary: Dictionary;
  done: () => void;
}) {
  const [category, setCategory] = useState(row.category_code);
  const [amount, setAmount] = useState(row.amount);
  const [day, setDay] = useState(row.paid_on);
  const [counterparty, setCounterparty] = useState(row.counterparty);
  const [removeOpen, setRemoveOpen] = useState(false);
  const remove = useWrite(
    () =>
      response(
        api.DELETE("/v3/expenses/{identity}", {
          params: {
            path: { identity: row.id },
            query: { version: row.version, confirm: true },
          },
        }),
      ),
    done,
  );
  const [period, setPeriod] = useState(row.period.slice(0, 7));
  const [note, setNote] = useState(row.note);
  const categories = dictionary.categories.filter(
    (c) =>
      c.direction === "both" ||
      c.direction === row.direction ||
      (row.direction === "in" &&
        ["opex", "salary", "financial_expense", "tax", "cogs_payment"].includes(
          c.kind,
        )),
  );
  const chosen = categories.find((c) => c.code === category);
  const mutation = useWrite(
    () =>
      response(
        api.PATCH("/v3/expenses/{identity}", {
          params: { path: { identity: row.id } },
          body: {
            version: row.version,
            amount: exactAmount(amount)!,
            paid_on: day,
            counterparty,
            category_code: category,
            kind: chosen!.kind,
            period: period + "-01",
            note: note.trim(),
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
        <strong>{row.counterparty || row.category}</strong>
        <Input
          label={f.amount}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          required
          inputMode="decimal"
        />
        <PeriodPicker
          mode="date"
          label={f.date}
          value={day}
          onChange={setDay}
          required
        />
        <Input
          label={f.counterparty}
          value={counterparty}
          onChange={(e) => setCounterparty(e.target.value)}
          maxLength={300}
        />
        <Select
          label={f.category}
          value={category}
          options={categories.map((c) => ({ value: c.code, label: c.name }))}
          onChange={setCategory}
        />
        <PeriodPicker
          mode="month"
          label={f.period}
          required
          value={period}
          onChange={setPeriod}
        />
        <Input
          label={f.comment}
          maxLength={500}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <Failure error={mutation.error} />
        <Button
          variant="primary"
          type="submit"
          disabled={
            mutation.isPending ||
            !chosen ||
            !period ||
            !day ||
            exactAmount(amount) === null ||
            Number(exactAmount(amount)) <= 0
          }
        >
          {f.save}
        </Button>
        {!(
          row.source.document ||
          row.source.source_id ||
          row.source.split_key
        ) && (
          <Button type="button" onClick={() => setRemoveOpen(true)}>
            {t.remove}
          </Button>
        )}
        <Dialog
          open={removeOpen}
          onOpenChange={setRemoveOpen}
          title={t.removeTitle}
          description={t.removeDescription}
        >
          <Failure error={remove.error} />
          <Button
            disabled={remove.isPending}
            onClick={() => remove.mutate(undefined)}
          >
            {t.confirm}
          </Button>
        </Dialog>
      </FormSection>
    </form>
  );
}
