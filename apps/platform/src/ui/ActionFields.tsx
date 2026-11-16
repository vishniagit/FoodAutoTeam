import { money, formatPct } from "../lib/format";
import { readable } from "../i18n/readable";
import { system } from "../i18n/system";
export type Attribute = { id: string; name: string; values: { id: string; value: string }[] };
const record = (value: unknown): Record<string, unknown> => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
export function actionFields(value: unknown, attributes: Attribute[] = []): [string, string][] {
  const root = record(value), card = record(root.card ?? root.offer ?? value);
  const fields: [string, string][] = [];
  for (const [key, label] of Object.entries(system.actionFields)) {
    const entry = card[key] ?? root[key];
    if (entry == null) continue;
    if (["photos", "media", "images"].includes(key) && Array.isArray(entry)) fields.push([label, String(entry.length)]);
    else if (typeof entry === "string" || typeof entry === "number") fields.push([label, key === "price" && Number.isFinite(Number(entry)) ? money(Number(entry)) : key === "discount" && Number.isFinite(Number(entry)) ? formatPct(Number(entry)) : readable(String(entry), system.dictionaryValue)]);
  }
  const raw = card.characteristics ?? card.attributes ?? card.parameterValues;
  if (Array.isArray(raw)) for (const value of raw) {
    const attribute = record(value), key = String(attribute.id ?? attribute.parameterId ?? "");
    const definition = attributes.find(item => item.id === key);
    const content = attribute.values ?? attribute.value ?? attribute.valueId;
    const text = (entry: unknown): string => {
      if (Array.isArray(entry)) return entry.map(text).join(", ");
      if (entry && typeof entry === "object") { const item = record(entry); return text(item.value ?? item.dictionary_value_id ?? item.valueId); }
      return definition?.values.find(value => value.id === String(entry))?.value ?? readable(String(entry ?? "—"), system.dictionaryValue);
    };
    fields.push([definition?.name ?? (typeof attribute.name === "string" ? readable(attribute.name, system.attribute) : system.attribute), text(content)]);
  }
  return fields;
}
export function ActionFields({value, attributes}: {value: unknown; attributes?: Attribute[]}) {
  const fields = actionFields(value, attributes);
  return fields.length ? <dl className="action-fields">{fields.map(([label, text], index) => <div key={`${label}:${index}`}><dt>{label}</dt><dd>{text}</dd></div>)}</dl> : <p className="muted">{system.noActionFields}</p>;
}
