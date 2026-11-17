import { defineConfig } from "@playwright/test";
import k10 from "./playwright.k10.config";
process.env.PLATFORM_TEST_ORIGIN = "http://127.0.0.1:13190";
process.env.PLATFORM_TEST_SHOTS ||= "/tmp/codex-R10-work/shots";
export default defineConfig({
  ...k10,
  outputDir: "/tmp/codex-R10-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-R10-work/browser.json" }],
  ],
  use: { ...k10.use, baseURL: "http://127.0.0.1:13190" },
});
