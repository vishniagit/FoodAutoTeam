import { useState } from "react";
import { Input, Select, Textarea } from "../../ui/primitives";
import { matrixFormatCopy as t } from "./matrix-format-copy";

type Words = { export?: string; aliases?: string[] };
type Format = {
  sheets?: Record<string, string>;
  headers?: Record<string, Record<string, Words>>;
  statuses?: Record<string, Record<string, Words>>;
  selected_groups?: string[];
};

export default function MatrixFormat({ raw, label, disabled, change }: {
  raw: string;
  label: string;
  disabled: boolean;
  change: (value: string) => void;
}) {
  const [sheet, setSheet] = useState<keyof typeof t.headers>("main");
  const [field, setField] = useState("code");
  let format: Format;
  try { format = JSON.parse(raw) as Format; } catch { format = {}; }
  const headers: Record<string, string> = t.headers[sheet];
  const heading = headers[field] ? field : Object.keys(headers)[0];
  function save(next: Format) {
    change(JSON.stringify(next));
  }
  function words(section: "headers" | "statuses", key: string, patch: Words) {
    const sections = format[section] ?? {};
    const entries = sections[sheet] ?? {};
    const next = { ...entries[key], ...patch };
    save({ ...format, [section]: { ...sections, [sheet]: { ...entries, [key]: next } } });
  }
  function fields(section: "headers" | "statuses", key: string, name: string) {
    const entry = format[section]?.[sheet]?.[key];
    return <div className="calculation-matrix-words">
      <Input label={t.exportWord(name)} value={entry?.export ?? ""} disabled={disabled}
        onChange={event => words(section, key, { export: event.target.value || undefined })} />
      <Textarea key={`${sheet}/${section}/${key}/${entry ? "set" : "empty"}`} label={t.aliases(name)}
        defaultValue={entry?.aliases?.join("\n") ?? ""} rows={2} disabled={disabled}
        onBlur={event => {
          const aliases = event.currentTarget.value.split("\n").map(word => word.trim()).filter(Boolean);
          if (JSON.stringify(aliases) !== JSON.stringify(entry?.aliases ?? [])) words(section, key, { aliases });
        }} />
    </div>;
  }
  return <details className="calculation-help calculation-matrix">
    <summary>{label}</summary>
    <p>{t.instructions}</p>
    <Select label={t.sheet} value={sheet} options={Object.entries(t.sheets).map(([value, label]) => ({ value, label }))}
      onChange={value => setSheet(value as typeof sheet)} />
    <Input label={t.sheetName} value={format.sheets?.[sheet] ?? ""} disabled={disabled}
      placeholder={t.sheets[sheet]} onChange={event => {
        const sheets = { ...format.sheets };
        if (event.target.value) sheets[sheet] = event.target.value; else delete sheets[sheet];
        save({ ...format, sheets });
      }} />
    <Select label={t.column} value={heading} options={Object.entries(headers).map(([value, label]) => ({ value, label }))}
      onChange={setField} />
    {fields("headers", heading, headers[heading])}
    {sheet !== "offers" && <details>
      <summary>{t.statuses}</summary>
      {Object.entries(t.status).map(([code, name]) => <div key={code}>{fields("statuses", code, name)}</div>)}
    </details>}
    <details>
      <summary>{t.selected}</summary>
      <fieldset className="calculation-checks" disabled={disabled}>
        {Object.entries(t.groups).map(([value, label]) => <label key={value}>
          <input type="checkbox" checked={(format.selected_groups ?? []).includes(value)} onChange={event => {
            const selected = new Set(format.selected_groups);
            if (event.target.checked) selected.add(value); else selected.delete(value);
            save({ ...format, selected_groups: [...selected] });
          }} /> {label}
        </label>)}
      </fieldset>
    </details>
  </details>;
}
