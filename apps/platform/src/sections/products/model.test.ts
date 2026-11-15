import { describe, expect, it } from "vitest";
import {
  defaultView,
  filtersFor,
  number,
  registryPrefs,
  saveView,
  toggleSelection,
} from "./model";
describe("product registry", () => {
  it("restores legacy preferences and preserves saved filters", () => {
    expect(registryPrefs().layout).toBe("table");
    expect(registryPrefs().current).toEqual(defaultView);
    expect(
      filtersFor(
        {
          name: "Проверить",
          filters: { ...defaultView.filters!, has_cost: true },
        },
        false,
      ).has_cost,
    ).toBeNull();
    expect(
      filtersFor(
        {
          name: "Проверить",
          filters: { ...defaultView.filters!, has_cost: true },
        },
        true,
      ).has_cost,
    ).toBe(true);
  });
  it("does not turn missing or partial measurements into zero", () => {
    expect(
      number({ value: null, known_value: "100", complete: false }),
    ).toBeNull();
    expect(number({ value: "0", complete: true })).toBe(0);
  });
  it("keeps selection unique and removes only explicitly unchecked rows", () => {
    expect(toggleSelection(["a"], "a", true)).toEqual(["a"]);
    expect(toggleSelection(["a", "b"], "a", false)).toEqual(["b"]);
  });
  it("replaces an existing view without duplicating it", () => {
    const view = { ...defaultView, name: "Остатки" };
    expect(saveView([view], { ...view, columns: ["stock"] })).toEqual([
      { ...view, columns: ["stock"] },
    ]);
  });
});
