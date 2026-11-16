import { Input, Select, Switch } from "../../ui/primitives";
import { a9 as t } from "../../i18n/a9";
import { columnTemplates, templateConfig } from "./templates";
import type { Column } from "./model";
export default function ColumnTemplates({
  config,
  columns,
  change,
}: {
  config: Record<string, unknown>;
  columns: Column[];
  change: (value: Record<string, unknown>) => void;
}) {
  const selected = String(config.template ?? "custom"),
    source = String(config.template_source ?? columns[0]?.key ?? "");
  const instruction = String(config.template_instruction ?? "");
  function apply(id: string, key = source, text = instruction) {
    const value = templateConfig(
      id,
      key,
      text,
      String(config.example ?? ""),
      config.auto_accept === true,
    );
    change(value ? { ...config, ...value } : { ...config, template: "custom" });
  }
  return (
    <>
      <Select
        label={t.columnTemplate}
        value={selected}
        onChange={(id) => apply(id)}
        options={[
          { value: "custom", label: t.custom },
          ...(columns.length
            ? columnTemplates.map((v) => ({ value: v.id, label: v.title }))
            : []),
        ]}
      />
      {!columns.length && <p className="small muted">{t.noSourceColumn}</p>}
      {selected !== "custom" && (
        <>
          <Select
            label={t.sourceColumn}
            value={source}
            onChange={(key) => apply(selected, key)}
            options={columns.map((c) => ({ value: c.key, label: c.title }))}
          />
          <Input
            required={["classify", "expense", "extract"].includes(selected)}
            label={t.instruction}
            value={instruction}
            maxLength={2000}
            onChange={(e) => apply(selected, source, e.target.value)}
          />
        </>
      )}
      <label className="field">
        <span>{t.examples}</span>
        <textarea
          aria-label={t.examples}
          rows={3}
          maxLength={2000}
          placeholder={t.examplesHint}
          value={String(config.example ?? "")}
          onChange={(e) => change({ ...config, example: e.target.value })}
        />
      </label>
      <Switch
        label={t.autoAccept}
        checked={config.auto_accept === true}
        onChange={(value) => change({ ...config, auto_accept: value })}
      />
      <p className="small muted">{t.autoHint}</p>
    </>
  );
}
