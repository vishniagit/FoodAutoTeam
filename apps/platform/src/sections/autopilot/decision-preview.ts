import { t as queueCopy } from "./copy";
import { delta } from "../../lib/format";
import { f3 as t, decisionLabels } from "./f3-copy";
import { actionFields, type Attribute } from "../../ui/ActionFields";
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
export function decisionAmounts(kind: string, preview: Record<string, unknown>) {
  const key = kind === "price" ? "price" : kind === "ads_cluster_bid" ? "bid" : undefined;
  if (!key) return;
  const amount = (side: unknown) => {
    const value = object(side)[key];
    return (typeof value === "number" || (typeof value === "string" && value.trim()))
      && Number.isFinite(Number(value)) ? Number(value) : null;
  };
  const before = amount(preview.before);
  const after = amount(preview.after);
  return {
    before: before === null ? null : display(before, "price"),
    after: after === null ? null : display(after, "price"),
    change: before && after !== null ? delta((after - before) / before * 100) : null,
  };
}

export function confirmLabel(items: readonly { kind: string }[]) {
  if (items.length && items.every(item => item.kind === "price")) return queueCopy.confirmPrices(items.length);
  if (items.length && items.every(item => item.kind === "ads_cluster_bid")) return queueCopy.confirmBids(items.length);
  return queueCopy.confirmSelection(items.length);
}

export function decisionDiff(
  before: unknown,
  after: unknown,
  prefix = "",
  attributes: Attribute[] = [],
): { label: string; before: string; after: string }[] {
  const a = object(before),
    b = object(after);
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((key) => {
    if (hidden.test(key) || JSON.stringify(a[key]) === JSON.stringify(b[key]))
      return [];
    if (["characteristics", "attributes", "parameterValues"].includes(key)) {
      const fields = (value: unknown) => new Map((Array.isArray(value) ? value : []).map((entry, index) => {
        const item = object(entry);
        return [String(item.id ?? item.parameterId ?? item.name ?? index), actionFields({[key]: [entry]}, attributes)[0]] as const;
      }));
      const before = fields(a[key]), after = fields(b[key]);
      return [...new Set([...before.keys(), ...after.keys()])].flatMap(id => {
        const previous = before.get(id), next = after.get(id);
        return previous?.[1] === next?.[1] ? [] : [{
          label: prefix + (next?.[0] ?? previous?.[0] ?? t.parameter),
          before: previous?.[1] ?? t.missing,
          after: next?.[1] ?? t.missing,
        }];
      });
    }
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
        attributes,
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
