import { describe, expect, it } from "vitest";
import { combineDraft, criteria, formDecimal, selectedPair, type Candidate } from "./supplier-offer-model";

const candidate: Candidate = {
  candidate_id: "first", name: "Ягодная фабрика", status: "finance_confirmed",
  moq_units: 1200, valid_until: "2026-12-17", payment_terms: "Условия оплаты: По счёту",
  economics: {
    order_units: 100, rate: "90", currency: "EUR", rate_on: "2026-11-16", tco_unit: "67.50", delta_unit: "-50.50",
    min_margin_pct: "30", margin_gap_pp: "18.50", channel_margins: [{ label: "wb", margin_pct: "45", gap_pp: "15" }],
  },
};

describe("supplier offer comparison", () => {
  it("projects server money, quantities and dates in Russian and strips a repeated field label", () => {
    const row = Object.fromEntries(criteria(candidate, true).map(({ key, value }) => [key, value]));
    expect(row.unit).toMatch(/67,50\s₽/);
    expect(row.delta).toMatch(/−50,50\s₽/);
    expect(row.rate).toContain("16.11.2026");
    expect(row.validity).toBe("17.12.2026");
    expect(row.min).toMatch(/1\s200/);
    expect(row.payment).toBe("По счёту");
    expect(row.channels).toContain("Wildberries");
    expect(row.gap).toBe("18,5 п. п.");
  });

  it("does not project finance metrics in the restricted view and displays missing values with reasons", () => {
    expect(criteria({ ...candidate, payment_terms: null }, false).map(({ key }) => key)).not.toContain("unit");
    const items = criteria({ ...candidate, economics: { reasons: ["Курс не подтверждён"] } }, true);
    expect(items.find(({ key }) => key === "unit")).toMatchObject({ value: null, note: "Курс не подтверждён" });
  });

  it("shows the reason for a missing historic margin goal and keeps the calculated channel margin", () => {
    const reason = "Для версии идеи, к которой относится ТЗ, целевая маржа не сохранена";
    const items = new Map(criteria({ ...candidate, economics: {
      margin_goal_reason: reason, channel_margins: [{ label: "wb", margin_pct: "45", gap_pp: null }],
    } }, true).map((entry) => [entry.key, entry]));
    expect(items.get("goal")).toMatchObject({ value: null, note: reason });
    expect(items.get("gap")?.value).toBeNull();
    expect(items.get("channels")?.value).toBe("Wildberries · 45,00 %");
  });

  it("keeps the two mobile choices distinct even after a shortlist update", () => {
    const second = { ...candidate, candidate_id: "new" };
    expect(selectedPair([candidate, second], "missing", "first").left).toBe(candidate);
    expect(selectedPair([candidate, second], "missing", "first").right).toBe(second);
    expect(selectedPair([second], "first", "first").right).toBeUndefined();
  });

  it("preserves manual fields and evidence when adding proposed values", () => {
    const manual = { kind: "manual" } as const;
    const fragment = { kind: "fragment", page: 2, line: 3 } as const;
    const merged = combineDraft({ packing: "Фасовка из КП", basis: { packing: manual } }, {
      packing: "Недостоверная подсказка", lead_days: 10, tiers: [{ unit_price: "9.10" }],
      basis: { packing: fragment, lead_days: fragment, "tiers.0.unit_price": fragment },
    });
    expect(merged).toEqual({ packing: "Фасовка из КП", lead_days: 10, tiers: [{ unit_price: "9.10" }],
      basis: { packing: manual, lead_days: fragment, "tiers.0.unit_price": fragment } });
    const form = new FormData();
    form.set("rate", " 0,00000501 ");
    expect(formDecimal(form, "rate")).toBe("0.00000501");
  });
});
