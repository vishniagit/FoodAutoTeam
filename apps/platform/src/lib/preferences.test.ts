import { beforeEach, expect, it } from "vitest";
import { defaults, readPreferences, savePreferences } from "./preferences";
beforeEach(() => localStorage.clear());
it("recovers from corrupt and untrusted persisted preferences", () => {
  localStorage.setItem("slimteam:lab:preferences", "{");
  expect(readPreferences()).toEqual(defaults);
  localStorage.setItem(
    "slimteam:lab:preferences",
    JSON.stringify({ theme: "wrong", density: false, role: "admin" }),
  );
  expect(readPreferences()).toEqual(defaults);
});
it("round-trips supported display preferences without granting server permissions", () => {
  const p = {
    ...defaults,
    theme: "dark" as const,
    density: "compact" as const,
    role: "designer",
    collapsed: true,
  };
  savePreferences(p);
  expect(readPreferences()).toEqual(p);
});
it("persists the target accent and all three density values, rejects unknown accents", () => {
  for (const density of ["compact", "comfort", "spacious"] as const) {
    savePreferences({
      ...defaults,
      accent: "pink",
      density,
      chartPatterns: true,
    });
    expect(readPreferences()).toMatchObject({
      accent: "pink",
      density,
      chartPatterns: true,
    });
  }
  localStorage.setItem(
    "slimteam:lab:preferences",
    JSON.stringify({ accent: "evil", density: "comfortable" }),
  );
  expect(readPreferences()).toEqual(defaults);
});
it("exports only the display fields of the target preference payload", async () => {
  const { displayPrefs } = await import("./preferences");
  expect(
    displayPrefs({ ...defaults, accent: "blue", density: "spacious" }),
  ).toEqual({ theme: "light", accent: "blue", density: "spacious" });
});
