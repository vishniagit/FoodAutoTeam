import { describe, expect, it } from "vitest";
import {
  canConfirm,
  decimal,
  identifiers,
  origin,
  selectedActions,
  type Action,
} from "./model";
describe("Autopilot human decisions", () => {
  it("keeps validation failures and completed actions out of confirmations", () => {
    expect(
      canConfirm({
        status: "draft",
        preview: { validation_errors: [] },
      } as unknown as Action),
    ).toBe(true);
    expect(
      canConfirm({
        status: "draft",
        preview: { validation_errors: ["invalid"] },
      } as unknown as Action),
    ).toBe(false);
    const rows = [
      { id: "one", status: "confirmed" },
      { id: "two", status: "draft" },
    ] as Action[];
    expect(selectedActions(rows, ["one", "two", "foreign"])).toEqual([rows[1]]);
  });
  it("requires a finite exact positive safety threshold at most 25%", () => {
    for (const value of [
      "",
      "0",
      "-1",
      "25.01",
      "NaN",
      "1e1",
      "5.001",
      "Infinity",
    ])
      expect(decimal(value, 25)).toBe(false);
    for (const value of ["0.01", "5", "25.00"])
      expect(decimal(value, 25)).toBe(true);
  });
  it("keeps a distinct rule source and deduplicates explicit scope IDs", () => {
    expect(
      origin({
        payload: { autopilot: { rule_id: "rule" } },
      } as unknown as Action),
    ).toBe("rule");
    expect(origin({ payload: {} } as Action)).toBeNull();
    expect(identifiers(" a, b, a, , ")).toEqual(["a", "b"]);
  });
});
