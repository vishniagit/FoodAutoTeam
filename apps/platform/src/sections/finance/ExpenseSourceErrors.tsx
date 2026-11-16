import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import type { components } from "../../api/schema";
import { Button, Card, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Failure, State, Table, Value, financeKey, useWrite } from "./shared";
import { list, record, text, type Data } from "./model";
import { f } from "./copy";
import { x7 as t } from "./x7-copy";
export default function ExpenseSourceErrors({
  me,
  dictionary,
}: {
  me: Me;
  dictionary: components["schemas"]["FinanceDictionary"];
}) {
  const query = useQuery({
    queryKey: [...financeKey, "source-errors"],
    queryFn: () => result(api.GET("/v3/expenses/source-review")),
  });
  return (
    <>
      <State query={query} />
      {!!query.data?.items.length && (
        <Card title={t.sourceErrors}>
          <p className="small muted">{t.sourceHint}</p>
          <Table tableId="finance.expense-source-errors.1"
            caption={t.sourceErrors}
            headings={[f.source, f.comment, f.amount, f.edit]}
          >
            {list(query.data.items).map((item) => (
              <SourceRow
                key={`${item.run_id}:${record(item.row).id}`}
                item={item}
                dictionary={dictionary}
                writable={me.permissions.includes("finance.write")}
              />
            ))}
          </Table>
        </Card>
      )}
    </>
  );
}
function SourceRow({
  item,
  dictionary,
  writable,
}: {
  item: Data;
  dictionary: components["schemas"]["FinanceDictionary"];
  writable: boolean;
}) {
  const [category, setCategory] = useState(""),
    [paidOn, setPaidOn] = useState("");
  const row = record(item.row),
    after = record(row.after);
  const mutation = useWrite(
    (action: components["schemas"]["SourceResolution"]["action"]) =>
      result(
        api.POST("/v3/finance/source-runs/{identity}/resolve", {
          params: { path: { identity: text(item.run_id) } },
          body: {
            source_version: Number(item.source_version),
            preview_hash: text(item.preview_hash),
            row_id: text(row.id),
            action,
            category_code: category,
            paid_on: paidOn || undefined,
          },
        }),
      ),
  );
  return (
    <tr>
      <td>{text(item.source_name)}</td>
      <td>{text(item.explanation)}</td>
      <td className="numeric">
        <Value value={after.amount} />
      </td>
      <td>
        <div className="stack">
          {writable && (
            <>
              {["unknown_category", "category_direction_conflict"].includes(
                text(row.reason),
              ) && (
                <>
                  <Select
                    label={f.category}
                    value={category}
                    onChange={setCategory}
                    options={dictionary.categories.map((c) => ({
                      value: c.code,
                      label: c.name,
                    }))}
                  />
                  <Button
                    disabled={!category || mutation.isPending}
                    onClick={() => mutation.mutate("map")}
                  >
                    {t.map}
                  </Button>
                </>
              )}
              {!after.paid_on && row.target_type === "operation" && (
                <>
                  <PeriodPicker
                    mode="date"
                    label={f.date}
                    value={paidOn}
                    onChange={setPaidOn}
                  />
                  <Button
                    disabled={!paidOn || mutation.isPending}
                    onClick={() => mutation.mutate("date")}
                  >
                    {t.setDate}
                  </Button>
                </>
              )}
              <Button
                disabled={mutation.isPending}
                onClick={() => mutation.mutate("skip")}
              >
                {t.skip}
              </Button>
            </>
          )}
          <Button asChild>
            <a
              href={`/finance?tab=expenses&expenseTab=imports&run=${encodeURIComponent(text(item.run_id))}`}
            >
              {t.sourcePreview}
            </a>
          </Button>
          <Failure error={mutation.error} />
        </div>
      </td>
    </tr>
  );
}
