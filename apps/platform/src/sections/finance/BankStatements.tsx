import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { DrillLink } from "../../experience/Navigation";
import { date } from "../../lib/format";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Checkbox, FormSection, Input, Toolbar } from "../../ui/primitives";
import { bank as t } from "../../i18n/bank";
import { f } from "./copy";
import { readFile } from "./InputShared";
import { response } from "./model";
import { Failure, State, Table, Value, financeKey, useWrite } from "./shared";

type Account = components["schemas"]["BankAccountOut"];
type AccountWrite = components["schemas"]["BankAccountWrite"];
type Preview = components["schemas"]["BankStatementPreview"];

export default function BankStatements({ writable }: { writable: boolean }) {
  const accounts = useQuery({
    queryKey: [...financeKey, "bank-accounts"],
    queryFn: () => response(api.GET("/v3/finance/bank-accounts")),
  });
  const [edit, setEdit] = useState<{ account?: Account }>();
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Preview>();
  const [outcome, setOutcome] = useState<components["schemas"]["BankStatementResult"]>();
  const inspect = useWrite(async (upload: File) => {
    const { content } = await readFile(upload);
    return response(api.POST("/v3/finance/bank-statements/preview", { body: { content } }));
  }, setPreview);
  const apply = useWrite((current: Preview) =>
    response(api.POST("/v3/finance/bank-statements/{identity}/apply", {
      params: { path: { identity: current.id } },
      body: { version: current.version },
    })),
  (result) => {
    setOutcome(result);
    setPreview(undefined);
  });

  return (
    <section id="bank-statements" className="stack dashboard-gap" aria-label={t.statement}>
      <Card title={t.accounts}>
        <State query={accounts} />
        {accounts.data?.items.length === 0 && <p className="muted">{t.noAccounts}</p>}
        {accounts.data?.items.length ? (
          <ul className="stack">
            {accounts.data.items.map((account) => (
              <li key={account.code}>
                <p><strong>{account.name}</strong> · {account.is_primary ? t.primary : t.extra}</p>
                <p className="muted">{account.number
                  ? [account.bank_name, account.number, account.bic, account.currency].join(" · ")
                  : t.noDetails}</p>
                <p>{account.statement_through
                  ? <>{t.lastOperation} {date(account.statement_through)}</>
                  : t.noStatement}</p>
                {writable && <Button onClick={() => setEdit({ account })}>{t.edit}</Button>}
              </li>
            ))}
          </ul>
        ) : null}
        {writable && <><p className="muted">{t.editHint}</p><Button onClick={() => setEdit({})}>{t.add}</Button></>}
      </Card>
      {edit && <AccountForm account={edit.account} close={() => setEdit(undefined)} />}
      <Card title={t.statement}>
        <DrillLink href="/help?section=finance#finance-expenses" title={t.help} />
        {writable ? (
          <FormSection>
            <Input label={t.file} type="file" accept=".txt,.1c,.1cclientbankexchange" hint={t.fileHint}
              onChange={(event) => {
                setFile(event.target.files?.[0]);
                setPreview(undefined);
                setOutcome(undefined);
                inspect.reset();
              }} />
            <Toolbar>
              <Button variant="primary" disabled={!file || inspect.isPending} onClick={() => file && inspect.mutate(file)}>
                {t.preview}
              </Button>
              <Button asChild>
                <a href="/settings?tab=import&target=bank_statement">{t.tabularUpload}</a>
              </Button>
            </Toolbar>
          </FormSection>
        ) : <p className="muted">{t.readOnly}</p>}
        <Failure error={inspect.error} />
        {outcome && <p role="status">{outcome.unchanged && !outcome.unclear
          ? t.applied
          : `Проведено операций: ${outcome.created}. Уже есть: ${outcome.existing}. Выплат сверено: ${outcome.matched}. Требуют проверки: ${outcome.unclear}.`}</p>}
        {outcome?.matched || outcome?.unclear
          ? <DrillLink href="/finance?tab=reconciliation" title="Открыть сверку выплат" />
          : null}
      </Card>
      {preview && <Dialog open onOpenChange={(open) => {
        if (!open && !apply.isPending) {
          setPreview(undefined);
          apply.reset();
        }
      }} title={t.previewTitle} description={preview.unclear ? t.skipped : t.fileHint}>
        <p>{t.new}: {preview.new} · {t.existing}: {preview.existing} · {t.unclear}: {preview.unclear}</p>
        {preview.applied && <p>{t.applied}</p>}
        {!preview.rows.length && <p>{t.empty}</p>}
        {!!preview.rows.length && (
          <Table tableId="finance.bank-statement.preview" caption={t.previewTitle} headings={[f.date, t.account, t.counterparty, f.amount, f.status]}>
            {preview.rows.slice(0, 200).map((row, index) => (
              <tr key={`${row.line}-${row.direction}-${index}`}>
                <td>{row.day ? date(row.day) : `${t.line} ${row.line}`}{row.number && <div>{t.document} № {row.number}</div>}</td>
                <td>{row.account || "Нет данных"}{row.direction && <div>{row.direction === "in" ? t.income : t.expense}</div>}</td>
                <td>{row.counterparty || "Нет данных"}{row.counter_account && <div>{row.counter_account}</div>}
                  {row.provider && <div>{t.payoutKind} · {t.providers[row.provider]}</div>}</td>
                <td><Value value={row.amount} reason="Сумма недоступна для этой строки" /></td>
                <td>{t[row.status]}{row.reason && <div>{row.reason}</div>}</td>
              </tr>
            ))}
          </Table>
        )}
        {preview.rows.length > 200 && <p>Показаны первые 200 строк из {preview.rows.length}. Счётчики относятся ко всему файлу.</p>}
        <Failure error={apply.error} />
        {!preview.applied && (preview.new > 0 || preview.existing > 0) && (
          <Button variant="primary" disabled={apply.isPending} onClick={() => apply.mutate(preview)}>{t.apply}</Button>
        )}
      </Dialog>}
    </section>
  );
}

