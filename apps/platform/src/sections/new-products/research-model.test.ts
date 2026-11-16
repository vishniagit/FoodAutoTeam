import { describe, it, expect } from "vitest";
import {
  filterResearch,
  initialFilters,
  designActions,
  toggleComparison,
} from "./research-model";
const items = [
  {
    id: "a",
    seller: "Ягодная мастерская",
    category: "Завтраки",
    provider: "wb",
    latest: { price: "329", observed_at: "2026-11-15" },
  },
  {
    id: "b",
    seller: "Ореховая паста",
    category: "Десерты",
    provider: "ozon",
    latest: { price: null },
  },
  {
    id: "c",
    seller: "Ягодная лавка",
    category: "Завтраки",
    provider: "ym",
    latest: { price: "0", observed_at: "2026-11-14" },
  },
];
describe("research filters and ordering", () => {
  it("matches all words and intersects provider/category", () => {
    expect(
      filterResearch(items, {
        ...initialFilters,
        q: " ЯГОДНАЯ мастерская ",
        provider: "wb",
        category: "Завтраки",
      }).map((r) => r.id),
    ).toEqual(["a"]);
    expect(
      filterResearch(items, {
        ...initialFilters,
        q: "Ягодная",
        provider: "ozon",
      }),
    ).toEqual([]);
  });
  it("preserves zero, places absent prices last in both directions and never mutates inputs", () => {
    expect(
      filterResearch(items, { ...initialFilters, sort: "priceUp" }).map(
        (r) => r.id,
      ),
    ).toEqual(["c", "a", "b"]);
    expect(
      filterResearch(items, { ...initialFilters, sort: "priceDown" }).map(
        (r) => r.id,
      ),
    ).toEqual(["a", "c", "b"]);
    expect(items.map((r) => r.id)).toEqual(["a", "b", "c"]);
  });
  it("sorts latest observations first and uses catalog price bounds", () => {
    expect(
      filterResearch(items, { ...initialFilters, sort: "newest" }).map(
        (r) => r.id,
      ),
    ).toEqual(["a", "c", "b"]);
    expect(
      filterResearch(
        [
          { category: "Б", price_min: "9" },
          { category: "А", price_min: "10" },
        ],
        { ...initialFilters, sort: "priceUp" },
      )[0].category,
    ).toBe("Б");
  });
});
describe("packaging decisions", () => {
  it("allows submission by designers, decisions only by the existing approvers", () => {
    expect(designActions("draft", ["design.write"], ["designer"])).toEqual([
      "submit",
    ]);
    expect(designActions("rejected", ["design.write"], ["designer"])).toEqual([
      "submit",
    ]);
    expect(designActions("review", ["design.write"], ["designer"])).toEqual([]);
    expect(designActions("review", ["design.write"], ["head"])).toEqual([
      "approve",
      "reject",
    ]);
    expect(designActions("approved", ["design.write"], ["head"])).toEqual([]);
    expect(designActions("draft", [], ["head"])).toEqual([]);
    expect(
      designActions("review", ["sales.write"], ["marketplace_manager"]),
    ).toEqual([]);
  });
  it("keeps 2–3 comparison candidates across toggles", () => {
    expect(toggleComparison(["a", "b", "c"], "d")).toEqual(["a", "b", "c"]);
    expect(toggleComparison(["a", "b", "c"], "b")).toEqual(["a", "c"]);
    expect(toggleComparison(["a", "b"], "c")).toEqual(["a", "b", "c"]);
  });
});
