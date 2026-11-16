import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e", testMatch: "d1-tables.spec.ts", workers: 1, retries: 0, timeout: 360_000,
  outputDir: "/tmp/codex-D1-browser", reporter: [["list"],["json",{outputFile:"/tmp/codex-D1-work/browser-results.json"}]],
  use: { baseURL: "http://127.0.0.1:13192", locale:"ru-RU", viewport:{width:1440,height:1000},trace:"off",screenshot:"off",serviceWorkers:"block",
    launchOptions:{executablePath:process.env.CH,args:["--no-sandbox","--disable-dev-shm-usage"]}},
});
