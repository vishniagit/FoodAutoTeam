import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch:
    process.env.T1_READ_ONLY_STAND === "true"
      ? "t1-live.spec.ts"
      : "t1.spec.ts",
  workers: 1,
  retries: 0,
  expect: { timeout: 15_000 },
  timeout: 60_000,
  outputDir: "/tmp/codex-T1-browser/results",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-T1-browser/results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13190",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
  },
});
