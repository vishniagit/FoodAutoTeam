import { describe, expect, it } from "vitest";
import { money, number, numericValue } from "./p17-model";
describe("P17 display of exact server amounts", () => {
  it("preserves cents and handles negative returns", () => {
    expect(money("1234.56")).toContain("234,56");
    expect(money("-12.34")).toContain("12,34");
    expect(number(0)).toBe("0");
  });
  it("never presents missing or malformed data as zero", () => {
    for (const value of [
      null,
      undefined,
      "",
      " ",
      false,
      "NaN",
      "Infinity",
      {},
      [],
    ])
      expect(numericValue(value)).toBeNull();
    expect(number(null)).toBe("—");
  });
});
