import { p12 as t } from "../../i18n/p12";
import { externalAccess } from "../../i18n/terms";
import { x14 } from "../../i18n/x14";
import { effectiveRoles, type Me } from "../../shell/model";
import { calculations } from "./calculation-copy";

type SettingsAccess = Pick<Me, "permissions" | "roles" | "effective_roles">;
type Check = (me: SettingsAccess) => boolean;
const allowed = (permission: string): Check => (me) => me.permissions.includes(permission);
const any = (...checks: Check[]): Check => (me) => checks.some((check) => check(me));
const all = (...checks: Check[]): Check => (me) => checks.every((check) => check(me));
const administrator: Check = (me) => effectiveRoles(me).includes("admin");
const leadership: Check = (me) => effectiveRoles(me).some((role) => role === "head" || role === "admin");

export const settingsGroups = [
  { title: t.groups.profile, tabs: [
    ["profile", t.settingsTabs.profile],
    ["notifications", t.settingsTabs.notifications, allowed("notifications.read")],
  ] },
  { title: t.groups.team, tabs: [
    ["users", t.settingsTabs.users, all(leadership, allowed("team.write"))],
    ["roles", t.settingsTabs.roles, all(leadership, allowed("team.read"))],
    ["audit", t.settingsTabs.audit, allowed("audit.read")],
  ] },
  { title: t.groups.data, tabs: [
    ["integrations", t.settingsTabs.integrations, allowed("integrations.read")],
    ["synchronizations", t.settingsTabs.synchronizations, allowed("integrations.read")],
    ["onec", t.settingsTabs.onec, allowed("integrations.read")],
    ["site", t.settingsTabs.site, allowed("site.read")],
    ["external-access", externalAccess.title, allowed("team.write")],
    ["import", x14.title, any(...["catalog.write", "finance.write", "procurement.write", "tables.write"].map(allowed))],
  ] },
  { title: t.groups.calculations, tabs: [
    ["calculations", calculations.title],
    ["attention", t.settingsTabs.attention],
    ["dictionaries", x14.dictionaries, any(allowed("catalog.read"), allowed("finance.read"))],
    ["fields", t.settingsTabs.fields],
  ] },
  { title: t.groups.work, tabs: [
    ["calendar", t.settingsTabs.calendar, allowed("tasks.read")],
    ["task-types", t.settingsTaskTypes, allowed("tasks.read")],
    ["assortment-committee", t.settingsTabs["assortment-committee"], any(allowed("committee.manage"), allowed("settings.write"))],
    ["automation", t.settingsTabs.automation, allowed("automation.write")],
    ["ai", t.settingsTabs.ai, allowed("notifications.read")],
  ] },
  { title: t.groups.service, visible: administrator, tabs: [
    ["system", t.settingsTabs.system, any(allowed("system_health.read"), allowed("audit.read"))],
  ] },
] as const satisfies readonly { title: string; visible?: Check; tabs: readonly (readonly [string, string, Check?])[] }[];

export type SettingsTab = (typeof settingsGroups)[number]["tabs"][number][0];

export function availableSettingsGroups(me: SettingsAccess, includeHidden = false) {
  return settingsGroups.filter((group) => includeHidden || !("visible" in group) || group.visible(me)).map((group) => ({
    title: group.title,
    tabs: group.tabs.filter(([, , check]) => !check || check(me)),
  })).filter((group) => group.tabs.length);
}
