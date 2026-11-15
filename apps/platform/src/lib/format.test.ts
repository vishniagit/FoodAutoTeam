import { describe, expect, it } from "vitest";
import { money, total, delta, date } from "./format";
describe("financial presentation", () => {
  it("keeps unknown money distinct from real zero", () => {
    expect(money(null)).toBe("Нет данных");
    expect(money(undefined)).toBe("Нет данных");
    expect(money(0)).toMatch(/^0,00\s₽$/);
  });
  it("preserves kopecks and negative expenses", () => {
    expect(money(1143283.67).replaceAll("\u00a0", " ")).toBe("1 143 283,67 ₽");
    expect(money(-1250.5)).toContain("-1");
  });
  it("does not invent a total when any source is missing", () => {
    expect(total([100, null, -5])).toBeNull();
    expect(total([100, 0, -5])).toBe(95);
  });
  it("formats dates and signed deltas in Russian", () => {
    expect(date("2026-11-14")).toBe("14.11.2026");
    expect(date("invalid")).toBe("Нет данных");
    expect(delta(12.4)).toBe("+12,4%");
    expect(delta(null)).toBe("Нет данных");
  });
});
