import type {
  CustomField,
  FieldValue,
  ObjectValues,
} from "./customization-api";
import { q9 } from "../i18n/q9";
export type CustomFilter = {
  key: string;
  op: "eq" | "empty" | "filled" | "range";
  value?: string;
  from?: string;
  to?: string;
};
export function matchesCustomFilters(
  values: ObjectValues,
  fields: CustomField[],
  filters: CustomFilter[],
) {
  return filters.every((filter) => {
    const field = fields.find((f) => f.key === filter.key);
    if (!field) return true;
    const value = values[filter.key]?.value,
      empty = value == null || value === "";
    if (filter.op === "empty") return empty;
    if (filter.op === "filled") return !empty;
    if (filter.op === "eq" && !filter.value) return true;
    if (empty) return false;
    if (filter.op === "eq")
      return field.type === "number"
        ? Number(value) === Number((filter.value ?? "").replace(",", "."))
        : String(value) === filter.value;
    const comparable = field.type === "number" ? Number(value) : String(value);
    const bound = (v: string) =>
      field.type === "number" ? Number(v.replace(",", ".")) : v;
    return (
      (!filter.from || comparable >= bound(filter.from)) &&
      (!filter.to || comparable <= bound(filter.to))
    );
  });
}
export function fieldText(field: CustomField, entry?: FieldValue) {
  const value = entry?.value;
  if (value == null || value === "") return q9.empty;
  if (field.type === "bool") return value ? q9.yes : q9.no;
  if (field.type === "number")
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 12 }).format(
      Number(value),
    );
  if (field.type === "date")
    return String(value).split("-").reverse().join(".");
  return String(value);
}
export function entityForTable(id: string) {
  return id === "products.registry"
    ? "product"
    : id === "finance.expenses.1"
      ? "expense"
      : id === "supply.procurement.suppliers"
        ? "supplier"
        : undefined;
}
export function objectId(row: unknown): string {
  return row && typeof row === "object" && "id" in row
    ? String(row.id).replace(/^\.\$/, "")
    : "";
}
