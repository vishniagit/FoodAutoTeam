import { describe, expect, it } from "vitest";
import { catalogResult, initialMode, nullableNumber } from "./catalog-model";
import { c } from "./catalog-copy";
import type { components } from "../../api/schema";

// Like openapi-fetch: the error body is already read into `error`.
async function failed(status: number, error: unknown) {
  const response = new Response(JSON.stringify(error), { status });
  await response.text();
  return { error, response };
}
const row: components["schemas"]["ImportRow"] = {
  row: 2,
  facts: {},
  candidates: [],
  defects: [],
  new_product_errors: [],
  links: [],
};
describe("catalog decisions", () => {
  it("keeps absent nutrition unknown and accepts decimal comma", () => {
    expect(nullableNumber("")).toBeNull();
    expect(nullableNumber("0")).toBe(0);
    expect(nullableNumber("12,5")).toBe(12.5);
  });
  it("requires manual review for ambiguity and malformed rows", () => {
    expect(initialMode(row)).toBe("create");
    const candidate = {
      sku_id: "a",
      sku_version: 1,
      code: "A",
      name: "Товар",
      reasons: [],
    };
    expect(initialMode({ ...row, candidates: [candidate] })).toBe("create");
    const exact = { ...candidate, reasons: ["exact_internal_code"] };
    expect(initialMode({ ...row, candidates: [exact] })).toBe("existing");
    expect(
      initialMode({
        ...row,
        candidates: [exact, { ...exact, sku_id: "b" }],
      }),
    ).toBe("skip");
    expect(initialMode({ ...row, defects: [{ message: "Повтор кода" }] })).toBe(
      "skip",
    );
    expect(
      initialMode({ ...row, new_product_errors: [{ message: "Нет цены" }] }),
    ).toBe("skip");
  });
  it("explains conflicts and preserves server validation messages", async () => {
    await expect(
      catalogResult(
        failed(409, { detail: "conflict" }),
      ),
    ).rejects.toThrow(c.conflict);
    await expect(
      catalogResult(
        failed(422, { detail: "Неверный EAN" }),
      ),
    ).rejects.toThrow("Неверный EAN");
  });
});
