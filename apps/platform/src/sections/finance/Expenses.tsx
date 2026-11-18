import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { SavedViews } from "../../ui/SavedViews";
import { CustomFields } from "../../ui/CustomFields";
import { FormSection } from "../../ui/primitives";
import { useScreenState } from "../../experience/Navigation";
import PeriodPicker from "../../ui/PeriodPicker";
import { memo, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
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
import { f2 } from "./f2Copy";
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
import CategoryCreate from "./CategoryCreate";
import ExpenseCreate from "./ExpenseCreate";
import Imports from "./Imports";
import { ExportButton } from "./InputShared";
import { inputCopy as t } from "./inputCopy";
import { ExpenseInline } from "./ExpenseInline";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { objectActions } from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { p24 } from "../../i18n/p24";
import { BulkBar, BulkConfirm, rangeSelection } from "../../ui/BulkBar";
import { undoToast } from "../../ui/UndoToast";
import QuickExpense from "./QuickExpense";
import ExpenseReview from "./ExpenseReview";
import RecurringPayments, { RecurringCreate } from "./Recurring";
import ExpenseRule from "./ExpenseRule";
import ExpenseSummary from "./ExpenseSummary";
import ExpenseDestinations from "./ExpenseDestinations";
import { x7 } from "./x7-copy";
import { ScreenActive, useScreenActive } from "../../experience/address";
import { placementHref } from "../marketing/model";
import { m as marketingCopy } from "../marketing/copy";
import { marketingKey } from "../marketing/shared";
import NewArticles from "./NewArticles";
type Dictionary = components["schemas"]["FinanceDictionary"];
type Rule = components["schemas"]["LabelRule"];
const ReviewPanel = memo(ExpenseReview);
const RecurringPanel = memo(RecurringPayments);
export default function Expenses({ month, me }: { month: string; me: Me }) {
  const active = useScreenActive();
  const [tab, setTab] = useScreenState<keyof typeof x7.tabs>(
    "expenseTab",
    (params) => {
      if (params.get("new_articles") === "1") return "journal";
      const value = params.get("expenseTab");
      return value && value in x7.tabs
        ? (value as keyof typeof x7.tabs)
        : "journal";
    },
  );
  const [visited, setVisited] = useState(() => new Set([tab]));
  useEffect(() => {
    if (!visited.has(tab)) setVisited((old) => new Set([...old, tab]));
  }, [tab, visited]);
  useEffect(() => {
    if (!active || !me.permissions.includes("finance.write")) return;
    const handler = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "n" &&
        !document.querySelector('[role="dialog"]') &&
        tab !== "journal"
      ) {
        e.preventDefault();
        setTab("journal");
        setTimeout(
          () =>
            [
              ...document.querySelectorAll<HTMLInputElement>(
                "[data-quick-expense-amount]",
              ),
            ]
              .find((input) => input.checkVisibility())
              ?.focus(),
          100,
        );
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [tab, setTab, me.permissions, active]);
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => response(api.GET("/v3/finance/dictionary")),
  });
  return (
    <ScreenLayout page="finance:expenses">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <>
      <div className="p6-tabs" role="group" aria-label={f.tabs.expenses}>
        {Object.entries(x7.tabs).map(([id, title]) => (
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
      {me.permissions.includes("finance.write") && <CategoryCreate />}
      <State query={dictionary} />
      {dictionary.data && (
        <>
          <ScreenActive.Provider value={active && tab === "journal"}>
            <div className="stack x7-panel" hidden={tab !== "journal"}>
              {(tab === "journal" || visited.has("journal")) && (
                <>
                  <NewArticles dictionary={dictionary.data} writable={me.permissions.includes("finance.write")} />
                  <ExpenseSummary
                    month={month}
                    review={() => setTab("review")}
                  />
                  {me.permissions.includes("finance.write") && (
                    <QuickExpense keyboard />
                  )}
                  <Journal
                    key={month}
                    month={month}
                    me={me}
                    dictionary={dictionary.data}
                  />
                </>
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "review"}>
            <div className="stack x7-panel" hidden={tab !== "review"}>
              {(tab === "review" || visited.has("review")) && (
                <ReviewPanel
                  key={month}
                  month={month}
                  me={me}
                  dictionary={dictionary.data}
                />
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "recurring"}>
            <div className="stack x7-panel" hidden={tab !== "recurring"}>
              {(tab === "recurring" || visited.has("recurring")) && (
                <RecurringPanel me={me} dictionary={dictionary.data} />
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "rules"}>
            <div className="stack x7-panel" hidden={tab !== "rules"}>
              {(tab === "rules" || visited.has("rules")) && (
                <Rules me={me} dictionary={dictionary.data} />
              )}
            </div>
          </ScreenActive.Provider>
          <ScreenActive.Provider value={active && tab === "imports"}>
            <div className="stack x7-panel" hidden={tab !== "imports"}>
              {(tab === "imports" || visited.has("imports")) && (
                <>
                  <Imports me={me} dictionary={dictionary.data} />
                  <Sources />
                </>
              )}
            </div>
          </ScreenActive.Provider>
        </>
      )}
    </>
      </ScreenBlock>
    </ScreenLayout>
  );
}
const Journal = memo(function Journal({
  month,
  me,
  dictionary,
}: {
  month: string;
  me: Me;
  dictionary: Dictionary;
}) {
  const [direction, setDirection] = useScreenState<"in" | "out" | "">(
    "direction",
    "out",
  );
  const [pnlSource, setPnlSource] = useScreenState(
    "pnl",
    (params) => params.get("pnl") || "",
  );
  const [category, setCategory] = useScreenState(
    "category",
    (params) => params.get("category") || "all",
  );
  const [search, setSearch] = useScreenState("search", "");
  const [checked, setChecked] = useState<Expense[]>([]);
  const [bulkCategory, setBulkCategory] = useState("");
  const [bulkOpen, setBulkOpen] = useState(false);
  const client = useQueryClient(),
    changed = useRef<{ before: Expense; after: Expense }[]>([]),
    anchor = useRef<string | undefined>(undefined),
    shift = useRef(false);
  const [review, setReview] = useState("all");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Expense | null>(null);
  const linkedId = new URLSearchParams(location.search).get("expense");
  const linked = useQuery({
    queryKey: [...financeKey, "linked-expense", linkedId],
    enabled: !!linkedId,
    queryFn: () =>
      result(
        api.GET("/v3/interaction/expenses/{identity}", {
          params: { path: { identity: linkedId! } },
        }),
      ),
  });
  useEffect(() => {
    if (linked.data) setSelected(linked.data);
  }, [linked.data]);
  const query = useQuery({
    queryKey: [
      ...financeKey,
      "expenses",
      pnlSource,
      direction,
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
              pnl_code: pnlSource,
              direction,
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
  const marketingIds = [...new Set([...(query.data?.items ?? []).map(row => row.id), ...(selected ? [selected.id] : [])])];
  const marketing = useQuery({
    queryKey: [...marketingKey, "journal", marketingIds],
    enabled: me.permissions.includes("marketing.read") && marketingIds.length > 0,
    queryFn: async () => {
      const keys = await Promise.all([marketingIds.slice(0, 50), marketingIds.slice(50)]
        .filter(ids => ids.length)
        .map(ids => result(api.GET("/v3/marketing/expenses/associations", { params: { query: { ids: ids.join(",") } } }))));
      return Object.assign({}, ...keys) as typeof keys[number];
    },
  });
  const marketingLinks = (id: string) => (marketing.data?.[id] ?? []).map(placement => (
    <a key={placement.id} className="text-link" href={placementHref(placement.id)}>{marketingCopy.place(placement.title)}</a>
  ));
  const selectionScope = JSON.stringify({
    month,
    category,
    review,
    search,
    direction,
    pnlSource,
  });
  const currentScope = useRef(selectionScope);
  currentScope.current = selectionScope;
  const selectAll = useMutation({
    mutationFn: async () => {
      const scope = selectionScope,
        items: Expense[] = [];
      let offset = 0,
        more = false;
      do {
        const page = await result(
          api.GET("/v3/expenses", {
            params: {
              query: {
                period: month,
                pnl_code: pnlSource,
                direction,
                category: category === "all" ? undefined : category,
                review: review === "all" ? undefined : review === "yes",
                q: search,
                offset,
                limit: 100,
              },
            },
          }),
        );
        items.push(...page.items);
        more = page.has_more;
        offset += page.items.length;
        if (items.length > 10_000 || (more && !page.items.length))
          throw new Error(p24.tooMany);
      } while (more);
      return { scope, items };
    },
    onSuccess: ({ scope, items }) => {
      if (scope === currentScope.current) setChecked(items);
    },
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
      {/* F21: journal filters and actions are framed as a card (block rules §9). */}
      <div className="card x7-journal-tools">
      <Toolbar>
        <SavedViews me={me} registry="expenses" tableIds={["finance.expenses.1"]}
          state={{ direction, pnlSource, category, search, review }}
          defaults={{
            direction: "out",
            pnlSource: "",
            category: "all",
            search: "",
            review: "all",
          }}
          onChange={(state) => {
            setDirection((state.direction ?? "out") as typeof direction);
            setPnlSource(String(state.pnlSource ?? ""));
            setCategory(String(state.category ?? "all"));
            setSearch(String(state.search ?? ""));
            setReview(String(state.review ?? "all"));
            setOffset(0);
            setChecked([]);
          }}
        />

        {pnlSource && (
          <Button
            onClick={() => {
              setPnlSource("");
              setChecked([]);
              setOffset(0);
            }}
          >
            {x7.pnl} · {x7.clear}
          </Button>
        )}
        <Select
          label={f.direction}
          value={direction}
          options={[...f2.directions]}
          onChange={(v) => {
            setDirection(v as typeof direction);
            setOffset(0);
            setChecked([]);
          }}
        />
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
          <>
            <ExpenseCreate month={month} dictionary={dictionary} />
            <Button
              disabled={selectAll.isPending}
              onClick={() => selectAll.mutate()}
            >
              {p24.all}
            </Button>
          </>
        )}
        <ExportButton
          body={{
            kind: "expenses",
            pnl_code: pnlSource,
            direction,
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
      </div>
      <Failure error={selectAll.error} />
      {me.permissions.includes("finance.write") && checked.length > 0 && (
        <BulkBar count={checked.length} clear={() => setChecked([])}>
          <ExpenseRule items={checked} dictionary={dictionary} />
          <Button
            onClick={() => {
              changed.current = [];
              setBulkOpen(true);
            }}
          >
            {t.bulk}
          </Button>
        </BulkBar>
      )}
      <BulkConfirm
        open={bulkOpen}
        close={() => setBulkOpen(false)}
        label={t.bulk}
        items={checked}
        fields={
          <Select
            label={f.category}
            value={bulkCategory}
            onChange={setBulkCategory}
            options={dictionary.categories.map((c) => ({
              value: c.code,
              label: c.name,
            }))}
          />
        }
        run={async (row) => {
          const category = dictionary.categories.find(
            (c) => c.code === bulkCategory,
          );
          if (!category) throw new Error(p24.choose);
          const after = await result(
            api.PATCH("/v3/expenses/{identity}", {
              params: { path: { identity: row.id } },
              body: {
                version: row.version,
                category_code: category.code,
                kind: category.kind,
              },
            }),
          );
          changed.current.push({ before: row, after });
        }}
        done={async (outcome) => {
          const changes = [...changed.current];
          setChecked((old) =>
            old.filter((row) =>
              outcome.failed.some((item) => item.id === row.id),
            ),
          );
          if (changes.length)
            undoToast(async () => {
              let failed = false;
              for (const { before, after } of changes) {
                try {
                  await result(
                    api.PATCH("/v3/expenses/{identity}", {
                      params: { path: { identity: before.id } },
                      body: {
                        version: after.version,
                        category_code: before.category_code,
                        kind: before.kind as components["schemas"]["ExpensePatch"]["kind"],
                      },
                    }),
                  );
                } catch {
                  failed = true;
                }
              }
              await client.invalidateQueries({ queryKey: financeKey });
              if (failed) throw new Error(p24.undoFailed);
            });
          await client.invalidateQueries({ queryKey: financeKey });
        }}
      />
      <State query={query} />
      {linked.error && <Failure error={linked.error} />}
      {query.data && (
        <Card title={`${f.expensesTabs.journal} · ${monthLabel(month)}`}>
          {query.data.items.length ? (
            <Table tableId="finance.expenses.1"
              defaultVisible={[0, 1, 3, 4, 7, 8, 11]}
              caption={f.expensesTabs.journal}
              headings={[
                t.select,
                f.date,
                f.period,
                f.counterparty,
                f.category,
                f.direction,
                f2.purpose,
                f.amount,
                f.comment,
                f.status,
                f.history,
                p24.actions,
              ]}
            >
              {query.data.items.map((row) => (
                <ContextTableRow
                  key={row.id}
                  label={row.counterparty || row.category}
                  actions={objectActions({
                    open: () => setSelected(row),
                    preview: () => setSelected(row),
                    edit: me.permissions.includes("finance.write")
                      ? () => setSelected(row)
                      : undefined,
                    code: row.id,
                    href: `/finance?tab=expenses&expense=${encodeURIComponent(row.id)}`,
                    task: me.permissions.includes("tasks.write")
                      ? () =>
                          requestObjectTask({
                            title: row.counterparty || row.category,
                            href: `/finance?tab=expenses&expense=${encodeURIComponent(row.id)}`,
                          })
                      : undefined,
                  })}
                >
                  <td>
                    {me.permissions.includes("finance.write") && (
                      <span
                        onClickCapture={(e) => {
                          shift.current = e.shiftKey;
                        }}
                      >
                        <Checkbox
                          label={`${t.select}: ${row.counterparty || row.category}`}
                          checked={checked.some((r) => r.id === row.id)}
                          onChange={(v) => {
                            const ids = rangeSelection(
                              query.data!.items.map((r) => r.id),
                              checked.map((r) => r.id),
                              row.id,
                              v,
                              anchor.current,
                              shift.current,
                            );
                            anchor.current = row.id;
                            setChecked(
                              ids
                                .map(
                                  (id) =>
                                    query.data!.items.find(
                                      (r) => r.id === id,
                                    ) ?? checked.find((r) => r.id === id),
                                )
                                .filter((r): r is Expense => !!r),
                            );
                          }}
                        />
                      </span>
                    )}
                  </td>
                  <td>{date(row.paid_on)}</td>
                  <td>{monthLabel(row.period.slice(0, 7))}</td>
                  <td>{row.counterparty || f.unknown}</td>
                  <td>
                    <ExpenseInline
                      row={row}
                      field="category_code"
                      dictionary={dictionary}
                      disabled={!me.permissions.includes("finance.write")}
                    />
                  </td>
                  <td>{f.directions[row.direction as "in" | "out"]}</td>
                  <td>
                    {t.kinds[row.kind as keyof typeof t.kinds] || row.kind}
                  </td>
                  <td className="numeric">
                    <ExpenseInline
                      row={row}
                      field="amount"
                      dictionary={dictionary}
                      disabled={!me.permissions.includes("finance.write")}
                    />
                  </td>
                  <td>
                    <ExpenseInline
                      row={row}
                      field="note"
                      dictionary={dictionary}
                      disabled={!me.permissions.includes("finance.write")}
                    />
                  </td>
                  <td>
                    <Badge tone={row.review ? "warning" : "success"}>
                      {row.review ? f.needsReview : f.checked}
                    </Badge>
                  </td>
                  <td>
                    <Button
                      onClick={() => setSelected(row)}
                      aria-label={`${me.permissions.includes("finance.write") ? f.edit : f.history}: ${row.counterparty || row.category}`}
                    >
                      {me.permissions.includes("finance.write")
                        ? f.edit
                        : f.history}
                    </Button>
                    <div className="m19-journal-links">{marketingLinks(row.id)}</div>
                  </td>
                </ContextTableRow>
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
          {!!query.data.hidden_count && (
            <p role="status">{f2.hidden(query.data.hidden_count)}</p>
          )}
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
            <CustomFields entity="expense" objectId={selected.id}
              canWrite={me.permissions.includes("finance.write")}
            />
            <ExpenseDestinations row={selected} />
            <div className="m19-journal-links">{marketingLinks(selected.id)}</div>
            {me.permissions.includes("finance.write") &&
              selected.direction === "out" && (
                <RecurringCreate expense={selected} dictionary={dictionary} />
              )}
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
});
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
          <Table tableId="finance.expenses.2"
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
            <FormSection>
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
                  options={Object.entries(f.directions).map(
                    ([value, label]) => ({
                      value,
                      label,
                    }),
                  )}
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
            </FormSection>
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
            <Table tableId="finance.expenses.3" caption={f.sheets} headings={[f.name, f.date, f.loads]}
            >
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
                  <Table tableId="finance.expenses.4" caption={f.loads} headings={[f.source, f.result]}
                  >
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
