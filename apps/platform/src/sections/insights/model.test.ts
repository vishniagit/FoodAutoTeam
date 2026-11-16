import { describe, expect, it } from "vitest";
import {
  amount,
  defaults,
  factorWidths,
  queryParams,
  retry,
  type Item,
} from "./model";
import { ApiError } from "../../shell/model";
describe("insights presentation", () => {
  it("preserves explicit boundaries and a relative window", () => {
    expect(queryParams(defaults)).toMatchObject({
      relative: "30d",
      compare: "previous_period",
    });
    expect(
      queryParams({
        ...defaults,
        period: "2026-10-01:2026-10-30",
        category: "Еда",
      }),
    ).toEqual({
      since: "2026-10-01",
      until: "2026-10-30",
      compare: "previous_period",
      provider: "all",
      category: "Еда",
    });
  });
  it("keeps missing numbers distinct from a genuine zero", () => {
    expect(amount(null)).toBe("—");
    expect(amount("0", "шт")).toBe("0 шт");
    expect(amount("1234.5", "₽", true)).toContain("+1");
    expect(amount("-10", "шт", true)).toBe("-10 шт");
  });
  it("shows signed contributions without treating unknown availability as an observation", () => {
    const item = {
      factors: [
        { key: "price", value: "-100" },
        { key: "availability", value: null },
        { key: "demand", value: "300" },
      ],
    } as Item;
    const widths = factorWidths(item);
    expect(widths.map((f) => f.width)).toEqual([25, 0, 75]);
    expect(widths[1].value).toBeNull();
  });
  it("only retries a cold snapshot, bounded to one minute", () => {
    expect(retry(0, new ApiError(503))).toBe(true);
    expect(retry(30, new ApiError(503))).toBe(false);
    expect(retry(0, new ApiError(403))).toBe(false);
  });
});
