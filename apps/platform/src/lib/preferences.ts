import { migrateAccent, acceptAccent, safeAccents } from "../ui/safe-accents";
import { copy3 } from "../i18n/iteration3";
export type Accent = keyof typeof copy3.accents;
export type Density = "compact" | "comfort" | "spacious";
/** Display fields of the target PUT /v3/me/prefs contract. P1 never sends a request. */
export type PlatformDisplayPrefs = {
  theme: "light" | "dark";
  density: Density;
  accent: Accent;
};
export type Preferences = PlatformDisplayPrefs & {
  role: string;
  collapsed: boolean;
  direction: "a" | "b";
  chartPatterns: boolean;
};
export const defaults: Preferences = {
  theme: "light",
  density: "comfort",
  accent: "graphite",
  role: "head",
  collapsed: false,
  direction: "b",
  chartPatterns: false,
};
export function readPreferences(): Preferences {
  let p: Partial<Preferences> = {};
  try {
    p = JSON.parse(localStorage.getItem("slimteam:lab:preferences") ?? "{}");
  } catch {
    /* Recover independently of query settings. */
  }
  if (!p || typeof p !== "object") p = {};
  const query = new URLSearchParams(location.search);
  const theme = query.get("theme") ?? p.theme;
  const density = query.get("density") ?? p.density;
  const accent = query.get("accent") ?? p.accent;
  return {
    theme: theme === "dark" ? "dark" : "light",
    direction: "b",
    density:
      density === "compact" || density === "spacious" ? density : "comfort",
    accent:
      typeof accent === "string" && safeAccents.has(accent)
        ? migrateAccent(accent as Accent, "lab")
        : "graphite",
    role: ["head", "marketplace_manager", "designer"].includes(p.role ?? "")
      ? p.role!
      : defaults.role,
    collapsed: p.collapsed === true,
    chartPatterns: p.chartPatterns === true,
  };
}
export function displayPrefs(p: Preferences): PlatformDisplayPrefs {
  return { theme: p.theme, density: p.density, accent: p.accent };
}
export function savePreferences(p: Preferences) {
  try {
    acceptAccent(p.accent, "lab");
    localStorage.setItem("slimteam:lab:preferences", JSON.stringify({ ...p, direction: "b" }));
  } catch {
    /* Preferences remain usable in memory. */
  }
}
