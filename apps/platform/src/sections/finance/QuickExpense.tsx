import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import type { components } from "../../api/schema";
import {
  Button,
  Input,
  Select,
  FormSection,
  FileInput,
} from "../../ui/primitives";
import { encodedFile, validFile } from "../../ui/Attachments";
import { Failure, State, financeKey, useWrite } from "./shared";
import { exactAmount, moscowDate, record } from "./model";
import { defaultAccount, repeatExpense } from "./x7-model";
import { f } from "./copy";
import { inputCopy } from "./inputCopy";
import { x7 as t } from "./x7-copy";
import "./x7.css";
import PeriodPicker from "../../ui/PeriodPicker";
import { useScreenActive } from "../../experience/address";
export default function QuickExpense({
  keyboard = false,
}: {
  keyboard?: boolean;
}) {
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => result(api.GET("/v3/finance/dictionary")),
  });
  const defaults = useQuery({
    queryKey: [...financeKey, "quick-defaults"],
    queryFn: () => result(api.GET("/v3/expenses/quick-defaults")),
  });
  return (
    <>
      <State query={dictionary} />
      <State query={defaults} />
      {dictionary.data && defaults.data && (
        <QuickExpenseForm
          dictionary={dictionary.data}
          defaults={defaults.data}
          keyboard={keyboard}
        />
      )}
    </>
  );
}
export function QuickExpenseForm({
  dictionary,
  defaults,
  keyboard,
}: {
  dictionary: components["schemas"]["FinanceDictionary"];
  defaults: Record<string, unknown>;
  keyboard: boolean;
}) {
  const active = useScreenActive();
  const [id, setId] = useState(() => crypto.randomUUID());
  const [day, setDay] = useState(moscowDate()),
    [amount, setAmount] = useState(""),
    [category, setCategory] = useState("");
  const [account, setAccount] = useState(() =>
    defaultAccount(defaults.account, dictionary.accounts || []),
  );
  const [counterparty, setCounterparty] = useState(""),
    [note, setNote] = useState("");
  const [files, setFiles] = useState<File[]>([]),
    [fileError, setFileError] = useState<Error>();
  const [last, setLast] = useState<components["schemas"]["Expense"] | null>(
    () =>
      Object.keys(record(defaults.last)).length
        ? (defaults.last as components["schemas"]["Expense"])
        : null,
  );
  const entry = useRef<HTMLElement>(null),
    saved = useRef<components["schemas"]["Expense"] | null>(null);
  const [staged, setStaged] = useState(false);
  const categories = dictionary.categories.filter(
    (c) => c.direction === "out" || c.direction === "both",
  );
  const chosen = categories.find((c) => c.code === category);
  const [hintDraft, setHintDraft] = useState({
    day,
    amount,
    account,
    counterparty,
    note,
  });
  useEffect(() => {
    const timer = setTimeout(
      () => setHintDraft({ day, amount, account, counterparty, note }),
      250,
    );
    return () => clearTimeout(timer);
  }, [day, amount, account, counterparty, note]);
  const hint = useQuery({
    queryKey: [...financeKey, "draft-suggestion", hintDraft],
    enabled:
      !!hintDraft.day &&
      !!hintDraft.account &&
      !!(
        hintDraft.counterparty ||
        hintDraft.note ||
        Number(exactAmount(hintDraft.amount))
      ),
    queryFn: () =>
      result(
        api.POST("/v3/expenses/suggest", {
          body: {
            paid_on: hintDraft.day,
            amount: exactAmount(hintDraft.amount) || "0",
            account: hintDraft.account,
            counterparty: hintDraft.counterparty,
            note: hintDraft.note,
          },
        }),
      ),
  });
  useEffect(() => {
    if (!keyboard || !active) return;
    const handler = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "n" &&
        !document.querySelector('[role="dialog"]')
      ) {
        e.preventDefault();
        entry.current
          ?.querySelector<HTMLInputElement>("[data-quick-expense-amount]")
          ?.focus();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [keyboard, active]);
  const mutation = useWrite(
    async () => {
      const row =
        saved.current ??
        (await result(
          api.POST("/v3/expenses", {
            body: {
              id,
              paid_on: day,
              period: day.slice(0, 7) + "-01",
              amount: exactAmount(amount)!,
              account,
              category_code: category,
              kind: chosen!.kind,
              direction: "out",
              counterparty,
              note,
              planned: false,
            },
          }),
        ));
      saved.current = row;
      setStaged(true);
      for (const file of files) {
        const options = await result(
          api.GET("/v3/files/{object_type}/{object_id}", {
            params: {
              path: { object_type: "cash_operation", object_id: row.id },
            },
          }),
        );
        await result(
          api.POST("/v3/files/{object_type}/{object_id}", {
            params: {
              path: { object_type: "cash_operation", object_id: row.id },
            },
            body: {
              object_version: options.object_version,
              file_name: file.name,
              mime_type: file.type,
              content_base64: await encodedFile(file),
              note: "",
            },
          }),
        );
        setFiles((pending) => pending.filter((p) => p !== file));
      }
      return row;
    },
    (row) => {
      setLast(row);
      saved.current = null;
      setStaged(false);
      setId(crypto.randomUUID());
      setAmount("");
      setCategory("");
      setNote("");
      setFiles([]);
      toast.success(t.saved);
      entry.current
        ?.querySelector<HTMLInputElement>("[data-quick-expense-amount]")
        ?.focus();
    },
  );
  useEffect(() => {
    if (mutation.isSuccess && !staged)
      entry.current
        ?.querySelector<HTMLInputElement>("[data-quick-expense-amount]")
        ?.focus();
  }, [mutation.isSuccess, staged]);
  function addFiles(selected: File[]) {
    if (selected.some((file) => !validFile(file))) {
      setFileError(new Error(t.invalidFile));
      return;
    }
    setFileError(undefined);
    setFiles((old) => [...old, ...selected]);
  }
  return (
    <section
      ref={entry}
      className="card x7-quick stack"
      aria-label={t.quick}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!mutation.isPending) addFiles([...e.dataTransfer.files]);
      }}
    >
      <div className="row-between">
        <h3>{t.quick}</h3>
        <Button
          type="button"
          disabled={!last || mutation.isPending || staged}
          onClick={() => {
            if (!last) return;
            const value = repeatExpense(last, moscowDate());
            setDay(value.day);
            setAmount(value.amount);
            setCategory(value.category);
            setAccount(
              defaultAccount(value.account, dictionary.accounts || []),
            );
            setCounterparty(value.counterparty);
            setNote(value.note);
            entry.current
              ?.querySelector<HTMLInputElement>("[data-quick-expense-amount]")
              ?.focus();
          }}
        >
          {t.repeat}
        </Button>
      </div>
      <p className="small muted">{t.quickHint}</p>
      <form
        className="x7-entry"
        onSubmit={(e) => {
          e.preventDefault();
          if (
            !mutation.isPending &&
            (staged || (chosen && Number(exactAmount(amount)) > 0))
          )
            mutation.mutate(undefined);
        }}
      >
        <fieldset
          disabled={mutation.isPending || staged}
          className="quick-expense-fields"
        >
          <FormSection>
            <PeriodPicker
              label={f.date}
              mode="date"
              value={day}
              required
              onChange={setDay}
            />
            <Input
              data-quick-expense-amount
              label={f.amount}
              value={amount}
              required
              inputMode="decimal"
              onChange={(e) => setAmount(e.target.value)}
            />
            <div className="field">
              <span>{f.category}</span>
              <Select
                label={f.category}
                value={category}
                onChange={setCategory}
                options={categories.map((c) => ({
                  value: c.code,
                  label: c.name,
                }))}
              />
            </div>
            <div className="field">
              <span>{inputCopy.account}</span>
              <Select
                label={inputCopy.account}
                value={account}
                onChange={setAccount}
                options={(dictionary.accounts || []).map((a) => ({
                  value: a.code,
                  label: a.name,
                }))}
              />
            </div>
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
          </FormSection>
        </fieldset>
        <div className="row x7-wrap">
          <FileInput
            label={t.receipt}
            hint={t.drop}
            accept=".pdf,.png,.jpg,.jpeg"
            multiple
            disabled={mutation.isPending}
            onChange={(event) => {
              const chosen = Array.from(event.target.files ?? []);
              if (chosen.length) addFiles(chosen);
              else {
                setFiles([]);
                setFileError(undefined);
              }
              event.target.value = "";
            }}
          />
          {files.map((file, i) => (
            <span className="small row" key={i}>
              {file.name}{" "}
              <Button
                type="button"
                aria-label={`${t.removeReceipt}: ${file.name}`}
                disabled={mutation.isPending}
                onClick={() =>
                  setFiles((pending) => pending.filter((p) => p !== file))
                }
              >
                {t.removeReceipt}
              </Button>
            </span>
          ))}
          <Button
            variant="primary"
            type="submit"
            disabled={
              mutation.isPending ||
              (!staged &&
                (!chosen ||
                  !account ||
                  !day ||
                  Number(exactAmount(amount)) <= 0 ||
                  !exactAmount(amount)))
            }
          >
            {t.saveNext}
          </Button>
        </div>
      </form>
      {hint.data && !staged && (
        <div className="row x7-wrap">
          <span className="small">
            {t.suggestion}:{" "}
            {categories.find((c) => c.code === hint.data!.category_code)?.name}{" "}
            · {hint.data.explanation}
          </span>
          <Button
            disabled={mutation.isPending}
            onClick={() => setCategory(hint.data!.category_code)}
          >
            {t.accept}
          </Button>
        </div>
      )}
      {staged && mutation.error && <p role="status">{t.retryReceipt}</p>}
      <Failure error={fileError || mutation.error || hint.error} />
    </section>
  );
}
