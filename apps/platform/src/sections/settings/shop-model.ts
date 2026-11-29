import type { components } from "../../api/schema";

export type ShopProduct = components["schemas"]["ShopSettingsProduct"];
export type ShopBatch = components["schemas"]["ShopSettingsBatch"];
export type VerificationFormat = NonNullable<
  components["schemas"]["SiteSettingsVerify"]["format"]
>;

export const priceSources: Record<string, string> = {
  sku: "Цена из каталога товаров",
  wb: "Цена продавца на Wildberries",
  ozon: "Цена продавца на Ozon",
  ym: "Цена продавца на Яндекс Маркете",
  none: "Без цены",
};

export const feedFormats = {
  "catalog.yml": "Каталог YML",
  "catalog.csv": "Каталог CSV",
  "stock.csv": "Остатки CSV",
} as const;

export function feedAddress(
  base: string,
  format: keyof typeof feedFormats,
  key: string,
) {
  const url = new URL(`/public/v1/feeds/${format}`, base);
  url.searchParams.set("key", key);
  return url.href;
}

export function shopCurl(base: string, key: string, stock = false) {
  const route = stock ? "stock/fulfillment" : "nomenclature";
  return `curl -H 'X-Api-Key: ${key}' '${base}/public/v1/${route}?limit=20'`;
}

export const shopFilters = {
  stock: "Только с остатком",
  barcode: "Нет штрихкода",
  photo: "Нет фото",
  excluded: "Исключены",
};

export function filterShop(
  products: ShopProduct[],
  query: string,
  filters: ReadonlySet<keyof typeof shopFilters>,
) {
  const term = query.trim().toLocaleLowerCase("ru");
  return products.filter(
    (item) =>
      (!term ||
        [item.name, item.code, item.barcode].some((value) =>
          value?.toLocaleLowerCase("ru").includes(term),
        )) &&
      (!filters.has("stock") || (item.fulfillment?.quantity ?? 0) > 0) &&
      (!filters.has("barcode") || !item.barcode) &&
      (!filters.has("photo") || !item.photo_url) &&
      (!filters.has("excluded") || item.excluded),
  );
}

export type ShopProfile = components["schemas"]["ShopProfile"];
export type ProfileOptions = components["schemas"]["SiteSettingsExportOptions"];
export type ProfileFormat = NonNullable<
  components["schemas"]["SiteSettingsExportPreview"]["format"]
>;

export function profileScopes(
  options: ProfileOptions,
  profile: ShopProfile,
): ClientShopScopes {
  const scopes = new Set(
    options.groups
      .filter(
        ({ id, scopes }) => profile.groups.includes(id) && scopes.length === 1,
      )
      .flatMap(({ scopes }) => scopes),
  );
  if (!scopes.has("nomenclature") && !scopes.has("fulfillment"))
    scopes.add("nomenclature");
  return [...scopes];
}

type ClientShopScopes =
  components["schemas"]["SiteSettingsClientInput"]["scopes"];

export function initialProfile(
  options: ProfileOptions,
  existing?: { profile: ShopProfile | null; scopes: ClientShopScopes },
): ShopProfile {
  if (existing?.profile) return existing.profile;
  return {
    include_components: false,
    csv_delimiter: ";",
    csv_headers: "ru",
    groups: existing
      ? options.groups
          .filter(({ scopes }) =>
            scopes.some((scope) => existing.scopes.includes(scope)),
          )
          .map(({ id }) => id)
      : (options.presets.find(({ id }) => id === "sku_stock")?.groups ?? [
          "ids",
        ]),
  };
}

export function profileFormats(
  scopes: ClientShopScopes,
  mode: "feed" | "server",
) {
  const formats: { value: ProfileFormat; label: string }[] = [];
  if (scopes.includes("nomenclature"))
    formats.push(
      mode === "feed"
        ? { value: "catalog.csv", label: "Каталог CSV" }
        : { value: "nomenclature", label: "Номенклатура JSON" },
    );
  if (scopes.includes("fulfillment"))
    formats.push(
      mode === "feed"
        ? { value: "stock.csv", label: "Остатки CSV" }
        : { value: "fulfillment", label: "Остатки JSON" },
    );
  return formats;
}

export function profilePreset(options: ProfileOptions, profile: ShopProfile) {
  return (
    options.presets.find(
      ({ groups }) =>
        groups.length === profile.groups.length &&
        groups.every((group) => profile.groups.includes(group)),
    )?.id ?? "custom"
  );
}

export const handoverNotice =
  "Передавайте инструкцию с ключом только разработчику магазина. Если ключ попал не туда — отзовите его и создайте новый";

export function fillHandover(text: string, key?: string) {
  if (!key || !/^st[fs]_[A-Za-z0-9]{40}$/.test(key)) return text;
  const filled = text.replaceAll(
    /<code data-shop-credential>[\s\S]*?<\/code>|<!-- shop-credential -->\n\n```[^\n]*\n[\s\S]*?\n```/g,
    (example) => example.replaceAll("ВАШ_КЛЮЧ", key),
  );
  return filled.replace(
    /Ключ выдан при создании\?\. Если он потерян, создайте новый ключ\?\./,
    handoverNotice + ".",
  );
}
