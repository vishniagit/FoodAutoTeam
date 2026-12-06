import { expect, it } from "vitest";
import { type Mapping, complete, remaining, headerKey } from "./model";
const c = (column: string, field: string | null): Mapping => ({
  column,
  field,
  confidence: 1,
  why: "",
});
it("requires all required fields and rejects duplicate destinations", () => {
  const fields = [{ key: "sku", label: "SKU", type: "text", required: true }];
  expect(complete([c("A", "sku")], fields)).toBe(true);
  expect(complete([], fields)).toBe(false);
  expect(complete([c("A", "sku"), c("B", "sku")], fields)).toBe(false);
});
it("accepts either procurement identifier with at least one editable field", () => {
  expect(complete([c("A", "code"), c("B", "moq")], [], "procurement")).toBe(
    true,
  );
  expect(
    complete([c("A", "ean"), c("B", "supplier_id")], [], "procurement"),
  ).toBe(true);
  expect(complete([c("A", "ean")], [], "procurement")).toBe(false);
  expect(complete([c("A", "lead_days")], [], "procurement")).toBe(false);
});
it("AI fills remaining columns while preserving human choices and unique fields", () => {
  expect(
    remaining(
      [c("A", "sku"), c("B", null), c("C", null)],
      [c("A", "cost"), c("B", "sku"), c("C", "cost")],
    ).map((c) => c.field),
  ).toEqual(["sku", null, "cost"]);
  expect(headerKey("  СЕБЕСТОИМОСТЬ, тыс. ₽ ")).toBe("себестоимость тыс");
});
