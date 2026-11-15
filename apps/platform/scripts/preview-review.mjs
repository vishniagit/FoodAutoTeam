import { preview } from "vite";
import { chromium } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
const output = resolve("../../artifacts/platform/P1-iteration2-preview");
await mkdir(output, { recursive: true });
const server = await preview({
  preview: { host: "127.0.0.1", port: 13115, strictPort: true },
});
const browser = await chromium.launch();
const errors = [];
try {
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"]) {
      const context = await browser.newContext({
        viewport: { width: 1440, height: 1000 },
      });
      await context.addInitScript(
        (p) =>
          localStorage.setItem("slimteam:lab:preferences", JSON.stringify(p)),
        { direction, theme, density: "comfort", role: "head" },
      );
      const page = await context.newPage();
      page.on("pageerror", (e) => errors.push(e.message));
      for (const screen of ["day", "products", "pnl", "factory", "editor"]) {
        await page.goto(`http://127.0.0.1:13115/lab/screens/${screen}`);
        await page.locator(`[data-screen="${screen}"]`).waitFor();
        await page.evaluate(() => document.fonts.ready);
        if (await page.locator(".product-thumb img").count())
          await page.locator(".product-thumb img").first().waitFor();
        await page.waitForTimeout(300);
        await page.screenshot({
          path: `${output}/${screen}-${direction}-${theme}.png`,
          fullPage: false,
        });
      }
      await context.close();
    }
  await writeFile(`${output}/errors.json`, JSON.stringify(errors));
  console.log(JSON.stringify(errors));
  if (errors.length) process.exitCode = 1;
} finally {
  await browser.close();
  await new Promise((resolve) => server.httpServer.close(resolve));
}
