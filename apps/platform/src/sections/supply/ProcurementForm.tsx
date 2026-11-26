import { FieldHelp } from "../../help/FieldHelp";
import { Textarea } from "../../ui/primitives";
import { p20 } from "../../i18n/p20";
import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Button,
  FormSection,
  Checkbox,
  Input,
  Select,
  type Option,
} from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Failure } from "../../ui/Operations";
import type { Draft } from "./procurement-model";
import { supplyKey } from "./queries";
export type Field = {
  key: string;
  label: string;
  type?: "number" | "date" | "checkbox" | "textarea";
  options?: Option[];
  required?: boolean;
  min?: number;
  max?: number;
  step?: string;
  hint?: string;
  help?: string;
  maxLength?: number;
};
export function Fields({
  fields,
  value,
  set,
}: {
  fields: Field[];
  value: Draft;
  set: (value: Draft) => void;
}) {
  return (
    <>
      {fields.map((f) => {
        const v = value[f.key] ?? "",
          change = (next: string) => set({ ...value, [f.key]: next });
        if (f.options)
          return (
            <Select
              key={f.key}
              label={f.label}
              value={v}
              onChange={change}
              options={f.options}
            />
          );
        if (f.type === "date")
          return (
            <PeriodPicker
              key={f.key}
              mode="date"
              label={f.label}
              value={v}
              onChange={change}
              required={f.required ?? true}
            />
          );
        if (f.type === "checkbox")
          return (
            <Checkbox
              key={f.key}
              label={f.label}
              checked={v === "true"}
              onChange={(checked) => change(String(checked))}
            />
          );
        if (f.type === "textarea")
          return (
            <Textarea
              key={f.key}
              label={f.label}
              value={v}
              onChange={(e) => change(e.target.value)}
              required={f.required}
              maxLength={f.maxLength ?? 4000}
              rows={3}
            />
          );
        return (
          <Input
            key={f.key}
            label={f.label}
            type={f.type ?? "text"}
            value={v}
            onChange={(e) => change(e.target.value)}
            required={f.required ?? true}
            min={f.min}
            max={f.max}
            step={f.step ?? (f.type === "number" ? "1" : undefined)}
            hint={f.hint}
            labelAside={f.help ? <FieldHelp title={f.label} text={f.help} /> : undefined}
          />
        );
      })}
    </>
  );
}
export function ProcurementForm({
  fields,
  initial,
  submit,
  done,
  label = p20.copy001,
  validate,
  children,
  preview = false,
}: {
  fields: Field[];
  initial: Draft;
  submit: (value: Draft, key: string) => Promise<unknown>;
  done: () => void;
  label?: string;
  validate?: (value: Draft) => string;
  children?: ReactNode;
  preview?: boolean;
}) {
  const [value, setValue] = useState(initial),
    [key, setKey] = useState(() => crypto.randomUUID());
  const [confirming, setConfirming] = useState(false);
  const client = useQueryClient();
  const problem = validate?.(value);
  const mutation = useMutation({
    mutationFn: () => submit(value, key),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: supplyKey }),
        client.invalidateQueries({ queryKey: ["platform", "products"] }),
        client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
        client.invalidateQueries({ queryKey: ["platform", "finance"] }),
      ]);
      toast.success(p20.copy002);
      done();
    },
  });
  return (
    <form
      className="stack p20-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (mutation.isPending || problem) return;
        if (preview && !confirming) setConfirming(true);
        else mutation.mutate();
      }}
    >
      {confirming ? (
        <dl className="a16-params">
          {fields.filter((field) => value[field.key]).map((field) => (
            <div key={field.key}><dt>{field.label}</dt><dd>{field.options?.find((option) => option.value === value[field.key])?.label ?? value[field.key]}</dd></div>
          ))}
        </dl>
      ) : <fieldset disabled={mutation.isPending}>
        <FormSection>
          <Fields
            fields={fields}
            value={value}
            set={(next) => {
              setValue(next);
              setKey(crypto.randomUUID());
              mutation.reset();
            }}
          />
          {children}
        </FormSection>
      </fieldset>}
      {problem && (
        <p role="status" className="muted">
          {problem}
        </p>
      )}
      <Failure error={mutation.error} />
      <Button
        variant="primary"
        type="submit"
        disabled={mutation.isPending || !!problem}
      >
        {preview && !confirming ? p20.shipmentPreview : label}
      </Button>
      {confirming && <Button onClick={() => setConfirming(false)} disabled={mutation.isPending}>{p20.shipmentEdit}</Button>}
    </form>
  );
}
