import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "f3.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 60_000,
  outputDir: "/tmp/codex-F3-browser/results",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-F3-browser/results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13148",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
  },
  webServer: {
    command:
      "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 13148 --strictPort",
    url: "http://127.0.0.1:13148",
    reuseExistingServer: false,
    timeout: 30_000,
    gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
  },
});
