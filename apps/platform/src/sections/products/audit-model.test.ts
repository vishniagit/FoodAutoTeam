import { expect, test } from "vitest";
import { auditCopy, auditExplanation, auditHref, auditSection, type Audit, type AuditItem } from "./audit-model";

const base: AuditItem = {
  code: "photos", group: "content", provider: "wb", status: "error", title: "Фото", detail: "",
  evidence: [], impact_rub: null, fix: { href: "/factory", can_create_task: true },
};

test("separates unavailable and unconfigured checks for the linked provider", () => {
  const missing: AuditItem = { ...base, status: "no_data" };
  const unconfigured: AuditItem = { ...base, status: "not_configured" };
  expect(auditSection([base, missing, unconfigured, { ...base, provider: "ozon" }], "content", "wb"))
    .toEqual({ measured: [base], missing: [missing], unconfigured: [unconfigured] });
  expect(auditSection([base], "ads", "all")).toEqual({ measured: [], missing: [], unconfigured: [] });
  expect(auditCopy.coverage(2, 3)).toBe("Проверено 2 из 5");
});

test("preserves the window when drilling into an audited card or its explanation", () => {
  expect(auditHref("sku/?", "ozon", 7)).toBe("/products/sku%2F%3F?tab=audit&auditProvider=ozon&auditDays=7");
  const period = { since: "2026-11-01", until: "2026-11-07" };
  expect(auditExplanation({ sku_id: "s1", period } as Audit, "score")).toEqual({
    source: "card_audit", metric: "score", period, filters: { sku: "s1" },
  });
});
