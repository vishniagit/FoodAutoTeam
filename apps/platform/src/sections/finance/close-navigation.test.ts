import { it, expect } from "vitest";
import { closingReturn, closingSource } from "./close-navigation";

const month = "2026-10";

it.each([
  ["sources", "marketplace", null],
  ["costs", "source", "cogs"],
  ["marketplace", "marketplace", null],
  ["advertising", "source", "advertising"],
  ["company", "expenses", "company_opex"],
  ["execution", "expenses", null],
  ["financing", "pnl", null],
  ["taxes", "pnl", null],
  ["close", "pnl", null],
])(
  "opens the monthly destination for %s and preserves the return step",
  (step, tab, article) => {
    const { href, hint } = closingSource(month, step);
    const params = new URL(href, "https://example.test").searchParams;
    expect(params.get("tab")).toBe(tab);
    expect(params.get("month")).toBe(month);
    expect(params.get("closeStep")).toBe(step);
    expect(params.get(tab === "expenses" ? "pnl" : "source")).toBe(article);
    expect(hint).toBeTruthy();
    expect(closingReturn(month, step)).toBe(
      `/finance?tab=close&month=${month}&closeStep=${step}`,
    );
  },
);

it.each([
  ["sources", "sales"],
  ["sources", "returns"],
  ["sources", "other_income"],
  ["costs", "cogs"],
  ["marketplace", "marketplace_costs"],
  ["marketplace", "compensation"],
  ["advertising", "advertising"],
  ["company", "company_opex"],
  ["execution", "fulfillment"],
  ["execution", "delivery"],
  ["execution", "writeoffs"],
  ["financing", "depreciation"],
  ["financing", "interest"],
  ["taxes", "taxes"],
  ["taxes", "vat_adjustment"],
  ["close", "custom:reading/writing"],
])("links from %s to the exact article %s", (step, article) => {
  const { href } = closingSource(month, step, { key: article, article });
  const params = new URL(href, "https://example.test").searchParams;
  expect(params.get("tab")).toBe("source");
  expect(params.get("source")).toBe(article);
  expect(params.get("month")).toBe(month);
  expect(params.get("closeStep")).toBe(step);
});

it.each([
  ["sources", "normalization", "marketplace", null],
  ["sources", "reconciliation", "marketplace", null],
  ["advertising", "self_buyouts", "source", "advertising"],
  ["execution", "delivery_policy", "source", "delivery"],
  ["taxes", "tax_settings", "pnl", null],
  ["taxes", "tax_date", "pnl", null],
  ["close", "form", "pnl", null],
  ["close", "calendar", "pnl", null],
])(
  "preserves the month and explains the section for %s/%s",
  (step, key, tab, article) => {
    const { href, hint } = closingSource(month, step, { key });
    const params = new URL(href, "https://example.test").searchParams;
    expect(params.get("tab")).toBe(tab);
    expect(params.get("source")).toBe(article);
    expect(params.get("month")).toBe(month);
    expect(params.get("closeStep")).toBe(step);
    expect(hint).toBeTruthy();
  },
);
