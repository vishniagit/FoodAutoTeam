import { a9 } from "../../i18n/a9";
import ExpenseAI from "./ExpenseAI";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import type { components } from "../../api/schema";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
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
import { f } from "./copy";
import { x7 as t } from "./x7-copy";
import { confident, type Suggested } from "./x7-model";
import ExpenseRule from "./ExpenseRule";
import ExpenseSourceErrors from "./ExpenseSourceErrors";
export default function ExpenseReview({
  month,
  me,
  dictionary,
}: {
  month: string;
  me: Me;
  dictionary: components["schemas"]["FinanceDictionary"];
}) {
  const [checked, setChecked] = useState<string[]>([]),
    [category, setCategory] = useState("");
  const [accepting, setAccepting] =
    useState<components["schemas"]["AcceptSuggestions"]>();
  const [search, setSearch] = useState("");
  const canWrite = me.permissions.includes("finance.write");
  const query = useQuery({
    queryKey: [...financeKey, "suggestions", month],
    queryFn: async () => {
      const items: Suggested[] = [];
      let offset = 0;
      for (;;) {
        const page = await result(
          api.GET("/v3/expenses/suggestions", {
            params: { query: { period: month, offset, limit: 100 } },
          }),
        );
        items.push(...page.items);
        if (!page.has_more) break;
        offset += page.items.length;
        if (offset >= 5000) throw new Error(t.more);
      }
      return items;
    },
  });
  const preview = useMutation({
    mutationFn: (body: components["schemas"]["AcceptSuggestions"]) =>
      result(api.POST("/v3/expenses/suggestions/preview", { body })),
    onSuccess: (_data, body) => setAccepting(body),
  });
  const accept = useWrite(
    () =>
      result(
        api.POST("/v3/expenses/suggestions/accept", {
          body: {
            ...accepting!,
            preview_hash: String(preview.data!.preview_hash),
          },
        }),
      ),
    () => {
      setAccepting(undefined);
      setChecked([]);
      preview.reset();
    },
  );
  const visible = (query.data || []).filter((r) =>
    `${r.expense.counterparty} ${r.expense.note}`
      .toLocaleLowerCase("ru")
      .includes(search.toLocaleLowerCase("ru")),
  );
  const selected = visible
    .filter((r) => checked.includes(r.expense.id))
    .map((r) => r.expense);
  const bulk = useWrite(
    () =>
      result(
        api.POST("/v3/expenses/bulk-category", {
          body: {
            items: selected.map((r) => ({ id: r.id, version: r.version })),
            category_code: category,
          },
        }),
      ),
    () => setChecked([]),
  );
  function prepare(items: Suggested[], minimum_confidence = 0.9) {
    preview.mutate({
      items: items.map((r) => ({
        id: r.expense.id,
        version: r.expense.version,
      })),
      minimum_confidence,
    });
  }
  const sure = confident(visible);
  const aiSure = visible.filter(r => r.suggestion?.source === "ai" && r.suggestion.confidence >= 0.85);
  return (
    <>
      <State query={query} />
      <Card title={t.tabs.review} className="p6-expense-review">
        {canWrite && <ExpenseAI key={month} month={month} me={me} ready={() => void query.refetch()} />}
        <Input
          label={t.reviewSearch}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setChecked([]);
          }}
        />
        {canWrite && (
          <Toolbar>
            <Button
              variant="primary"
              disabled={!sure.length || preview.isPending}
              onClick={() => prepare(sure)}
            >
              {t.acceptAll} · {sure.length}
            </Button>
            <Button disabled={!aiSure.length || preview.isPending} onClick={() => prepare(aiSure, 0.85)}>{a9.acceptAI} ({aiSure.length})</Button>
            <Select
              label={f.category}
              value={category}
              onChange={setCategory}
              options={dictionary.categories
                .filter((c) => c.direction !== "in")
                .map((c) => ({ value: c.code, label: c.name }))}
            />
            <Button
              disabled={
                !category ||
                !selected.length ||
                selected.length > 100 ||
                bulk.isPending
              }
              onClick={() => bulk.mutate(undefined)}
            >
              {t.bulk} · {selected.length}
            </Button>
            <ExpenseRule items={selected} dictionary={dictionary} />
          </Toolbar>
        )}
        <Failure error={preview.error || accept.error || bulk.error} />
        {visible.length ? (
          <Table tableId="finance.expense-review.1"
            caption={t.tabs.review}
            headings={[
              t.selected,
              f.date,
              f.counterparty,
              f.comment,
              f.amount,
              t.suggestion,
              f.edit,
            ]}
          >
            {visible.map((item) => (
              <tr key={item.expense.id}>
                <td>
                  {canWrite && (
                    <Checkbox
                      label={`${t.selected}: ${item.expense.counterparty || item.expense.id}`}
                      checked={checked.includes(item.expense.id)}
                      onChange={(v) =>
                        setChecked((old) =>
                          v
                            ? [...old, item.expense.id]
                            : old.filter((id) => id !== item.expense.id),
                        )
                      }
                    />
                  )}
                </td>
                <td>{date(item.expense.paid_on)}</td>
                <td>{item.expense.counterparty || f.unknown}</td>
                <td>{item.expense.note || f.unknown}</td>
                <td className="numeric">
                  <Value value={item.expense.amount} />
                </td>
                <td>
                  {item.suggestion ? (
                    <span className="x7-suggestion">
                      {item.suggestion.source === "ai" && <Badge tone="info">{a9.ai} · {item.suggestion.confidence >= 0.85 ? a9.high : item.suggestion.confidence >= 0.7 ? a9.medium : a9.low}</Badge>}
                      <Badge
                        tone={
                          item.suggestion.confidence >= 0.9
                            ? "success"
                            : "warning"
                        }
                      >
                        {dictionary.categories.find(
                          (c) => c.code === item.suggestion!.category_code,
                        )?.name || f.unknown}{" "}
                        · {Math.round(item.suggestion.confidence * 100)}%
                      </Badge>
                      <span className="small">
                        {t.sources[item.suggestion.source]} ·{" "}
                        {item.suggestion.explanation}
                      </span>
                    </span>
                  ) : (
                    <span className="muted">{t.none}</span>
                  )}
                </td>
                <td>
                  {canWrite && item.suggestion && (
                    <Button
                      disabled={preview.isPending}
                      onClick={() => prepare([item], 0)}
                    >
                      {t.accept}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          !query.isPending && <NoData reason={t.noReview} />
        )}
      </Card>
      <ExpenseSourceErrors me={me} dictionary={dictionary} />
      <Dialog
        open={!!accepting}
        onOpenChange={(v) => {
          if (!v && !accept.isPending) setAccepting(undefined);
        }}
        title={t.acceptAll}
        description={t.preview}
      >
        <p>
          {t.selected}: {String(preview.data?.count)} ·{" "}
          <Value value={preview.data?.amount} />
        </p>
        <Failure error={accept.error} />
        <Button
          variant="primary"
          disabled={accept.isPending}
          onClick={() => accept.mutate(undefined)}
        >
          {t.confirm}
        </Button>
      </Dialog>
    </>
  );
}
