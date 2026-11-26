import { defineConfig } from "@playwright/test";
import { join } from "node:path";

const temporary = process.env.TMPDIR;
if (!temporary?.startsWith("/tmp/codex-ST-")) throw new Error("Для ST нужен отдельный каталог /tmp/codex-ST-*");

export default defineConfig({
  testDir: ".",
  testMatch: "st.spec.ts",
  outputDir: join(temporary, "playwright"),
  reporter: "list",
  workers: 1,
  timeout: 180_000,
  use: {
    baseURL: "http://127.0.0.1:13286",
    serviceWorkers: "block",
    actionTimeout: 12_000,
    launchOptions: { executablePath: process.env.CH, args: ["--disable-dev-shm-usage"] },
  },
});
