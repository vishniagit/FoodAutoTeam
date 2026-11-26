import { defineConfig } from "@playwright/test";
import { join } from "node:path";

const temporary = process.env.TMPDIR;
if (!temporary?.startsWith("/tmp/codex-MX-")) {
  throw new Error("MX1 needs a disposable /tmp/codex-MX-* directory");
}

export default defineConfig({
  testDir: ".",
  testMatch: "mx1.spec.ts",
  outputDir: join(temporary, "browser"),
  reporter: "list",
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 12_000 },
  use: {
    baseURL: "http://127.0.0.1:13280",
    serviceWorkers: "block",
    actionTimeout: 12_000,
  },
});