function AccountForm({ account, close }: { account?: Account; close: () => void }) {
  const [form, setForm] = useState<AccountWrite>({
    name: account?.name ?? "",
    bank_name: account?.bank_name ?? "",
    number: "",
    bank_bic: account?.bic ?? "",
    currency: account?.currency ?? "RUB",
    is_primary: account?.is_primary ?? false,
  });
  const save = useWrite((body: AccountWrite) => account
    ? response(api.PATCH("/v3/finance/bank-accounts/{code}", {
      params: { path: { code: account.code } },
      body: { ...body, version: account.version },
    }))
    : response(api.POST("/v3/finance/bank-accounts", { body })), close);
  return (
    <Dialog open onOpenChange={(open) => { if (!open && !save.isPending) close(); }}
      title={account ? t.edit : t.add} description={t.editHint}>
      <form onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ ...form, number: form.number || null });
      }}>
        <FormSection>
          <Input label={t.account} value={form.name} required maxLength={120}
            onChange={(event) => setForm({ ...form, name: event.target.value })} />
          <Input label={t.bank} value={form.bank_name} required maxLength={120}
            onChange={(event) => setForm({ ...form, bank_name: event.target.value })} />
          <Input label={t.number} value={form.number ?? ""} placeholder={account?.number ?? undefined}
            required={!account?.number} readOnly={!!account?.number} autoComplete="off"
            inputMode="numeric" pattern="[0-9]{20}" maxLength={20}
            onChange={(event) => setForm({ ...form, number: event.target.value })} />
          <Input label={t.bic} value={form.bank_bic} required inputMode="numeric" pattern="[0-9]{9}" maxLength={9}
            onChange={(event) => setForm({ ...form, bank_bic: event.target.value })} />
          <Input label={t.currency} value={form.currency} required pattern="[A-Z]{3}" maxLength={3}
            hint="Укажите код из трёх букв. Проводить выписки можно по рублёвым счетам."
            onChange={(event) => setForm({ ...form, currency: event.target.value.toUpperCase() })} />
          <label className="row-start">
            <Checkbox label={t.primary} checked={form.is_primary ?? false}
              onChange={(is_primary) => setForm({ ...form, is_primary })} />
            <span>{t.primary}</span>
          </label>
          <Failure error={save.error} />
          <Button variant="primary" type="submit" disabled={save.isPending}>{t.save}</Button>
        </FormSection>
      </form>
    </Dialog>
  );
}
