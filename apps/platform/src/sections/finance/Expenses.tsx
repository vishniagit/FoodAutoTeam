import { useScreenState } from "../../experience/Navigation";
import PeriodPicker from "../../ui/PeriodPicker";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  Input,
  Select,
  Toolbar,
  Checkbox,
} from "../../ui/primitives";
import { Dialog, Inspector } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import {
  exactAmount,
  list,
  monthLabel,
  record,
  response,
  text,
  type Data,
  type Expense,
} from "./model";
import {
  Failure,
  financeKey,
  History,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
import ExpenseCreate from "./ExpenseCreate";
import Imports from "./Imports";
import { ExportButton } from "./InputShared";
import { inputCopy as t } from "./inputCopy";
type Dictionary = components["schemas"]["FinanceDictionary"];
type Rule = components["schemas"]["LabelRule"];
export default function Expenses({ month, me }: { month: string; me: Me }) {
  const [tab, setTab] = useState<keyof typeof f.expensesTabs>("journal");
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => response(api.GET("/v3/finance/dictionary")),
  });
  return (
    <>
      <div className="p6-tabs" role="group" aria-label={f.tabs.expenses}>
        {Object.entries(f.expensesTabs).map(([id, title]) => (
          <Button
            key={id}
            aria-pressed={tab === id}
            variant={tab === id ? "secondary" : "ghost"}
            onClick={() => setTab(id as typeof tab)}
          >
            {title}
          </Button>
        ))}
      </div>
      <State query={dictionary} />
      {dictionary.data &&
        (tab === "journal" ? (
          <Journal
            key={month}
            month={month}
            me={me}
            dictionary={dictionary.data}
          />
        ) : tab === "rules" ? (
          <Rules me={me} dictionary={dictionary.data} />
        ) : (
          <>
            <Imports me={me} dictionary={dictionary.data} />
            <Sources />
          </>
        ))}
    </>
  );
}
function Journal({
  month,
  me,
  dictionary,
}: {
  month: string;
  me: Me;
  dictionary: Dictionary;
}) {
  const [category, setCategory] = useScreenState("category", (params) => params.get("category") || "all");
  const [search, setSearch] = useScreenState("search", "");
  const [checked, setChecked] = useState<Expense[]>([]);
  const [bulkCategory, setBulkCategory] = useState("");
  const [bulkOpen, setBulkOpen] = useState(false);
  const bulk = useWrite(
    () =>
      response(
        api.POST("/v3/expenses/bulk-category", {
          body: {
            items: checked.map((r) => ({ id: r.id, version: r.version })),
            category_code: bulkCategory,
          },
        }),
      ),
    () => {
      setChecked([]);
      setBulkOpen(false);
    },
  );
  const [review, setReview] = useState("all");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Expense | null>(null);
  const query = useQuery({
    queryKey: [
      ...financeKey,
      "expenses",
      month,
      category,
      review,
      offset,
      search,
    ],
    queryFn: () =>
      response(
        api.GET("/v3/expenses", {
          params: {
            query: {
              period: month,
              q: search,
              category: category === "all" ? undefined : category,
              review: review === "all" ? undefined : review === "yes",
              offset,
              limit: 50,
            },
          },
        }),
      ),
  });
  const history = useQuery({
    queryKey: [...financeKey, "expense-history", selected?.id],
    enabled: !!selected,
    queryFn: () =>
      response(
        api.GET("/v3/expenses/{identity}/history", {
          params: { path: { identity: selected!.id } },
        }),
      ),
  });
  return (
    <>
      <Toolbar>
        <Input
          label={t.search}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
            setChecked([]);
          }}
        />
        <Select
          label={f.category}
          value={category}
          options={[
            { value: "all", label: f.allCategories },
            ...dictionary.categories.map((c) => ({
              value: c.code,
              label: c.name,
            })),
          ]}
          onChange={(v) => {
            setCategory(v);
            setChecked([]);
            setOffset(0);
          }}
        />
        <Select
          label={f.review}
          value={review}
          options={[
            { value: "all", label: f.all },
            { value: "yes", label: f.needsReview },
            { value: "no", label: f.checked },
          ]}
          onChange={(v) => {
            setReview(v);
            setChecked([]);
            setOffset(0);
          }}
        />
        {me.permissions.includes("finance.write") && (
          <ExpenseCreate month={month} dictionary={dictionary} />
        )}
        <ExportButton
          body={{
            kind: "expenses",
            months: month,
            q: search,
            category: category === "all" ? undefined : category,
            review: review === "all" ? undefined : review === "yes",
          }}
        />
        <span className="grow" />
        {query.data && (
          <span className="small muted">{f.records(query.data.count)}</span>
        )}
      </Toolbar>
      {me.permissions.includes("finance.write") && checked.length > 0 && (
        <Toolbar>
          <span>{t.selected(checked.length)}</span>
          <Button onClick={() => setBulkOpen(true)}>{t.bulk}</Button>
        </Toolbar>
      )}
      <Dialog
        open={bulkOpen}
        onOpenChange={setBulkOpen}
        title={t.bulk}
        description={t.selected(checked.length)}
      >
        <Select
          label={f.category}
          value={bulkCategory}
          onChange={setBulkCategory}
          options={dictionary.categories.map((c) => ({
            value: c.code,
            label: c.name,
          }))}
        />
        <Failure error={bulk.error} />
        <Button
          disabled={bulk.isPending || !bulkCategory}
          onClick={() => bulk.mutate(undefined)}
        >
          {f.save}
        </Button>
      </Dialog>
      <State query={query} />
      {query.data && (
        <Card title={`${f.expensesTabs.journal} · ${monthLabel(month)}`}>
          {query.data.items.length ? (
            <Table
              caption={f.expensesTabs.journal}
              headings={[
                t.select,
                f.date,
                f.period,
                f.counterparty,
                f.category,
                f.amount,
                f.status,
                f.history,
              ]}
            >
              {query.data.items.map((row) => (
                <tr key={row.id}>
                  <td>
                    {me.permissions.includes("finance.write") && (
                      <Checkbox
                        label={`${t.select}: ${row.counterparty || row.category}`}
                        checked={checked.some((r) => r.id === row.id)}
                        onChange={(v) =>
                          setChecked(
                            v
                              ? [...checked, row]
                              : checked.filter((r) => r.id !== row.id),
                          )
                        }
                      />
                    )}
                  </td>
                  <td>{date(row.paid_on)}</td>
                  <td>{monthLabel(row.period.slice(0, 7))}</td>
                  <td>{row.counterparty || f.unknown}</td>
                  <td>{row.category || f.unknown}</td>
                  <td className="numeric">
                    <Value value={row.amount} />
                  </td>
                  <td>
                    <Badge tone={row.review ? "warning" : "success"}>
                      {row.review ? f.needsReview : f.checked}
                    </Badge>
                  </td>
                  <td>
                    <Button
                      onClick={() => setSelected(row)}
                      aria-label={`${f.history}: ${row.counterparty || row.category}`}
                    >
                      {me.permissions.includes("finance.write")
                        ? f.edit
                        : f.history}
                    </Button>
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <NoData />
          )}
          <div className="row-between">
            <Button
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - 50))}
            >
              {f.previous}
            </Button>
            <span className="small muted">
              {query.data.items.length ? offset + 1 : 0}–
              {offset + query.data.items.length}
            </span>
            <Button
              disabled={!query.data.has_more}
              onClick={() => setOffset(offset + 50)}
            >
              {f.next}
            </Button>
          </div>
          {!query.data.payroll_access && (
            <p className="small muted">{f.payrollHint}</p>
          )}
        </Card>
      )}
      <Inspector
        open={!!selected}
        onOpenChange={(open) => !open && setSelected(null)}
        title={f.history}
      >
        {selected && (
          <>
            {me.permissions.includes("finance.write") && (
              <ExpenseEditor
                key={`${selected.id}:${selected.version}`}
                row={selected}
                dictionary={dictionary}
                done={() => setSelected(null)}
              />
            )}
            <State query={history} />
            {history.data && <History items={history.data.items} />}
          </>
        )}
      </Inspector>
    </>
  );
}
function ExpenseEditor({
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
    (c) => c.direction === "both" || c.direction === row.direction,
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
    </form>
  );
}
function Rules({ me, dictionary }: { me: Me; dictionary: Dictionary }) {
  const query = useQuery({
    queryKey: [...financeKey, "rules"],
    queryFn: () => response(api.GET("/v3/finance/rules")),
  });
  const [label, setLabel] = useState("");
  const [category, setCategory] = useState("");
  const [direction, setDirection] = useState<"in" | "out">("out");
  const [scope, setScope] = useState<"all" | "actual" | "plan">("all");
  const [preview, setPreview] = useState<{ result: Data; body: Rule } | null>(
    null,
  );
  const chosen = dictionary.categories.find(
    (c) => c.code === category && c.direction === direction,
  );
  const allowed =
    me.permissions.includes("finance.write") && dictionary.payroll_access;
  const payload = (): Rule => ({
    label: label.trim(),
    category_code: category,
    kind: chosen!.kind,
    direction,
    applies_to: scope,
  });
  const previewMutation = useWrite(
    (body: Rule) => response(api.POST("/v3/finance/rules/preview", { body })),
    (result) => setPreview({ result, body: payload() }),
  );
  const save = useWrite(
    () =>
      response(
        api.PUT("/v3/finance/rules", {
          body: {
            ...preview!.body,
            version: Number(preview!.result.version),
            preview_hash: text(preview!.result.preview_hash),
          },
        }),
      ),
    () => setPreview(null),
  );
  const reset = () => {
    setPreview(null);
    previewMutation.reset();
    save.reset();
  };
  return (
    <>
      <State query={query} />
      <Card title={f.expensesTabs.rules}>
        {query.data?.items.length ? (
          <Table
            caption={f.expensesTabs.rules}
            headings={[f.label, f.category, f.direction]}
          >
            {query.data.items.map((r, i) => (
              <tr key={text(r.id, String(i))}>
                <td>{text(r.label, text(r.match_text))}</td>
                <td>
                  {dictionary.categories.find((c) => c.code === r.category_code)
                    ?.name || text(r.category_code)}
                </td>
                <td>
                  {f.directions[r.direction as "in" | "out"] || f.unknown}
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          query.data && <NoData />
        )}
      </Card>
      <Card title={f.preview}>
        {allowed ? (
          <form
            className="p6-editor"
            onSubmit={(e) => {
              e.preventDefault();
              previewMutation.mutate(payload());
            }}
          >
            <fieldset
              className="p6-rule-fields"
              disabled={previewMutation.isPending || save.isPending}
            >
              <Input
                label={f.label}
                value={label}
                required
                maxLength={300}
                onChange={(e) => {
                  setLabel(e.target.value);
                  reset();
                }}
              />
              <Select
                label={f.direction}
                value={direction}
                options={Object.entries(f.directions).map(([value, label]) => ({
                  value,
                  label,
                }))}
                onChange={(v) => {
                  setDirection(v as typeof direction);
                  setCategory("");
                  reset();
                }}
              />
              <Select
                label={f.category}
                value={category}
                options={dictionary.categories
                  .filter((c) => c.direction === direction)
                  .map((c) => ({ value: c.code, label: c.name }))}
                onChange={(v) => {
                  setCategory(v);
                  reset();
                }}
              />
              <Select
                label={f.applies}
                value={scope}
                options={Object.entries(f.scopes).map(([value, label]) => ({
                  value,
                  label,
                }))}
                onChange={(v) => {
                  setScope(v as typeof scope);
                  reset();
                }}
              />
              <Button
                type="submit"
                disabled={
                  !label.trim() ||
                  !chosen ||
                  previewMutation.isPending ||
                  save.isPending
                }
              >
                {f.preview}
              </Button>
              <Failure error={previewMutation.error} />
              {preview && (
                <div className="p6-preview">
                  <p>
                    {f.operations}: {text(preview.result.operations)} ·{" "}
                    {f.plans}: {text(preview.result.monthly_plans)} ·{" "}
                    {f.protected}: {text(preview.result.protected_count)}
                  </p>
                  <Value value={record(preview.result.amounts).combined} />
                  <Button
                    type="button"
                    variant="primary"
                    disabled={save.isPending}
                    onClick={() => save.mutate(undefined)}
                  >
                    {f.save}
                  </Button>
                </div>
              )}
              <Failure error={save.error} />
              <p className="small muted">{f.previewFirst}</p>
            </fieldset>
          </form>
        ) : (
          <p className="muted">{f.ruleAccess}</p>
        )}
      </Card>
    </>
  );
}
function Sources() {
  const sources = useQuery({
    queryKey: [...financeKey, "sources"],
    queryFn: () => response(api.GET("/v3/finance/sources")),
  });
  const files = useQuery({
    queryKey: [...financeKey, "imports"],
    queryFn: () => response(api.GET("/v3/finance/imports")),
  });
  const [selected, setSelected] = useState<Data | null>(null);
  const history = useQuery({
    queryKey: [...financeKey, "source-history", selected?.id],
    enabled: !!selected,
    queryFn: () =>
      response(
        api.GET("/v3/finance/sources/{identity}/history", {
          params: { path: { identity: text(selected?.id) } },
        }),
      ),
  });
  return (
    <>
      <State query={sources} />
      <Card title={f.sheets}>
        {sources.data &&
          (sources.data.items.length ? (
            <Table caption={f.sheets} headings={[f.name, f.date, f.loads]}>
              {sources.data.items.map((s, i) => (
                <tr key={text(s.id, String(i))}>
                  <th scope="row">{text(s.name)}</th>
                  <td>
                    {s.last_success_at
                      ? date(text(s.last_success_at))
                      : f.unknown}
                  </td>
                  <td>
                    <Button onClick={() => setSelected(s)}>{f.loads}</Button>
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <NoData reason={f.sourceUnavailable} />
          ))}
      </Card>
      <State query={files} />
      <Card title={`${f.file} · ${f.loads}`}>
        {files.data &&
          (files.data.items.length ? (
            <div className="stack">
              {files.data.items.map((file, i) => (
                <details key={text(file.id, String(i))} className="p6-history">
                  <summary>
                    {text(file.name)} ·{" "}
                    {file.created_at ? date(text(file.created_at)) : f.unknown}{" "}
                    · {file.applied ? f.applied : f.notApplied}
                  </summary>
                  <p>
                    {f.operations}: {text(file.operations)} · {f.needsReview}:{" "}
                    {text(file.invalid_rows)}
                  </p>
                  <Table caption={f.loads} headings={[f.source, f.result]}>
                    {list(file.issues).map((issue, j) => (
                      <tr key={j}>
                        <td>
                          {text(issue.sheet)} · {text(issue.line)}
                        </td>
                        <td>
                          {Array.isArray(issue.problems)
                            ? issue.problems.map((v) => text(v)).join("; ")
                            : f.unknown}
                        </td>
                      </tr>
                    ))}
                  </Table>
                </details>
              ))}
            </div>
          ) : (
            <NoData />
          ))}
      </Card>
      <Inspector
        open={!!selected}
        onOpenChange={(open) => !open && setSelected(null)}
        title={f.loads}
      >
        <State query={history} />
        {history.data && (
          <History items={[...history.data.items, ...history.data.changes]} />
        )}
      </Inspector>
    </>
  );
}
