import { expect, it } from "vitest";
import { unitSyncTime } from "./unit-sync-time";

it("показывает ночное расписание и переход даты по Москве", () => {
  expect(unitSyncTime("2026-11-16T00:40:00Z")).toBe("16.11.2026, 03:40");
  expect(unitSyncTime("2026-12-31T22:10:00Z")).toBe("01.01.2027, 01:10");
  expect(unitSyncTime(null)).toBeNull();
  expect(unitSyncTime("invalid")).toBeNull();
});
