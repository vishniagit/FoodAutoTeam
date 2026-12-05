import type { PurposeGroup } from "../../experience/SectionPurpose";
import { a } from "./advanced-copy";
import { f } from "./copy";

export const tabs = { ...f.tabs, ...a.tabs, source: f.profitBreakdown };
export type Tab = keyof typeof tabs;

export const financeGroups = [
  { purpose: "input", name: "Операции", tabs: ["expenses", "requests", "supplier", "reconciliation"] },
  { purpose: "input", name: "Учёт и план", tabs: ["costs", "lots", "budget", "calculations", "close"] },
  { purpose: "report", name: "Прибыль и расходы", tabs: ["pnl", "source", "structure", "unit"] },
  { purpose: "report", name: "Деньги и площадки", tabs: ["calendar", "payouts", "marketplace"] },
] as const satisfies readonly PurposeGroup<Tab>[];

export const financePairs: Partial<Record<Tab, Tab>> = {
  calendar: "expenses", expenses: "calendar",
  pnl: "close", close: "pnl", budget: "pnl",
  structure: "expenses", source: "pnl",
  unit: "costs", costs: "unit", lots: "costs", calculations: "unit",
  payouts: "reconciliation", reconciliation: "payouts", marketplace: "reconciliation",
};
