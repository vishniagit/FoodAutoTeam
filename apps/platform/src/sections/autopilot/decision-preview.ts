import { f3 as t, decisionLabels } from "./f3-copy";
const labels: Record<string, string> = decisionLabels;
const hidden =
  /^(id|nmID|chrtID|subjectID|vendorCode|offerId|offer_id|external_sku|product_id|type_id|description_category_id|marketCategoryId)$/;
const object = (v: unknown): Record<string, unknown> =>
  v && typeof v === "object" && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : {};
const uuid = /^[0-9a-f]{8}-[0-9a-f-]{27,}$/i;
export function decisionName(
  preview: Record<string, unknown>,
  subject: string,
) {
  const name = object(preview.product).name;
  return typeof name === "string"
    ? name
    : uuid.test(subject)
      ? t.productMissing
      : subject;
}
function display(value: unknown, field: string): string {
  if (value == null || value === "") return t.missing;
  if (typeof value === "boolean") return value ? t.yes : t.no;
  if (Array.isArray(value)) {
    if (["media", "pictures", "photos"].includes(field))
      return t.photoCount(value.length);
    return (
      value
        .map((v) =>
          typeof v === "object"
            ? Object.entries(object(v))
                .filter(([key]) => !hidden.test(key))
                .map(
                  ([key, val]) =>
                    `${labels[key] ?? t.parameter}: ${display(val, key)}`,
                )
                .join("; ")
            : display(v, field),
        )
        .join("; ") || t.missing
    );
  }
  if (typeof value === "object")
    return (
      Object.entries(object(value))
        .filter(([key]) => !hidden.test(key))
        .map(
          ([key, val]) => `${labels[key] ?? t.parameter}: ${display(val, key)}`,
        )
        .join("; ") || t.missing
    );
  if (uuid.test(String(value))) return t.missing;
  if (
    ["price", "action_price"].includes(field) &&
    Number.isFinite(Number(value))
  )
    return `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(Number(value))} ₽`;
  if (field === "discount") return `${value}%`;
  return String(value);
}
export function decisionDiff(
  before: unknown,
  after: unknown,
  prefix = "",
): { label: string; before: string; after: string }[] {
  const a = object(before),
    b = object(after);
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((key) => {
    if (hidden.test(key) || JSON.stringify(a[key]) === JSON.stringify(b[key]))
      return [];
    if (
      (a[key] && typeof a[key] === "object" && !Array.isArray(a[key])) ||
      (b[key] && typeof b[key] === "object" && !Array.isArray(b[key]))
    )
      return decisionDiff(
        a[key],
        b[key],
        key === "card" || key === "dimensions"
          ? prefix
          : `${prefix}${labels[key] ?? t.parameter} · `,
      );
    return [
      {
        label: `${prefix}${labels[key] ?? t.parameter}`,
        before: display(a[key], key),
        after: display(b[key], key),
      },
    ];
  });
}
