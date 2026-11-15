import { describe, it, expect } from "vitest";
import {
  parseScenario,
  scenarioFields,
  previewMatches,
} from "./advanced-model";
describe("P21 exact scenario input and preview binding", () => {
  it("keeps decimal strings and parses quantities as integers", () => {
    const values = Object.fromEntries(
      scenarioFields.economics.map((k) => [
        k,
        k === "units" ? "12" : "1,123456",
      ]),
    );
    const parsed = parseScenario("economics", values);
    expect(parsed?.units).toBe(12);
    expect(parsed?.price).toBe("1.123456");
  });
  it.each(["", "1e5", "NaN", "Infinity", "0.0000001", "1.1.1"])(
    "rejects missing or inexact decimal %s",
    (value) => {
      const values = Object.fromEntries(
        scenarioFields.launch.map((k) => [k, "1"]),
      );
      values.setup_cost = value;
      expect(parseScenario("launch", values)).toBeNull();
    },
  );
  it.each(["1.2", "-1", "9007199254740992", "1e3"])(
    "rejects invalid integer %s",
    (value) => {
      const values = Object.fromEntries(
        scenarioFields.procurement.map((k) => [k, "1"]),
      );
      values.available = value;
      expect(parseScenario("procurement", values)).toBeNull();
    },
  );
  it("invalidates preview after source or rate changes", () => {
    const body = { source_ref: "Акт 11", price: "100.01" };
    const preview = { fingerprint: JSON.stringify(body) };
    expect(previewMatches(preview, body)).toBe(true);
    expect(previewMatches(preview, { ...body, price: "100.02" })).toBe(false);
    expect(previewMatches(preview, { ...body, source_ref: "Акт 12" })).toBe(
      false,
    );
    expect(previewMatches(null, body)).toBe(false);
  });
});
