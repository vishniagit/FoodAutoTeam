import { numeric, record, rows, text, type Row } from "../../ui/Operations";
import { p12 } from "../../i18n/p12";
import { terms } from "../../i18n/terms";
import { supplyUx } from "./ux-copy";
import type { Me } from "../../shell/model";
export type Tab =
  | "replenishment"
  | "stock"
  | "warehouse"
  | "fulfillment"
  | "marketplace"
  | "stuck"
  | "turnover"
  | "orders"
  | "suppliers"
  | "lots";
export const permissions: Record<Tab, string> = {
  replenishment: "procurement.read",
  stock: "catalog.read",
  warehouse: "catalog.read",
  fulfillment: "procurement.read",
  marketplace: "catalog.read",
  stuck: "catalog.read",
  turnover: "catalog.read",
  orders: "procurement.read",
  suppliers: "suppliers.read",
  lots: "procurement.read",
};
export function availableTabs(me: Pick<Me, "permissions">): Tab[] {
  return (Object.keys(permissions) as Tab[]).filter((tab) =>
    me.permissions.includes(permissions[tab]) || (tab === "fulfillment" && me.permissions.includes("finance.read")),
  );
}
export function filterRows(data: Row[], query: string) {
  const words = query
    .toLocaleLowerCase("ru")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  return data.filter((r) =>
    words.every((w) =>
      [
        r.name,
        r.code,
        r.sku_name,
        r.sku_code,
        r.supplier_name,
        r.supplier,
        r.lot,
        r.country,
        r.warehouse,
      ]
        .map((v) => text(v, ""))
        .join(" ")
        .toLocaleLowerCase("ru")
        .includes(w),
    ),
  );
}
export function urgent(data: Row[], sort: string) {
  return [...data].sort((a, b) =>
    sort === "name"
      ? text(a.name).localeCompare(text(b.name), "ru")
      : text(record(a.pipeline).order_by, "9999").localeCompare(
          text(record(b.pipeline).order_by, "9999"),
        ) ||
        (numeric(a.days_stock) ?? Infinity) -
          (numeric(b.days_stock) ?? Infinity) ||
        text(a.name).localeCompare(text(b.name), "ru"),
  );
}
export function stale(value: unknown, maxHours = 24, now = Date.now()) {
  const at = Date.parse(text(value, ""));
  return Number.isFinite(at) && now - at > maxHours * 3_600_000;
}
export function regionRows(data: Row[]): Row[] {
  return data.flatMap((r) =>
    rows(r.clusters).map((c) => ({
      ...r,
      ...c,
      id: `${text(r.id)}:${text(r.external_sku)}:${text(c.cluster)}`,
    })),
  );
}
export function toggleSelection(
  selected: string[],
  ids: string[],
  checked: boolean,
) {
  return checked
    ? [...new Set([...selected, ...ids])].slice(0, 50)
    : selected.filter((id) => !ids.includes(id));
}

export function dailyDemand(row: Row): number | null {
  const channels = rows(record(row.pipeline).channels);
  if (!channels.length || channels.some(c => numeric(c.daily) === null)) return null;
  return channels.reduce((total, channel) => total + numeric(channel.daily)!, 0);
}

const marketplaces: Record<string, string> = { wb: p12.wb, ozon: p12.ozon, ym: terms.yandexMarket.label };

export function excludedAccountLabels(value: unknown) {
  return rows(value).map((account) => {
    const provider = text(account.provider, "").toLowerCase();
    const marketplace = marketplaces[provider] ?? provider;
    const prefixes = [provider, marketplace.toLowerCase()];
    let label = text(account.label, "").trim();
    while (label && prefixes.includes(label.split(/[·:/]/, 1)[0].trim().toLowerCase())) {
      label = label.replace(/^[^·:/]+(?:[·:/]\s*)?/, "");
    }
    return [marketplace, label].filter(Boolean).join(" · ");
  }).filter(Boolean).sort((a, b) => a.localeCompare(b, "ru"));
}

export function orderQuantity(row: Row, override?: string) {
  const quantity = numeric(override ?? row.quantity);
  return quantity !== null && Number.isInteger(quantity) && quantity > 0 && quantity <= 10_000_000
    ? quantity : null;
}

export function remainingInLots(items: Row[]) {
  const balances = items.map(row => numeric(row.remaining));
  return balances.length && balances.every(balance => balance !== null)
    ? balances.reduce((total, balance) => total + balance, 0) : null;
}

/** U22: the former «WB по складам» (tab=wb) and «Ozon по регионам» (tab=regions) open the merged tab. */
export const legacyMarketplaceTabs: Record<string, { provider: "wb" | "ozon"; group: "products" | "regions" }> = {
  wb: { provider: "wb", group: "products" },
  regions: { provider: "ozon", group: "regions" },
  ozon: { provider: "ozon", group: "regions" },
};

export function lotStatus(row: Row) {
  const state = text(row.state, row.expired ? "expired" : row.quarantined ? "quarantine" : "ok");
  const days = numeric(row.days_left);
  if (state === "ok" || state === "soon") return days !== null ? supplyUx.lotState(days) : supplyUx.usableLot;
  return p12.states[state as keyof typeof p12.states] ?? p12.states.unknown;
}
