import type { components } from "../api/schema";
import type { Me, Prefs } from "../shell/model";
export type PinnedBlock = components["schemas"]["PinnedBlock"];
export const PIN_LIMIT = 12;
export const blockText = {
  pin: "Закрепить на «Моём дне»",
  unpin: "Снять с «Моего дня»",
  limit: "Можно закрепить не больше 12 блоков",
  hidden: "Скрытые",
  show: "Показать",
  open: "Открыть в разделе",
  denied: "Нет доступа",
  deniedReason: "Права на этот раздел изменились. Данные блока не загружаются.",
  missing: "Нет данных",
  missingReason:
    "Блок больше недоступен в разделе. Его можно снять и закрепить заново.",
  loading: "Загрузка закреплённого блока",
} as const;
export const defaultTabs: Record<string, string> = {
  sales: "overview",
  finance: "pnl",
  products: "registry",
  supply: "replenishment",
  insights: "changes",
  feedback: "feed",
  team: "people",
  "new-products": "funnel",
  reports: "saved",
};
export function layoutPage(section: string, tab?: string) {
  return tab ? `${section}:${tab}` : section;
}
/** Legacy layouts belong only to their original default tab. Keep unknown keys. */
export function migrateLayouts(layouts: Prefs["screen_layouts"] = {}) {
  const next = { ...layouts };
  for (const [section, tab] of Object.entries(defaultTabs)) {
    if (layouts[section] && !next[layoutPage(section, tab)])
      next[layoutPage(section, tab)] = layouts[section];
    delete next[section];
  }
  return next;
}
export function samePin(a: PinnedBlock, b: PinnedBlock) {
  return a.block_id === b.block_id && a.route === b.route && a.tab === b.tab;
}
export function togglePin(pins: PinnedBlock[], pin: PinnedBlock) {
  if (pins.some((item) => samePin(item, pin)))
    return pins.filter((item) => !samePin(item, pin));
  return pins.length < PIN_LIMIT ? [...pins, pin] : pins;
}
export function pinKey(pin: PinnedBlock) {
  // Server-validated block ids and routes contain no '~', so this is lossless.
  const identity = JSON.stringify([pin.route, pin.tab ?? "", pin.block_id]);
  let hash = 14695981039346656037n;
  for (const char of identity)
    hash = BigInt.asUintN(
      64,
      (hash ^ BigInt(char.charCodeAt(0))) * 1099511628211n,
    );
  return `pin:${hash.toString(16)}`;
}
export function pinAddress(pin: PinnedBlock) {
  const params = new URLSearchParams(pin.filters ?? {});
  if (pin.tab) params.set("tab", pin.tab);
  return `${pin.route}${params.size ? `?${params}` : ""}`;
}
const permissions: Record<string, string[]> = {
  sales: ["sales.read"],
  finance: ["finance.read"],
  products: ["catalog.read"],
  supply: ["catalog.read"],
  insights: ["sales.read"],
  feedback: ["reviews.read"],
  team: ["team.read"],
  "new-products": ["ideas.read"],
  reports: ["reports.read"],
};
export function canReadPin(me: Me, pin: PinnedBlock) {
  const section = pin.route.split("/")[1];
  if (
    !permissions[section]?.some((permission) =>
      me.permissions.includes(permission),
    )
  )
    return false;
  if (section === "sales" && pin.tab === "elasticity")
    return me.permissions.includes("finance.read");
  if (["sales", "reports"].includes(section) && pin.tab === "marketplaces")
    return me.permissions.includes("marketplace_reports.read");
  if (section === "supply") {
    if (pin.tab === "fulfillment")
      return me.permissions.some((permission) =>
        ["finance.read", "procurement.read"].includes(permission),
      );
    if (pin.tab === "suppliers")
      return me.permissions.includes("suppliers.read");
    if (
      pin.tab &&
      !["stock", "warehouse", "marketplace", "wb", "stuck", "turnover", "regions"].includes(
        pin.tab,
      )
    )
      return me.permissions.includes("procurement.read");
  }
  if (section === "products" && pin.tab === "documents")
    return me.permissions.includes("compliance.read");
  if (section === "products" && pin.tab === "economics")
    return me.permissions.includes("finance.read");
  return true;
}
