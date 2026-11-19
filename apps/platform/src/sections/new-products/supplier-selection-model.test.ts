import { describe, expect, it } from "vitest";
import { previewFacts, selectionMetrics, type Preview, type SelectionComparison } from "./supplier-selection-model";

describe("supplier selection projections", () => {
  const base: SelectionComparison = {
    offer_id: "offer", offer_version: 4, idea_id: "idea", idea_version: 2, draft_sku_id: null, sample_id: null,
    sample_status: null, average: null, conditions: [], current: [], can_select: true, can_sample: true,
  };

  it("distinguishes missing samples, checks and accepted results", () => {
    expect(selectionMetrics(null)).toEqual({ sample: null, rating: null, conditions: null });
    expect(selectionMetrics(base)).toEqual({ sample: null, rating: null, conditions: "Выполнены" });
    expect(selectionMetrics({ ...base, sample_status: "accepted", average: 4.5, conditions: ["Истёк срок документа"] }))
      .toEqual({ sample: "Принят", rating: "Оценка 4,5 из 5", conditions: "Истёк срок документа" });
  });

  it("projects confirmed estimate and only present sources", () => {
    const preview: Preview = {
      fingerprint: "hash", idea_version: 2, offer_version: 4, rfq_version: 3, candidate_version: 1,
      sku_version: null, supplier_version: 1, binding_version: null, selection_version: null,
      missing: [], changes: [], violations: [], matches: [], card: null, current: null, order: null,
      estimate_confirmed: false, estimate_version: 5, can_apply: true,
    };
    expect(previewFacts(preview).estimate).toBe("Ожидает подтверждения финансиста · №5");
    expect(previewFacts(preview).versions).toEqual(["Идея №2", "Кандидат №1", "КП №4", "RFQ №3"]);
    expect(previewFacts(preview).order).toBeNull();
    expect(previewFacts({ ...preview, estimate_confirmed: null }).estimate).toMatch(/Нет данных/);
  });
});
