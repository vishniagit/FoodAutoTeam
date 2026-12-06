import type { Accent } from "../lib/preferences";
// The eight existing token scales share the same preference API contract.
export const safeAccents = new Set([
  "graphite", "teal", "green", "blue", "indigo", "violet", "pink", "orange",
]);
export const displayAccent = (accent: string) =>
  safeAccents.has(accent) ? accent : "graphite";
const key = (subject: string) => `slimteam:v6:accent:${subject}`;
/** Keep the migration across reloads even before the next server preference save. */
export function migrateAccent(accent: Accent, subject: string): Accent {
  if (accent !== "green") return accent;
  try {
    if (localStorage.getItem(key(subject)) === "chosen") return "green";
    localStorage.setItem(key(subject), "migrated");
  } catch {
    /* The default still applies when storage is unavailable. */
  }
  return "graphite";
}
export function acceptAccent(accent: Accent, subject: string) {
  try {
    localStorage.setItem(
      key(subject),
      accent === "green" ? "chosen" : "migrated",
    );
  } catch {
    /* In-memory preferences still work. */
  }
}
