import { describe, expect, it } from "vitest";
import { money, total, delta, date, keepNumbers } from "./format";
describe("financial presentation", () => {
  it("keeps unknown money distinct from real zero", () => {
    expect(money(null)).toBe("Нет данных");
    expect(money(undefined)).toBe("Нет данных");
    expect(money(0)).toMatch(/^0,00\s₽$/);
  });
  it("preserves kopecks and negative expenses", () => {
    expect(money(1143283.67).replaceAll("\u00a0", " ")).toBe("1 143 283,67 ₽");
    expect(money(-1250.5)).toContain("−1");
  });
  it("does not invent a total when any source is missing", () => {
    expect(total([100, null, -5])).toBeNull();
    expect(total([100, 0, -5])).toBe(95);
  });
  it("formats dates and signed deltas in Russian", () => {
    expect(date("2026-11-14")).toBe("14.11.2026");
    expect(date("invalid")).toBe("Нет данных");
    expect(delta(12.4)).toBe("+12,40 %");
    expect(delta(null)).toBe("Нет данных");
  });
});

it("uses Moscow calendar boundaries and fixed percentage precision", () => {
  expect(date("2026-11-14T22:00:00Z")).toBe("15.11.2026");
  expect(delta(-27.8)).toBe("−27,80 %");
  expect(delta(0)).toBe("0,00 %");
});
describe("F21 numbers in server texts", () => {
  it("keeps digit groups and units of a number on one line", () => {
    const text = keepNumbers("По известным остаткам 3 438 708,12 ₽; запас > 90 дней: 12 товаров");
    expect(text).toBe("По известным остаткам 3\u00a0438\u00a0708,12\u00a0₽; запас > 90\u00a0дней: 12 товаров");
    expect(keepNumbers("Рост 12,5 % за 7 дн. и 40 шт")).toBe("Рост 12,5\u00a0% за 7\u00a0дн. и 40\u00a0шт");
    expect(keepNumbers(null)).toBeNull();
  });
});
