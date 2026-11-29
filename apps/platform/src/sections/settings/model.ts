import { effectiveRoles } from "../../shell/model";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { numeric, record } from "../../ui/Operations";
export type User = components["schemas"]["User"];
export type Invitation = components["schemas"]["Invitation"];
export type NotificationPrefs =
  components["schemas"]["apps__api__domains__notification_settings__Settings"];
export type SettingsTab =
  | "assortment-committee"
  | "import"
  | "dictionaries"
  | "roles"
  | "fields"
  | "profile"
  | "guide"
  | "site"
  | "users"
  | "integrations"
  | "synchronizations"
  | "onec"
  | "notifications"
  | "audit"
  | "sessions"
  | "ai"
  | "automation"
  | "calendar"
  | "task-types"
  | "system"
  | "calculations"
  | "attention";
export function availableTabs(
  me: Pick<Me, "permissions" | "roles"> & Partial<Pick<Me, "effective_roles">>,
): SettingsTab[] {
  return [
    "profile",
    "guide",
    ...(me.permissions.includes("site.read") ? ["site"] : []),
    ...(me.permissions.some(permission => ["committee.manage", "settings.write"].includes(permission)) ? ["assortment-committee"] : []),
    ...(["catalog.write", "finance.write", "procurement.write", "tables.write"].some((p) => me.permissions.includes(p)) ? ["import"] : []),
    ...(["catalog.read", "finance.read"].some((p) => me.permissions.includes(p)) ? ["dictionaries"] : []),
    "fields",
    ...(me.permissions.includes("team.read") && (me.effective_roles ?? me.roles).some((r) => ["head", "admin"].includes(r)) ? ["roles"] : []),
    ...(effectiveRoles(me).some((r) => ["head", "admin"].includes(r)) &&
    me.permissions.includes("team.write")
      ? ["users"]
      : []),
    ...(me.permissions.includes("integrations.read")
      ? ["integrations", "synchronizations", "onec"]
      : []),
    ...(me.permissions.includes("notifications.read")
      ? ["notifications", "ai"]
      : []),
    ...(me.permissions.includes("audit.read") ? ["audit"] : []),
    ...(me.permissions.some((p) => p === "system_health.read" || p === "audit.read") ? ["system"] : []),
    "sessions",
    "attention",
    "calculations",
    ...(me.permissions.includes("tasks.read")
      ? ["calendar", "task-types"]
      : []),
    ...(me.permissions.includes("automation.write") ? ["automation"] : []),
  ] as SettingsTab[];
}
export function minute(value: string) {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(value)) return null;
  const [h, m] = value.split(":").map(Number);
  return h * 60 + m;
}
export function clock(value: unknown) {
  const n = numeric(value);
  return n === null
    ? ""
    : `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
}
export function quietValid(start: string, end: string) {
  return (
    (!start && !end) ||
    (minute(start) !== null && minute(end) !== null && start !== end)
  );
}
export function notificationPrefs(value: unknown): NotificationPrefs {
  const r = record(value);
  return {
    version: numeric(r.version) ?? 0,
    enabled: r.enabled !== false,
    kinds: Array.isArray(r.kinds)
      ? (r.kinds as NotificationPrefs["kinds"])
      : [],
    timezone: r.timezone === "UTC" ? "UTC" : "Europe/Moscow",
    quiet_start: numeric(r.quiet_start),
    quiet_end: numeric(r.quiet_end),
  };
}
export function invitationUrl(path: string, origin: string) {
  const url = new URL(path, origin);
  if (
    url.origin !== origin ||
    url.pathname !== "/login" ||
    !new URLSearchParams(url.hash.slice(1)).has("setup")
  )
    throw new Error("Invalid invitation path");
  return url.href;
}
