import type { Prefs } from "./model";
export type NavPin = {
  id: string;
  title: string;
  path: string;
  section: string;
};
export function navPins(prefs: Prefs): NavPin[] {
  const pins = prefs.nav_pins;
  if (!Array.isArray(pins))
    return prefs.pinned_sections.slice(0, 8).map((id) => ({
      id,
      title: "",
      path: `/${id}`,
      section: id,
    }));
  return pins
    .filter(
      (p): p is NavPin =>
        !!p &&
        typeof p === "object" &&
        !Array.isArray(p) &&
        typeof p.id === "string" &&
        typeof p.title === "string" &&
        typeof p.path === "string" &&
        /^\/(?:[a-z-]+)(?:\/[^/?#]+)?$/.test(p.path) &&
        typeof p.section === "string",
    )
    .slice(0, 8);
}
export function panelWidth(value: unknown) {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.max(360, Math.min(720, value))
    : 440;
}
