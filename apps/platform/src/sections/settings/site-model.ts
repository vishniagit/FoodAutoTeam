import template from "../../../../../docs/platform/site-api/tilda-block.html?raw";
import type { components } from "../../api/schema";

export type SiteClient = components["schemas"]["SiteSettingsClient"];
export type ClientInput = components["schemas"]["SiteSettingsClientInput"];
export type SiteOptions = components["schemas"]["SiteSettingsOptions"];
export type SiteProductRow = components["schemas"]["SiteSettingsProductRow"];
export type SiteProductInput =
  components["schemas"]["SiteSettingsProductInput"];
export type SiteCategory = components["schemas"]["SiteSettingsCategory"];
export type Tag = components["schemas"]["SiteSettingsTag"];
export type TagInput = components["schemas"]["SiteSettingsTagInput"];
export const providers = {
  wb: "Wildberries",
  ozon: "Ozon",
  ym: "Яндекс Маркет",
} as const;
export const productStatuses: Record<string, string> = {
  active: "Активен",
  paused: "На паузе",
  archived: "В архиве",
  draft: "Черновик",
};
export const keys = ["platform", "settings", "site"] as const;
export const tagKey = ["platform", "product-tags"] as const;

export function browserKey(value: string) {
  return /^stp_[A-Za-z0-9]{40}$/.test(value.trim());
}

export function tildaBlock(base: string, key = "") {
  const url = new URL(base);
  if (url.origin !== base || !["https:", "http:"].includes(url.protocol))
    throw new Error("Некорректный адрес API");
  const quote = (value: string) =>
    JSON.stringify(value).replaceAll("<", "\\u003c");
  return template
    .replace('"__SITE_API_BASE__"', quote(url.origin))
    .replace('"__SITE_API_KEY__"', quote(browserKey(key) ? key.trim() : ""));
}

export function clientDraft(
  options: Pick<SiteOptions, "origins" | "rates">,
  kind: ClientInput["kind"],
  source?: SiteClient,
): ClientInput {
  return {
    name: source?.name ?? "",
    kind,
    scopes:
      source?.scopes.filter(
        (scope) => scope !== "stock" || kind === "server",
      ) ??
      (kind === "browser"
        ? ["catalog", "prices", "availability"]
        : ["catalog"]),
    origins: kind === "server" ? [] : (source?.origins ?? options.origins),
    rate_per_minute: source?.rate_per_minute ?? options.rates[kind],
    expires_at: source?.expires_at,
  };
}

export function presetProducts(rows: SiteProductRow[]) {
  return rows.filter(
    (row) =>
      !row.published && row.status === "active" && row.providers.length > 0,
  );
}
