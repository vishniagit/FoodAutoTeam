import { describe, expect, it } from "vitest";
import {
  activeRun, candidateKind, candidateMatches, currentRun, fieldValues, selection,
  type SupplierCandidate, type SupplierRun, type SupplierWorkspace, withoutLabel,
} from "./supplier-research-model";

const factory: SupplierCandidate = {
  id: "factory", name: "Ягодная фабрика", version: 3, status: "verified", comment: "Выпуск сверили",
  checked_by: "buyer", checked_at: null,
  evidence: [
    { id: "c1", field: "country", value: "Россия", excerpt: null, status: "verified", confidence: "medium", what_to_check: "", source: null },
    { id: "c2", field: "kind", value: "Контрактное производство СТМ", excerpt: null, status: "verified", confidence: "medium", what_to_check: "", source: null },
    { id: "c3", field: "country", value: "Россия", excerpt: null, status: "verified", confidence: "low", what_to_check: "", source: null },
    { id: "c4", field: "moq", value: null, excerpt: null, status: "missing", confidence: null, what_to_check: "Уточнить", source: null },
  ],
};

describe("поиск поставщиков", () => {
  it("показывает только подтверждённые значения и поддерживает совместные фильтры", () => {
    expect(fieldValues(factory, "country")).toEqual(["Россия"]);
    expect(fieldValues(factory, "moq")).toEqual([]);
    expect(candidateKind(factory)).toBe("stm");
    expect(candidateMatches(factory, "stm", "Россия", "picked", new Set(["factory"]))).toBe(true);
    expect(candidateMatches(factory, "stm", "Казахстан", "verified", new Set(["factory"]))).toBe(false);
    expect(candidateMatches(factory, "manufacturer", "Россия", "verified", new Set())).toBe(false);
  });

  it("передаёт версии только проверенных и выбранных кандидатов", () => {
    const rejected = { ...factory, id: "excluded", status: "rejected" as const };
    expect(selection([factory, rejected], new Set(["factory", "excluded"])))
      .toEqual([{ candidate_id: "factory", candidate_version: 3 }]);
  });

  it("оставляет старые и замещённые редакции в истории без отбора", () => {
    const run = { idea_version: 2, brief_id: "old" } as SupplierRun;
    const workspace = {
      idea_version: 2, briefs: [{ id: "old", status: "superseded" }, { id: "new", status: "confirmed" }],
    } as SupplierWorkspace;
    expect(currentRun(run, workspace)).toBe(false);
    expect(currentRun({ ...run, brief_id: "new" }, workspace)).toBe(true);
    expect(currentRun({ ...run, brief_id: "new", idea_version: 1 }, workspace)).toBe(false);
    expect(activeRun("running")).toBe(true);
    expect(activeRun("partial")).toBe(false);
  });
});

it("value does not repeat the column name", () => {
  expect(withoutLabel("Минимальная партия: 1 500 шт. для фасовки 300 г", "Минимальная партия")).toBe("1 500 шт. для фасовки 300 г");
  expect(withoutLabel("1 500 шт.", "Минимальная партия")).toBe("1 500 шт.");
  expect(withoutLabel("Минимальная партиями", "Минимальная партия")).toBe("Минимальная партиями");
});
