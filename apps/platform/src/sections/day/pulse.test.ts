import { describe, expect, it } from "vitest";
import type { Day } from "./model";
import { pulse, running } from "./pulse";

const values = ["50.91", "51.12", "30.12", "30.42"];
function example() {
  const daily = values.map((value, i) => ({
    day: "2026-12-0" + (i + 1),
    provider: "wb",
    provisional: false,
    metrics: {
      revenue: { complete: true, value },
      units: { complete: true, value: "5" },
    },
  }));
  return {
    sales: {
      daily,
      period: { since: "2026-12-01", until: "2026-12-04" },
      providers: [{ provider: "wb" }],
    },
    revenue_60d_total: daily,
  } as unknown as Day;
}

describe("My day sales comparison", () => {
  it("uses the preceding equal window and accumulates minor units", () => {
    const result = pulse(example(), 2, "revenue", "all", null);
    expect(result.actual).toEqual([3012, 6054]);
    expect(result.comparison).toEqual([5091, 10203]);
    expect(result.delta).toBe(-4149);
    expect(result.partial).toBe(false);
  });
  it("scopes a target to selected channels, preserving units", () => {
    const result = pulse(example(), 2, "units", "wb", { wb: 12, ym: 567 });
    expect(result.delta).toBe(-2);
    expect(result.actual).toEqual([5, 10]);
    expect(result.comparison).toEqual([6, 12]);
  });
  it("marks known values as partial and never fills a gap with zero", () => {
    const d = example();
    d.sales.daily[3].metrics.revenue = {
      complete: false,
      value: null,
      known_value: "17.15",
    };
    expect(pulse(d, 2, "revenue", "wb", null)).toMatchObject({
      partial: true,
      amount: 4727,
    });
    d.sales.daily[3].metrics.revenue = {
      complete: false,
      value: null,
      known_value: null,
    };
    expect(pulse(d, 2, "revenue", "wb", null)).toMatchObject({
      amount: null,
      delta: null,
      cumulative: false,
    });
    expect(running([0, null, 4])).toEqual([0, null, null]);
  });
  it("uses the source total, not a reconstruction, for the full window", () => {
    const d = example();
    d.sales.current = { revenue: { complete: true, value: "120" } };
    d.sales.providers = [];
    expect(pulse(d, 4, "revenue", "all", null)).toMatchObject({
      amount: 12000,
      cumulative: false,
    });
  });
});
