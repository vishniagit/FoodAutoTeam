import type { components } from "../../api/schema";
import { record } from "../../ui/Operations";
import { t } from "./copy";
export type Rule = components["schemas"]["AutopilotRule"];
export type RuleAccount = components["schemas"]["RuleAccount"];
export type Trial = components["schemas"]["Trial"];
export type Action = components["schemas"]["Action-Output"];
export type Settings = components["schemas"]["DraftSettings"];
export type Provider = Action["provider"];
export type Kind = Action["kind"];
export type Status = Action["status"];
export type Tab = "rules" | "queue" | "journal";
export const queryKey = ["platform", "autopilot"] as const;
export const defaultSettings: Settings = {
  sku_ids: [],
  account_ids: [],
  fresh_minutes: 120,
  history_days: 28,
  daily_budget: "0",
  max_step_pct: "5",
  price_mode: "margin",
  min_margin_pct: "15",
  target_stock_days: 28,
  safety_days: 7,
  min_shelf_days: 30,
  origin_label: "",
  destination_label: "",
  max_drr_pct: "15",
  min_ad_spend: "1000",
  finance_map: {},
};
export function origin(action: Action) {
  const meta = record(action.payload.autopilot);
  return typeof meta.rule_id === "string" ? meta.rule_id : null;
}
export function canConfirm(action: Action) {
  return (
    action.status === "draft" &&
    action.preview.can_confirm !== false &&
    !(
      Array.isArray(action.preview.validation_errors) &&
      action.preview.validation_errors.length
    )
  );
}
export function selectedActions(actions: Action[], selected: string[]) {
  return actions.filter(
    (action) => selected.includes(action.id) && action.status === "draft",
  );
}
export function identifiers(value: string) {
  return [
    ...new Set(
      value
        .split(",")
        .map((id) => id.trim())
        .filter(Boolean),
    ),
  ];
}
export function decimal(value: string, max: number, zero = false) {
  return (
    /^\d+(?:\.\d{1,2})?$/.test(value) &&
    Number(value) <= max &&
    (zero ? Number(value) >= 0 : Number(value) > 0)
  );
}
export function displayReason(reason: string | null) {
  if (!reason) return t.sourceCheck;
  return (
    t.reasons[reason as keyof typeof t.reasons] ??
    (/^[a-z_]+$/.test(reason) ? t.sourceCheck : reason)
  );
}
