import { expect, it } from "vitest";
import { expenseCategory, sourceDestination } from "./source-model";
it("uses journal category identities and does not invent a category from a P&L aggregate", () => {
  const categories = [
    { code: "rent", name: "Аренда" },
    { code: "delivery", name: "Доставка" },
  ];
  expect(
    expenseCategory("company_opex", "Офис и команда", categories),
  ).toBeUndefined();
  expect(expenseCategory("ledger_rent", "Аренда", categories)).toBe("rent");
  expect(expenseCategory("", "Доставка", categories)).toBe("delivery");
  expect(sourceDestination("/products/costs", "2026-10")).toBe(
    "/finance?tab=costs&month=2026-10",
  );
  expect(
    sourceDestination("/finance/expenses", "2026-10", "company_opex"),
  ).toBe("/finance?tab=expenses&month=2026-10&pnl=company_opex");
  expect(
    sourceDestination("https://other.example/finance", "2026-10"),
  ).toBeNull();
});
