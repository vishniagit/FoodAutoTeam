import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import type { components } from "../../api/schema";
import { InlineEdit } from "../../ui/InlineEdit";
import { undoToast } from "../../ui/UndoToast";
import { exactAmount, type Expense } from "./model";
import { financeKey, Value } from "./shared";
import { f } from "./copy";
import { p24 } from "../../i18n/p24";
export function ExpenseInline({
  row,
  field,
  dictionary,
  disabled,
}: {
  row: Expense;
  field: "amount" | "category_code" | "note";
  dictionary: components["schemas"]["FinanceDictionary"];
  disabled: boolean;
}) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: financeKey });
  const categories = dictionary.categories.filter(
    (c) =>
      c.direction === "both" ||
      c.direction === row.direction ||
      (row.direction === "in" &&
        ["opex", "salary", "financial_expense", "tax", "cogs_payment"].includes(
          c.kind,
        )),
  );
  return (
    <InlineEdit
      label={`${field === "amount" ? f.amount : field === "note" ? f.comment : f.category}: ${row.counterparty || row.id}`}
      value={String(row[field] ?? "")}
      disabled={disabled}
      options={
        field === "category_code"
          ? categories.map((c) => ({ value: c.code, label: c.name }))
          : undefined
      }
      required={field !== "note"}
      type={field === "amount" ? "number" : "text"}
      refresh={refresh}
      save={async (value) => {
        const category = categories.find((c) => c.code === value);
        const amount = field === "amount" ? exactAmount(value) : undefined;
        if (field === "amount" && (!amount || Number(amount) <= 0))
          throw new Error(p24.failed);
        const after = await result(
          api.PATCH("/v3/expenses/{identity}", {
            params: { path: { identity: row.id } },
            body: {
              version: row.version,
              ...(field === "category_code"
                ? { category_code: value, kind: category?.kind }
                : field === "amount"
                  ? { amount: amount! }
                  : { note: value }),
            },
          }),
        );
        if (field === "category_code")
          undoToast(async () => {
            try {
              await result(
                api.PATCH("/v3/expenses/{identity}", {
                  params: { path: { identity: row.id } },
                  body: {
                    version: after.version,
                    category_code: row.category_code,
                    kind: row.kind as components["schemas"]["ExpensePatch"]["kind"],
                  },
                }),
              );
            } finally {
              await refresh();
            }
          });
        await refresh();
      }}
    >
      {field === "amount" ? (
        <Value value={row.amount} />
      ) : field === "category_code" ? (
        row.category || f.unknown
      ) : (
        row.note || f.unknown
      )}
    </InlineEdit>
  );
}
