import { defineConfig } from "@playwright/test";
import { join } from "node:path";

const temporary = process.env.TMPDIR;
if (!temporary?.startsWith("/tmp/codex-MX2-")) {
  throw new Error("MX2 requires a disposable /tmp/codex-MX2-* directory");
}

export default defineConfig({
  testDir: ".",
  testMatch: "mx2.spec.ts",
  outputDir: join(temporary, "browser"),
  reporter: "list",
  workers: 1,
  timeout: 240_000,
  use: {
    baseURL: "http://127.0.0.1:13282",
    serviceWorkers: "block",
    actionTimeout: 10_000,
  },
});
