import { afterEach, expect, it } from "vitest";
import { readRecentProjects, rememberProjects } from "./recent";
afterEach(() => localStorage.clear());
it("shows five unique recent projects only to their account and recovers invalid storage", () => {
  rememberProjects(
    "tenant:designer",
    "sku",
    Array.from({ length: 8 }, (_, i) => ({
      id: String(i),
      title: `Проект ${i}`,
    })),
  );
  expect(readRecentProjects("tenant:designer")).toHaveLength(5);
  expect(readRecentProjects("tenant:head")).toEqual([]);
  rememberProjects("tenant:designer", "sku", [{ id: "0", title: "Новое имя" }]);
  expect(readRecentProjects("tenant:designer")[0].title).toBe("Новое имя");
  expect(readRecentProjects("tenant:designer")).toHaveLength(5);
  localStorage.setItem("slimteam:editor:recent:invalid", "{}");
  expect(readRecentProjects("invalid")).toEqual([]);
});
