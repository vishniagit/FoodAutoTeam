import type { components } from "../../api/schema";
export type Role = components["schemas"]["RoleDetail"];
export type Area = components["schemas"]["RoleArea"];
export type Level = "none" | "read" | "write";
export function accessLevel(rights: readonly string[], area: Area): Level {
  return area.write && rights.includes(area.write)
    ? "write"
    : area.read && rights.includes(area.read)
      ? "read"
      : "none";
}
export function overrides(base: readonly string[], rights: readonly string[]) {
  return {
    grants: rights.filter((code) => !base.includes(code)).sort(),
    denies: base.filter((code) => !rights.includes(code)).sort(),
  };
}
export function changeLevel(
  rights: readonly string[],
  area: Area,
  level: Level,
): string[] {
  const next = new Set(rights);
  for (const code of [area.read, area.write]) if (code) next.delete(code);
  if (level !== "none" && area.read) next.add(area.read);
  if (level === "write" && area.write) next.add(area.write);
  return [...next].sort();
}
