import { describe, it, expect } from "vitest";
import type { PnlMonth } from "./model";
import { profitBridge, waterfall, rate } from "./profit-bridge";

function sample(month: string, values: (string | null)[], profit: string) {
  const lines = [
    ["revenue", "sales", 1],
    ["goods", "cogs", -1],
    ["marketplace", "marketplace_costs", -1],
    ["promotion", "advertising", -1],
    ["company", "company_opex", -1],
    ["company", "delivery", -1],
    ["marketplace", "compensation", 1],
  ] as const;
  const rows = values.map((value, i) => {
    const [group, code, sign] = lines[i];
    return {
      code,
      group,
      label: code,
      sign,
      amount: value,
      complete: value !== null,
      contributing: true,
    };
  });
  const complete = values.every((v) => v !== null);
  return {
    month,
    rows,
    status: "closed",
    totals: [
      {
        key: "operating_profit",
        row_codes: rows.map((r) => r.code),
        known_count: values.filter((v) => v !== null).length,
        amount: complete ? profit : null,
        draft_amount: profit,
        complete,
      },
      {
        key: "net_revenue",
        amount: values[0],
        known_count: values[0] == null ? 0 : 1,
      },
    ],
  } as PnlMonth;
}

describe("EBIT contributions", () => {
  it("reconciles operating profit with the signed P&L, grouping delivery and compensation and excluding financing and subtotals", () => {
    const before = sample(
      "2026-10",
      ["8048277", "3120000", "1400000", "850000", "480000", "40000", "10000"],
      "2168277",
    );
    const after = sample(
      "2026-11",
      ["7862472", "3234000", "1240000", "885000", "512000", "30000", "5000"],
      "1966472",
    );
    after.rows.push(
      { ...after.rows[1], code: "interest", group: "financing" },
      { ...after.rows[2], code: "detail", contributing: false },
    );
    const result = profitBridge(after, before)!;
    expect(result.change).toBe(-20180500n);
    expect(result.end.margin).toBeCloseTo(25.01);
    expect(result.steps.map((r) => r.value)).toEqual([
      -18580500n,
      -11400000n,
      16500000n,
      -3500000n,
      -3200000n,
    ]);
    const chart = waterfall(result)!;
    expect(chart.bars.at(-2)!.to).toBe(result.end.profit);
    expect(chart.floor).toBeGreaterThan(0n);
    expect(
      chart.bars.every((b) => b.bottom >= 0 && b.bottom + b.height <= 100.001),
    ).toBe(true);
  });

  it("keeps kopecks in totals too large for safe Number arithmetic", () => {
    const a = sample("2026-10", ["9999999999999999.99"], "9999999999999999.99");
    const b = sample("2026-11", ["9999999999999999.98"], "9999999999999999.98");
    expect(profitBridge(b, a)?.change).toBe(-1n);
  });

  it("never substitutes zero for unknown or inaccessible totals or discloses a withheld residual", () => {
    expect(profitBridge(sample("2026-11", [null], "0"))).toBeNull();
    expect(profitBridge(sample("2026-11", ["20.01"], "20.00"))).toBeNull();
    const partial = sample("2026-10", ["20", null], "20");
    const full = sample("2026-11", ["20", "3"], "17");
    const result = profitBridge(full, partial)!;
    expect(result.start?.provisional).toBe(true);
    expect(result.comparable).toBe(false);
    expect(result.steps[1].value).toBeNull();
    expect(waterfall(result)).toBeNull();
  });

  it("supports one month, losses crossing zero and a zero comparison base", () => {
    const loss = sample("2026-10", ["0", "1.01"], "-1.01");
    const gain = sample("2026-11", ["4.25", "2.20"], "2.05");
    const single = profitBridge(loss)!;
    expect(single.end.margin).toBeNull();
    expect(single.change).toBeNull();
    expect(waterfall(single)).toBeNull();
    const chart = waterfall(profitBridge(gain, loss)!)!;
    expect(chart.zero).toBeGreaterThan(0);
    expect(chart.zero).toBeLessThan(100);
    expect(rate(12n, 0n)).toBeNull();
    expect(rate(1n, -2n)).toBe(50);
    const zero = sample("2026-11", ["0", "0"], "0");
    expect(
      waterfall(profitBridge(zero, zero)!)?.bars.every((b) => b.height === 0),
    ).toBe(true);
  });
});

it("marks changes to known source coverage, while reconciling the two disclosed subtotals", () => {
  const prior = sample("2026-10", ["80", "20", "5", "3", "4", "2", null], "46");
  const current = sample(
    "2026-11",
    ["80", "20", "5", "3", "4", "2", "1.5"],
    "47.5",
  );
  const result = profitBridge(current, prior)!;
  expect(result.different).toBe(true);
  expect(result.start?.incomplete).toBe(1);
  expect(result.steps[2].different).toBe(true);
  expect(result.steps[2].value).toBe(150n);
  expect(waterfall(result)?.bars.at(-2)?.to).toBe(4750n);
});
