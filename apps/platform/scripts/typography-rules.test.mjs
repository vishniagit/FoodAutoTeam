import { test } from "node:test";
import assert from "node:assert/strict";
import { typographyFailures } from "./typography-rules.mjs";

test("accepts semantic sizes, inheritance and typography shorthand", () => {
  assert.deepEqual(
    typographyFailures(
      `.a {font-size: var(--type-body-size) !important; font: var(--type-body-weight) var(--type-body-size)/var(--type-body-line) var(--font);} .b {font: inherit;} /* font-size: 13px; */`,
    ),
    [],
  );
});
test("rejects raw sizes, density aliases and expressions outside the generator", () => {
  for (const value of [
    "13px",
    "1rem",
    "0",
    "clamp(12px, 2vw, 20px)",
    "var(--density-text)",
    "calc(var(--type-body-size) + 1px)",
  ])
    assert.equal(
      typographyFailures(`.a {font-size: ${value};}`).length,
      1,
      value,
    );
  assert.equal(
    typographyFailures(`.a {font: 400 14px/20px sans-serif;}`).length,
    1,
  );
});
