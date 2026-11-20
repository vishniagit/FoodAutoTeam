import { describe, expect, it } from "vitest";
import { displayMoney, oneDecimal, promoFreshness } from "./PriceRules";

describe("promotion snapshot presentation", () => {
  it("reports the oldest side and shows Moscow time", () => {
    expect(promoFreshness("2026-11-20T11:00:00Z", "2026-11-20T12:23:00Z"))
      .toEqual({ stamp: "20.11 14:00", partial: false });
  });

  it("distinguishes a partial snapshot from missing data", () => {
    expect(promoFreshness(null, "2026-11-20T11:00:00Z")).toEqual({ stamp: "20.11 14:00", partial: true });
    expect(promoFreshness(undefined, null)).toBeNull();
    expect(promoFreshness("bad-date", null)).toBeNull();
  });

  it("keeps kopecks and one fractional digit for discounts and margins", () => {
    expect(displayMoney("100.07")).toMatch(/^100,07\s₽$/);
    expect(oneDecimal("35.06")).toBe("35,1");
    expect(displayMoney(null)).toBe("Нет данных");
  });
});
