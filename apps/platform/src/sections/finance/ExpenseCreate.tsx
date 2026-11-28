import { FormSection } from "../../ui/primitives";
import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { useState } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Dialog } from "../../ui/overlays";
import { Failure, useWrite } from "./shared";
import { exactAmount, response, moscowDate } from "./model";
import { f } from "./copy";
import { inputCopy as t } from "./inputCopy";
type Dictionary = components["schemas"]["FinanceDictionary"];
export default function ExpenseCreate({
  month,
  dictionary,
}: {
  month: string;
  dictionary: Dictionary;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        {t.add}
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.add}
        description={t.createDescription}
      >
        {open && (
          <Form
            month={month}
            dictionary={dictionary}
            done={() => setOpen(false)}
          />
        )}
      </Dialog>
    </>
  );
}
function Form({
  month,
  dictionary,
  done,
}: {
  month: string;
  dictionary: Dictionary;
  done: () => void;
}) {
  const [id] = useState(() => crypto.randomUUID());
  const [day, setDay] = useState(moscowDate());
  const [period, setPeriod] = useState(month);
  const [amount, setAmount] = useState("");
  const [direction, setDirection] = useState<"in" | "out">("out");
  const [category, setCategory] = useState("");
  const [account, setAccount] = useState(dictionary.accounts?.[0]?.code || "");
  const [counterparty, setCounterparty] = useState("");
  const [planned, setPlanned] = useState(false);
  const [note, setNote] = useState("");
  const chosen = dictionary.categories.find((c) => c.code === category);
  const mutation = useWrite(
    () =>
      response(
        api.POST("/v3/expenses", {
          body: {
            id,
            paid_on: day,
            period: period + "-01",
            amount: exactAmount(amount)!,
            category_code: category,
            account,
            kind: chosen!.kind,
            direction,
            planned,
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
        <PeriodPicker
          mode="date"
          label={f.date}
          value={day}
          onChange={setDay}
          required
        />
        <PeriodPicker
          mode="month"
          label={f.period}
          value={period}
          onChange={setPeriod}
          required
        />
        <Input
          label={f.amount}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          required
          inputMode="decimal"
        />
        <Select
          label={f.direction}
          value={direction}
          onChange={(v) => {
            setDirection(v as typeof direction);
            setCategory("");
          }}
          options={Object.entries(f.directions).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <Select
          label={f.category}
          labelAside={<FieldHelp title={f.category} text={fieldHelp.expenseArticle} />}
          value={category}
          onChange={setCategory}
          options={dictionary.categories
            .filter(
              (c) =>
                c.direction === "both" ||
                c.direction === direction ||
                (direction === "in" &&
                  [
                    "opex",
                    "salary",
                    "financial_expense",
                    "tax",
                    "cogs_payment",
                  ].includes(c.kind)),
            )
            .map((c) => ({ value: c.code, label: c.name }))}
        />
        <Select
          label={t.account}
          value={account}
          onChange={setAccount}
          options={(dictionary.accounts || []).map((c) => ({
            value: c.code,
            label: c.name,
          }))}
        />
        <Input
          label={f.counterparty}
          value={counterparty}
          onChange={(e) => setCounterparty(e.target.value)}
          maxLength={300}
        />
        <Input
          label={f.note}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={500}
        />
        <Checkbox
          label={t.plannedPayment}
          showLabel
          checked={planned}
          onChange={setPlanned}
        />
        <Failure error={mutation.error} />
        <Button
          type="submit"
          variant="primary"
          disabled={
            mutation.isPending ||
            !chosen ||
            !account ||
            !day ||
            !period ||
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
