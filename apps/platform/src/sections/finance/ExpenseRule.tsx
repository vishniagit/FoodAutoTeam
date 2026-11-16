import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import type { components } from "../../api/schema";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Failure, Value, useWrite } from "./shared";
import { f } from "./copy";
import { x7 as t } from "./x7-copy";
export default function ExpenseRule({
  items,
  dictionary,
}: {
  items: components["schemas"]["Expense"][];
  dictionary: components["schemas"]["FinanceDictionary"];
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        disabled={!items.length || items.length > 100}
        onClick={() => setOpen(true)}
      >
        {t.rule}
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.rule}
        description={t.ruleHint}
      >
        {open && (
          <RuleForm
            items={items}
            dictionary={dictionary}
            done={() => setOpen(false)}
          />
        )}
      </Dialog>
    </>
  );
}
function RuleForm({
  items,
  dictionary,
  done,
}: {
  items: components["schemas"]["Expense"][];
  dictionary: components["schemas"]["FinanceDictionary"];
  done: () => void;
}) {
  const [condition, setCondition] =
    useState<components["schemas"]["SelectedRule"]["condition"]>(
      "counterparty",
    );
  const [value, setValue] = useState(items[0]?.counterparty || ""),
    [category, setCategory] = useState(items[0]?.category_code || "");
  const body = {
    items: items.map((r) => ({ id: r.id, version: r.version })),
    condition,
    value,
    category_code: category,
  };
  const preview = useMutation({
    mutationFn: () => result(api.POST("/v3/expenses/rules/preview", { body })),
  });
  const save = useWrite(
    () =>
      result(
        api.POST("/v3/expenses/rules", {
          body: { ...body, preview_hash: String(preview.data!.preview_hash) },
        }),
      ),
    done,
  );
  return (
    <div className="stack">
      <Select
        label={t.condition}
        value={condition}
        onChange={(v) => {
          setCondition(v as typeof condition);
          setValue(
            v === "counterparty"
              ? items[0].counterparty
              : v === "description"
                ? items[0].note
                : items[0].account,
          );
          preview.reset();
        }}
        options={Object.entries(t.conditions).map(([value, label]) => ({
          value,
          label,
        }))}
      />
      <Input
        label={t.value}
        value={value}
        maxLength={280}
        onChange={(e) => {
          setValue(e.target.value);
          preview.reset();
        }}
      />
      <Select
        label={f.category}
        value={category}
        onChange={(v) => {
          setCategory(v);
          preview.reset();
        }}
        options={dictionary.categories
          .filter((c) => c.direction !== "in")
          .map((c) => ({ value: c.code, label: c.name }))}
      />
      <Button
        disabled={!category || !value || preview.isPending || save.isPending}
        onClick={() => preview.mutate()}
      >
        {t.preview}
      </Button>
      {preview.data && (
        <>
          <p>
            {t.affected}: {String(preview.data.count)} · {t.additional}:{" "}
            {String(preview.data.additional_count)} ·{" "}
            <Value value={preview.data.amount} />
          </p>
          <Button
            variant="primary"
            disabled={save.isPending}
            onClick={() => save.mutate(undefined)}
          >
            {t.confirm}
          </Button>
        </>
      )}
      <Failure error={preview.error || save.error} />
    </div>
  );
}
