import { Checkbox, Input, Select, Switch, Textarea } from "../../ui/primitives";
import ColumnTemplates from "./ColumnTemplates";
import { t21 } from "./copy";
import { u22 } from "../../i18n/u22";
import type { Column } from "./model";

type Config = Record<string, unknown>;
type Field = { key: string; title: string; type?: string; choices?: string[] };

const list = (value: unknown) =>
  Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string")
    : [];

/** One field per line: «ключ | Название | тип | вариант1, вариант2». */
export function parseFields(text: string): Field[] {
  return text
    .split("\n")
    .map((line) => line.split("|").map((part) => part.trim()))
    .filter((parts) => parts[0])
    .map(([key, title, type, choices]) => ({
      key,
      title: title || key,
      type: type || "text",
      ...(type === "select" && choices
        ? {
            choices: choices
              .split(",")
              .map((c) => c.trim())
              .filter(Boolean),
          }
        : {}),
    }));
}
export function fieldsText(value: unknown): string {
  return (Array.isArray(value) ? (value as Field[]) : [])
    .map((f) =>
      [f.key, f.title, f.type ?? "text", (f.choices ?? []).join(", ")]
        .join(" | ")
        .replace(/ \| $/, ""),
    )
    .join("\n");
}

/** AI column v2: kind, inputs by column name, rules of the kind, auto-accept. */
export default function AIColumnFields({
  config,
  columns,
  options,
  setOptions,
  change,
}: {
  config: Config;
  columns: Column[];
  options: string;
  setOptions: (value: string) => void;
  change: (value: Config) => void;
}) {
  const kind = String(config.kind ?? "custom");
  const update = (name: string, value: unknown) =>
    change({ ...config, [name]: value });
  const inputs = list(config.inputs);
  const sources = columns.filter((c) => !c.config?.source_ai_column);
  return (
    <>
      <Select
        label={t21.kind}
        hint={`${t21.kindHints[kind as keyof typeof t21.kindHints]}. ${u22.tables.kindExamples[kind] ?? ""}`}
        value={kind}
        onChange={(value) =>
          change({
            ...config,
            kind: value === "custom" ? undefined : value,
            ...(value !== "custom" && !inputs.length && sources[0]
              ? { inputs: [sources[0].key] }
              : {}),
          })
        }
        options={Object.entries(t21.kinds).map(([value, label]) => ({
          value,
          label,
        }))}
      />
      <details className="u22-kinds">
        <summary>{u22.tables.kindsTitle}</summary>
        <dl>
          {Object.entries(t21.kinds).map(([value, label]) => (
            <div key={value}>
              <dt>{label}</dt>
              <dd>
                {t21.kindHints[value as keyof typeof t21.kindHints]}.{" "}
                <span className="muted">{u22.tables.kindExamples[value]}</span>
              </dd>
            </div>
          ))}
        </dl>
      </details>
      {kind === "custom" ? (
        <>
          <ColumnTemplates config={config} columns={sources} change={change} />
          <Textarea
            label={t21.prompt}
            hint="Опишите задачу для одной строки. Подставляйте данные по ключу колонки, например {sku}."
            value={String(config.prompt ?? "")}
            rows={4}
            required
            onChange={(e) => update("prompt", e.target.value)}
          />
          <Select
            label={t21.resultType}
            value={String(config.result_type ?? "text")}
            onChange={(v) => update("result_type", v)}
            options={Object.entries(t21.resultTypes).map(([value, label]) => ({
              value,
              label,
            }))}
          />
        </>
      ) : (
        <>
          <fieldset className="stack t21-inputs">
            <legend>{t21.inputs}</legend>
            {sources.map((c) => (
              <Checkbox
                key={c.key}
                showLabel
                label={c.title}
                checked={inputs.includes(c.key)}
                onChange={(on) =>
                  update(
                    "inputs",
                    on ? [...inputs, c.key] : inputs.filter((k) => k !== c.key),
                  )
                }
              />
            ))}
            {!sources.length && <p className="small muted">{t21.noInputs}</p>}
          </fieldset>
          <Textarea
            label={t21.instruction}
            hint={t21.instructionHint}
            rows={3}
            maxLength={2000}
            value={String(config.instruction ?? "")}
            onChange={(e) => update("instruction", e.target.value)}
          />
        </>
      )}
      {(["classify", "tags"].includes(kind) ||
        (kind === "custom" && config.result_type === "select")) && (
        <Textarea
          label={t21.choices}
          hint={t21.choicesHint}
          value={options}
          rows={4}
          required
          onChange={(e) => setOptions(e.target.value)}
        />
      )}
      {kind === "tags" && (
        <Input
          label={t21.maxTags}
          type="number"
          min={1}
          max={10}
          value={Number(config.max_tags ?? 3)}
          onChange={(e) => update("max_tags", Number(e.target.value))}
        />
      )}
      {kind === "extract" && (
        <Textarea
          label={t21.fields}
          hint={t21.fieldsHint}
          rows={4}
          required
          value={String(config.fields_text ?? fieldsText(config.fields))}
          onChange={(e) =>
            change({
              ...config,
              fields_text: e.target.value,
              fields: parseFields(e.target.value),
            })
          }
        />
      )}
      {["summarize", "generate"].includes(kind) && (
        <Input
          label={t21.maxLength}
          type="number"
          min={20}
          max={2000}
          value={Number(
            config.max_length ?? (kind === "summarize" ? 200 : 120),
          )}
          onChange={(e) => update("max_length", Number(e.target.value))}
        />
      )}
      {kind === "generate" && (
        <Select
          label={t21.style}
          value={String(config.style ?? "free")}
          onChange={(v) => update("style", v)}
          options={Object.entries(t21.styles).map(([value, label]) => ({
            value,
            label,
          }))}
        />
      )}
      <Textarea
        label={t21.examples}
        rows={2}
        maxLength={2000}
        placeholder={t21.examplesHint}
        value={String(config.example ?? "")}
        onChange={(e) => update("example", e.target.value)}
      />
      <Switch
        label={t21.learn}
        checked={config.learn_from_accepted === true}
        onChange={(value) => update("learn_from_accepted", value)}
      />
      <Select
        label={t21.autoAccept}
        hint={t21.autoAcceptHint}
        value={
          config.auto_accept === true
            ? "always"
            : config.auto_accept === false || config.auto_accept === undefined
              ? "never"
              : String(config.auto_accept)
        }
        onChange={(v) =>
          update(
            "auto_accept",
            v === "never" ? false : v === "always" ? true : v,
          )
        }
        options={Object.entries(t21.acceptModes).map(([value, label]) => ({
          value,
          label,
        }))}
      />
    </>
  );
}
