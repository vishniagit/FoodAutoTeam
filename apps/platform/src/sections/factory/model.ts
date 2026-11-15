import type { components } from "../../api/schema";
import { f } from "./copy";
export type Form = components["schemas"]["CardForm-Input"];
export type Product = components["schemas"]["FactoryProduct"];
export type Provider = Form["provider"];
export type Validation = components["schemas"]["Validation"];
export type Job = components["schemas"]["FactoryJob"];
export type Action = components["schemas"]["Action-Output"];
export type Category = components["schemas"]["CategoryDetail"];
export type Dirty = Record<string, boolean>;
export const providers: Provider[] = ["wb", "ozon", "ym"];
export const marketName = (p: string) =>
  f.markets.find((m) => m.value === p)?.label ?? p;
export const statusName = (s: string) =>
  f.statuses[s as keyof typeof f.statuses] ?? s;
export function initial(product: Product, provider: Provider): Form {
  const listing = product.listings.find((l) => l.provider === provider);
  return listing
    ? structuredClone(listing.form)
    : {
        provider,
        mode: "create",
        category_id: "",
        title: product.name,
        description: "",
        brand: product.brand,
        attributes: {},
        photos: product.photos.filter((p) => p.url.startsWith("https://")),
      };
}
export function mergeAI(
  current: Form,
  result: Record<string, unknown>,
  dirty: Dirty,
): Form {
  const next = structuredClone(current);
  for (const field of ["title", "description"] as const)
    if (!dirty[field] && typeof result[field] === "string")
      next[field] = result[field];
  if (result.attributes && typeof result.attributes === "object")
    for (const [key, value] of Object.entries(result.attributes))
      if (!dirty[`attributes.${key}`] && typeof value === "string")
        next.attributes = { ...next.attributes, [key]: value };
  return next;
}
export function move<T>(items: T[], from: number, to: number): T[] {
  if (from < 0 || from >= items.length || to < 0 || to >= items.length)
    return items;
  const next = [...items];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}
export function attributeText(
  category: Category | undefined,
  key: string,
  value: unknown,
) {
  const attribute = category?.attributes.find((a) => a.id === key);
  return (
    attribute?.values.find((v) => v.id === String(value))?.value ??
    String(value ?? "—")
  );
}
export function differences(
  before: Form | undefined,
  after: Form,
  category?: Category,
) {
  const rows = [
    [f.titleField, before?.title, after.title],
    [f.description, before?.description, after.description],
    [f.category, before?.category_id, after.category_id],
    [f.brand, before?.brand, after.brand],
    [f.price, before?.price, after.price],
    [f.length, before?.length_cm, after.length_cm],
    [f.width, before?.width_cm, after.width_cm],
    [f.height, before?.height_cm, after.height_cm],
    [f.weight, before?.weight_g, after.weight_g],
    [
      f.photos,
      before?.photos?.map((p) => p.url).join("\n"),
      after.photos?.map((p) => p.url).join("\n"),
    ],
    ...Object.entries(after.attributes ?? {}).map(([key, value]) => [
      category?.attributes.find((a) => a.id === key)?.name ??
        `${f.attributes} · ${key}`,
      before?.attributes?.[key] === undefined
        ? undefined
        : attributeText(category, key, before.attributes[key]),
      attributeText(category, key, value),
    ]),
  ];
  return rows
    .filter(([, a, b]) => a !== b)
    .map(([label, a, b]) => ({
      label: String(label),
      before: a == null || a === "" ? "—" : String(a),
      after: b == null || b === "" ? "—" : String(b),
    }));
}
export function restore(raw: string | null, product: Product) {
  const defaults = Object.fromEntries(
    providers.map((p) => [p, initial(product, p)]),
  ) as Record<Provider, Form>;
  try {
    const saved = JSON.parse(raw ?? "null") as {
      forms?: Record<Provider, Form>;
      dirty?: Record<Provider, Dirty>;
      selected?: Provider[];
    } | null;
    const forms = saved?.forms;
    if (
      !forms ||
      !providers.every(
        (p) =>
          forms[p]?.provider === p &&
          typeof forms[p].title === "string" &&
          Array.isArray(forms[p].photos) &&
          typeof forms[p].attributes === "object",
      )
    )
      return {
        forms: defaults,
        dirty: {} as Record<Provider, Dirty>,
        selected: providers,
      };
    return {
      forms,
      dirty: saved?.dirty ?? ({} as Record<Provider, Dirty>),
      selected:
        saved?.selected?.filter((p) => providers.includes(p)) ?? providers,
    };
  } catch {
    return {
      forms: defaults,
      dirty: {} as Record<Provider, Dirty>,
      selected: providers,
    };
  }
}
