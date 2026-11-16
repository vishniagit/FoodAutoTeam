import { expect, it } from "vitest";
import { projectAge } from "./project-age";
it("shows recent edits in Russian and older projects as dates", () => {
  const now = Date.parse("2026-11-16T12:00:00Z");
  expect(projectAge("2026-11-16T10:00:00Z", now)).toBe("2 часа назад");
  expect(projectAge("2026-11-16T11:55:00Z", now)).toBe("5 минут назад");
  expect(projectAge("2026-11-01T12:00:00Z", now)).toBe("01.11.2026");
});
