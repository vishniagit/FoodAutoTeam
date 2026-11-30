// @vitest-environment node

import { execFileSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

test("frontend block boundaries match the shrinking baseline", () => {
  const checker = resolve(dirname(fileURLToPath(import.meta.url)), "../../../tools/blocks/frontend.mjs");
  expect(execFileSync(process.execPath, [checker], { encoding: "utf8" })).toMatch(
    /^\d+ frontend violations\n$/,
  );
});
