import { describe, expect, it } from "vitest";
import { calendarDays, calendarRange, money, moscowInput, placementHref } from "./model";

describe("marketing calendar", () => {
  it("opens Monday through Sunday, including days in the adjacent months", () => {
    const range = calendarRange("2026-11-18", "month");
    expect(range).toEqual({ month: "2026-11-01", since: "2026-10-26", until: "2026-12-06" });
    expect(calendarDays(range.since, range.until)).toHaveLength(42);
  });
  it("keeps the budget month when a week crosses New Year", () => {
    expect(calendarRange("2027-01-01", "week")).toEqual({
      month: "2027-01-01", since: "2026-12-28", until: "2027-01-03",
    });
  });
  it("formats Moscow times and preserves the distinction between no amount and zero", () => {
    expect(moscowInput("2026-11-18T22:30:00Z")).toBe("2026-11-19T01:30");
    expect(money(null)).toBe("—");
    expect(money("0.00")).toBe("0\u00a0₽");
    expect(placementHref("id/1")).toContain("placement=id%2F1");
  });
});
