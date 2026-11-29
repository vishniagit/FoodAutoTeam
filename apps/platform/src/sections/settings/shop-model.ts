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

export function shopCurl(base: string, key: string) {
  return `curl -H 'X-Api-Key: ${key}' '${base}/public/v1/nomenclature?limit=20'`;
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
