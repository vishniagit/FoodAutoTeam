// @vitest-environment node
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import { verifyPhotoCraft } from "../../../photocraft";
it("rejects absent or changed pinned files, including the integration bridge", () => {
  const source = mkdtempSync(resolve(tmpdir(), "codex-P30-photocraft-"));
  const files = Object.fromEntries(
    ["index.html", "bridge.js", "editor.wasm"].map((path) => [
      path,
      createHash("sha256").update(path).digest("hex"),
    ]),
  );
  try {
    expect(verifyPhotoCraft(source, files)).toBe(false);
    Object.keys(files).forEach((path) =>
      writeFileSync(resolve(source, path), path),
    );
    expect(verifyPhotoCraft(source, files)).toBe(true);
    writeFileSync(resolve(source, "bridge.js"), "changed integration code");
    expect(verifyPhotoCraft(source, files)).toBe(false);
  } finally {
    rmSync(source, { recursive: true, force: true });
  }
});
