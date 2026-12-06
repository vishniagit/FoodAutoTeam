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
      accent: "teal",
      density,
      chartPatterns: true,
    });
    expect(readPreferences()).toMatchObject({
      accent: "teal",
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
it("migrates legacy green once, ignores direction A, and permits an explicit green choice", () => {
  localStorage.setItem("slimteam:lab:preferences", JSON.stringify({accent: "green", direction: "a"}));
  expect(readPreferences()).toMatchObject({accent: "graphite", direction: "b"});
  expect(readPreferences()).toMatchObject({accent: "graphite", direction: "b"});
  savePreferences({...defaults, accent: "green", direction: "a"});
  expect(readPreferences()).toMatchObject({accent: "green", direction: "b"});
});

it("round-trips every available accent in both themes", () => {
  for (const theme of ["light", "dark"] as const) {
    for (const accent of ["graphite", "green", "teal", "blue", "indigo", "violet", "pink", "orange"] as const) {
      savePreferences({ ...defaults, theme, accent });
      expect(readPreferences()).toMatchObject({ theme, accent });
    }
  }
});
