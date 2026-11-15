import { preview } from "vite";
import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
const output = resolve("../../docs/platform/reports/P1-images");
await mkdir(output, { recursive: true });
const server = await preview({
  preview: { host: "127.0.0.1", port: 13115, strictPort: true },
});
const browser = await chromium.launch();
const screens = [
  "day",
  "products",
  "product",
  "factory",
  "editor",
  "sales",
  "reports",
  "tables",
  "pnl",
  "tasks",
  "lab",
];
try {
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"]) {
      const context = await browser.newContext();
      const page = await context.newPage();
      await page.goto("http://127.0.0.1:13115/lab");
      for (const width of [1440, 1920])
        for (const density of ["comfort", "compact"])
          for (const screen of density === "comfort"
            ? screens
            : ["products", "pnl"]) {
            await page.setViewportSize({ width, height: 1000 });
            await page.evaluate(
              (p) =>
                localStorage.setItem(
                  "slimteam:lab:preferences",
                  JSON.stringify(p),
                ),
              { direction, theme, density, role: "head" },
            );
            await page.goto(
              `http://127.0.0.1:13115/${screen === "lab" ? "lab" : `lab/screens/${screen}`}?direction=${direction}&theme=${theme}`,
            );
            await page
              .locator(
                screen === "lab" ? ".font-proof" : `[data-screen="${screen}"]`,
              )
              .waitFor();
            await page.evaluate(() => document.fonts.ready);
            if (["day", "sales", "product", "pnl", "reports"].includes(screen))
              await page.locator(".chart svg").first().waitFor();
            if (screen === "lab") {
              for (const name of ["DataTable", "Grid", "Chart", "Kanban"])
                await page
                  .locator(".component-grid>.card")
                  .filter({
                    has: page.getByRole("heading", {
                      name: new RegExp(name + "$"),
                    }),
                  })
                  .scrollIntoViewIfNeeded();
              await page.evaluate(() => scrollTo(0, 0));
            }
            await page.locator("img").evaluateAll(async (elements) => {
              await Promise.all(
                elements.map(async (el) => {
                  el.loading = "eager";
                  await el.decode().catch(() => {});
                }),
              );
            });
            await page.waitForTimeout(200);
            const filename = `${output}/iteration3-${screen === "day" ? "day-head" : screen}-${direction}-${theme}-${width}-${density}`;
            await page.screenshot({
              path: filename + ".png",
              animations: "disabled",
            });
            await page.screenshot({
              path: filename + "-full.png",
              fullPage: true,
              animations: "disabled",
            });
          }
      for (const width of [1440, 1920])
        for (const role of ["marketplace_manager", "designer"]) {
          await page.setViewportSize({ width, height: 1000 });
          await page.evaluate(
            (p) =>
              localStorage.setItem(
                "slimteam:lab:preferences",
                JSON.stringify(p),
              ),
            { direction, theme, density: "comfort", role },
          );
          await page.goto(
            `http://127.0.0.1:13115/lab/screens/day?direction=${direction}&theme=${theme}`,
          );
          await page.locator("[data-screen=day]").waitFor();
          await page.evaluate(() => document.fonts.ready);
          await page.locator("img").evaluateAll(async (elements) => {
            await Promise.all(
              elements.map(async (el) => {
                el.loading = "eager";
                await el.decode().catch(() => {});
              }),
            );
          });
          await page.waitForTimeout(200);
          const filename = `${output}/iteration3-day-${role}-${direction}-${theme}-${width}-comfort`;
          await page.screenshot({
            path: filename + ".png",
            animations: "disabled",
          });
          await page.screenshot({
            path: filename + "-full.png",
            fullPage: true,
            animations: "disabled",
          });
        }
      await context.close();
    }
  console.log("120 review frames and full-page companions captured");
} finally {
  await browser.close();
  await new Promise((resolve) => server.httpServer.close(resolve));
}
