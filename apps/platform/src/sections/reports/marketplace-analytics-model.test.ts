import { describe, expect, it } from "vitest";
import {
  deltaText,
  displayCell,
  replenishQty,
  reportDate,
} from "./marketplace-analytics-model";

describe("marketplace analytics", () => {
  it("formats money and distinguishes missing data from a zero", () => {
    expect(displayCell(1_234_567, "money")).toMatch(/^1\s234\s567 ₽$/);
    expect(displayCell(0, "number")).toBe("0");
    expect(displayCell(null, "number")).toBe("нет данных");
    expect(displayCell(0.125, "percent")).toBe("12,5 %");
    expect(reportDate("2026-11-17")).toBe("17.11.2026");
  });
  it("preserves signs and distinguishes ratios from percentage points", () => {
    expect(deltaText(-0.0325)).toBe("↓ -3,25 %");
    expect(deltaText(0.0325, "points")).toBe("↑ +0,033 п. п.");
  });
  it("only forwards actionable quantities from the matching provider", () => {
    expect(replenishQty({ recommended_qty: 75 }, "wb")).toBe(75);
    expect(replenishQty({ recommended_qty: 75 }, "ozon")).toBeNull();
    expect(replenishQty({ final_recommended_qty: 0 }, "ozon")).toBeNull();
  });
});
