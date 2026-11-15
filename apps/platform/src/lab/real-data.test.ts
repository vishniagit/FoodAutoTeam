import { describe, it, expect } from "vitest";
import model from "./fixtures/real/model.json" with { type: "json" };
import original from "./fixtures/real/snapshot.json" with { type: "json" };
describe("real snapshot presentation contract", () => {
  it("retains all supplied tasks and 48 local photos without remote URLs or credentials", () => {
    expect(model.tasks).toHaveLength(40);
    expect(model.products).toHaveLength(73);
    expect(model.products.filter((p) => p.photo)).toHaveLength(48);
    expect(JSON.stringify(model)).not.toMatch(
      /https?:|account_id|source_proof|authorization|access_token|refresh_token|cookie/i,
    );
  });
  it("retains unknown final profit and the exact two-month P&L rows", () => {
    for (const month of ["oct", "sep"] as const) {
      expect(model.pnl[month].rows).toHaveLength(15);
      expect(
        model.pnl[month].totals.find((t) => t.key === "before_tax")?.amount,
      ).toBeNull();
    }
    expect(
      model.pnl.oct.totals.find((t) => t.key === "before_tax")?.draft,
    ).toBe(1143283.67);
    expect(
      model.pnl.oct.rows.find((r) => r.id === "other_income")?.amount,
    ).toBeNull();
    expect(model.pnl.oct.rows.find((r) => r.id === "sales")?.amount).toBe(
      Number(original.pnl_2026_10.rows[0].amount),
    );
  });
  it("keeps sales channels and daily sums on their own basis", () => {
    const productSum = model.products.reduce(
      (sum, p) => sum + (p.revenue ?? 0),
      0,
    );
    const dailySum = model.sales.daily.reduce(
      (sum, d) => sum + Number(d.wb) + Number(d.ozon) + Number(d.ym),
      0,
    );
    expect(productSum).toBeCloseTo(Number(model.sales.total.current.net), 2);
    expect(dailySum).toBeCloseTo(Number(model.sales.total.current.net), 2);
    expect(model.finance.daily).toHaveLength(60);
    expect(model.sales.daily).toHaveLength(30);
    expect(model.products.some((p) => p.stock === null)).toBe(true);
  });
});
it("retains draft coverage and blockers without declaring missing rows zero", () => {
  const beforeTax = model.pnl.oct.totals.find((t) => t.key === "before_tax")!;
  expect(beforeTax.knownCount).toBe(10);
  expect(beforeTax.rowCodes).toHaveLength(13);
  expect(
    model.pnl.oct.totals.find((t) => t.key === "gross_profit")?.draft,
  ).toBe(6714457.06);
  for (const code of [
    "other_income",
    "writeoffs",
    "depreciation",
    "taxes",
    "vat_adjustment",
  ]) {
    const row = model.pnl.oct.rows.find((r) => r.id === code)!;
    expect(row.amount).toBeNull();
    expect(row.blockers.length).toBeGreaterThan(0);
  }
  expect(model.products.some((p) => /Общие расходы/i.test(p.name))).toBe(false);
});
