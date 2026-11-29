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

export function showUnusedKeyNotice(
  row: Pick<SiteClient, "name" | "purpose" | "revoked_at" | "last_used_at" | "created_at">,
  now = Date.now(),
) {
  const week = 7 * 24 * 60 * 60 * 1000;
  return (
    row.purpose === "site" &&
    !row.revoked_at &&
    /\u0054ilda/i.test(row.name) &&
    now - Date.parse(row.last_used_at ?? row.created_at) >= week
  );
}

export function clientDraft(
  options: Pick<SiteOptions, "rates">,
  kind: ClientInput["kind"],
  source?: SiteClient,
): ClientInput {
  return {
    name: source?.name ?? "",
    kind,
    ...(source && { purpose: source.purpose, profile: source.profile }),
    scopes:
      source?.scopes.filter((scope) => allowsScope(kind, scope)) ??
      (kind === "browser"
        ? ["catalog", "prices", "availability"]
        : kind === "feed"
          ? [...shopScopes]
          : ["catalog"]),
    origins: kind === "browser" ? (source?.origins ?? []) : [],
    allowed_ips: kind === "browser" ? [] : (source?.allowed_ips ?? []),
    rate_per_minute: source?.rate_per_minute ?? options.rates[kind],
    expires_at: source?.expires_at,
  };
}

export const shopScopes = ["nomenclature", "prices", "fulfillment"] as const;

export function allowsScope(
  kind: ClientInput["kind"],
  scope: ClientInput["scopes"][number],
) {
  if (kind === "server") return true;
  if (kind === "feed") return shopScopes.some((value) => value === scope);
  return !["stock", "nomenclature", "fulfillment"].includes(scope);
}

export function splitIPs(value: string) {
  return [...new Set(value.split(/[\s,;]+/).filter(Boolean))];
}

export function presetProducts(rows: SiteProductRow[]) {
  return rows.filter(
    (row) =>
      !row.published && row.status === "active" && row.providers.length > 0,
  );
}
