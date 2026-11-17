import { Input, Select, Switch } from "../../ui/primitives";
import type { Field } from "./data";
import { k10 as t } from "./copy";

export function FieldValueInput({
  field,
  value,
  change,
  disabled,
  label = t.value,
}: {
  field: Field;
  value: string | boolean | null | undefined;
  change: (value: string | boolean | null) => void;
  disabled?: boolean;
  label?: string;
}) {
  if (field.type === "bool")
    return (
      <Switch
        label={label}
        checked={value === true}
        onChange={change}
        disabled={disabled}
      />
    );
  if (field.type === "select")
    return (
      <Select
        label={label}
        value={typeof value === "string" && value ? value : "__empty__"}
        disabled={disabled}
        onChange={(v) => change(v === "__empty__" ? null : v)}
        options={[
          { value: "__empty__", label: t.noValue },
          ...(field.options ?? []).map((v) => ({ value: v, label: v })),
        ]}
      />
    );
  return (
    <Input
      label={label}
      value={typeof value === "string" ? value : ""}
      disabled={disabled}
      type={
        field.type === "date" ? "date" : field.type === "url" ? "url" : "text"
      }
      inputMode={field.type === "number" ? "decimal" : undefined}
      maxLength={2000}
      onChange={(e) => change(e.target.value || null)}
    />
  );
}
