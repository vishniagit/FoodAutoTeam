import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { Button, Card, Input, Select } from "../../ui/primitives";
import { f } from "./copy";
import { record, response, text, type Data } from "./model";
import { Failure, financeKey, NoData, State, Table, useWrite, Value } from "./shared";
import { type Dictionary, type Rule } from "./Expenses";

export function Rules({ me, dictionary }: { me: Me; dictionary: Dictionary }) {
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
