import type { components } from "../../api/schema";
export type Target = components["schemas"]["ImportTarget"]["key"];
export type Mapping = components["schemas"]["ImportColumn"];
export type Field = components["schemas"]["ImportField"];
export function complete(columns: Mapping[], fields: Field[], target?: Target) {
  const mapped = columns.flatMap((c) => (c.field ? [c.field] : []));
  return (
    new Set(mapped).size === mapped.length &&
    (target !== "procurement" ||
      (mapped.some((key) => key === "code" || key === "ean") &&
        mapped.some((key) =>
          ["supplier_id", "lead_days", "moq", "pack_units"].includes(key),
        ))) &&
    fields.every((f) => !f.required || mapped.includes(f.key))
  );
}
export function remaining(current: Mapping[], hints: Mapping[]) {
  const used = new Set(current.flatMap((c) => (c.field ? [c.field] : [])));
  return current.map((c) => {
    const hint = hints.find((h) => h.column === c.column);
    if (c.field || !hint?.field || used.has(hint.field)) return c;
    used.add(hint.field);
    return hint;
  });
}
export function headerKey(value: string) {
  return value
    .toLocaleLowerCase("ru")
    .replaceAll("ё", "е")
    .replace(/[^\p{L}\p{N}_]+/gu, " ")
    .trim();
}
