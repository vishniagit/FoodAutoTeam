import { defineConfig } from "@playwright/test";
import base from "./playwright.k10.config";
export default defineConfig({
  ...base,
  testMatch: "e13.spec.ts",
  outputDir: "/tmp/codex-E13-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-E13-work/browser.json" }],
  ],
  use: { ...base.use, baseURL: "http://127.0.0.1:13198" },
});
