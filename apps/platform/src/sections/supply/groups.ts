import type { PurposeGroup } from "../../experience/SectionPurpose";
import { p12 } from "../../i18n/p12";
import { procurementTabs } from "./procurement-model";

export const supplyTabs = { ...p12.tabs, ...procurementTabs };
export type SupplyTab = keyof typeof supplyTabs;

export const supplyGroups = [
  { purpose: "input", name: "Закупки", tabs: ["orders", "suppliers", "conditions", "parameters"] },
  { purpose: "input", name: "Склад и отгрузки", tabs: ["shipments", "warehouse", "fulfillment", "quarantine", "issues"] },
  { purpose: "report", name: "Планирование", tabs: ["replenishment", "risks", "turnover"] },
  { purpose: "report", name: "Остатки и партии", tabs: ["stock", "marketplace", "stuck", "lots"] },
] as const satisfies readonly PurposeGroup<SupplyTab>[];

export const supplyPairs: Partial<Record<SupplyTab, SupplyTab>> = {
  replenishment: "orders", orders: "replenishment",
  stock: "warehouse", warehouse: "stock", fulfillment: "warehouse",
  risks: "orders", issues: "orders", lots: "orders",
  marketplace: "shipments", shipments: "marketplace",
};
