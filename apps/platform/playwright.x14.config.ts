import { defineConfig } from "@playwright/test";
import base from "./playwright.k10.config";
export default defineConfig({
  ...base,
  timeout: 180_000,
  testMatch: "x14.spec.ts",
  outputDir: "/tmp/codex-X14-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-X14-work/browser.json" }],
  ],
  use: { ...base.use, baseURL: "http://127.0.0.1:13200" },
});
