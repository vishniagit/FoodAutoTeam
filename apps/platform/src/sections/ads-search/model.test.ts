import { describe, expect, it } from "vitest";
import { adChange, mergedMinus, minusChanges, minusTerms } from "./model";

describe("WB minus phrases", () => {
  it("accepts a phrase per line and preserves the operator's spelling", () => {
    expect(minusTerms("  мармелад оптом\r\n\n Ёлка \nмармелад оптом  ")).toEqual(["мармелад оптом", "Ёлка"]);
  });

  it("previews the entire replacement including the existing phrases", () => {
    expect(mergedMinus(["запрос 2", "запрос 1"], ["запрос 2", "новый запрос"]))
      .toEqual(["запрос 1", "запрос 2", "новый запрос"]);
  });

  it("marks additions and removals even when the list length is unchanged", () => {
    const before = ["удаляемая", "остаётся"];
    const after = mergedMinus(before, ["новая"], ["удаляемая"]);
    expect(minusChanges(before, after)).toEqual({ added: ["новая"], removed: ["удаляемая"] });
  });
});

describe("period comparison", () => {
  it("uses the prior period when it has a nonzero value", () => {
    expect(adChange("80.12", "40.06")).toBe(100);
    expect(adChange(0, 2)).toBe(-100);
    expect(adChange(3, 0)).toBeNull();
    expect(adChange(null, 2)).toBeNull();
  });
});
