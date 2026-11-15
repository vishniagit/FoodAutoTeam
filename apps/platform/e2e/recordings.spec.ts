import { test, expect } from "@playwright/test";
import { resolve } from "node:path";
import { mkdir } from "node:fs/promises";
import { browserOrigin } from "./environment";
const output = resolve("../../docs/platform/reports/P1-images");
test.use({ trace: "off" });
for (const direction of ["a", "b"])
  for (const theme of ["light", "dark"])
    test(`record ${direction} ${theme}`, async ({ browser }) => {
      await mkdir(output, { recursive: true });
      const context = await browser.newContext({
        viewport: { width: 1440, height: 1000 },
        recordVideo: {
          dir: resolve("../../artifacts/platform/P1-recordings"),
          size: { width: 1440, height: 1000 },
        },
      });
      await context.addInitScript(
        (p) =>
          localStorage.setItem("slimteam:lab:preferences", JSON.stringify(p)),
        { direction, theme, density: "comfort", role: "head" },
      );
      await context.route("**/*", (route) => {
        const url = new URL(route.request().url());
        if (url.origin !== browserOrigin || url.pathname.startsWith("/api/"))
          throw Error("Unexpected request");
        return route.continue();
      });
      await context.tracing.start({
        screenshots: true,
        snapshots: true,
        sources: true,
      });
      const page = await context.newPage();
      const video = page.video();
      try {
        await page.goto(`${browserOrigin}/lab/screens/products`);
        await page.locator(".product-cell img").first().waitFor();
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(350);
        await page.locator(".product-cell").first().click();
        await expect(page.getByRole("dialog")).toBeVisible();
        await page.waitForTimeout(600);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(300);
        await page.getByRole("table").locator("tbody tr").first().dblclick();
        await page.locator("[data-screen=product]").waitFor();
        await page.waitForTimeout(700);
        await page.getByRole("link", { name: "Продажи", exact: true }).click();
        await page.locator(".chart svg").first().waitFor();
        for (const period of ["15.09–14.10", "15.10–13.11"]) {
          await page
            .getByRole("combobox", { name: "Период", exact: true })
            .click();
          await page.getByRole("option", { name: period, exact: true }).click();
          await page.waitForTimeout(700);
        }
      } finally {
        await context.tracing.stop({
          path: `${output}/iteration3-transitions-${direction}-${theme}-1440.zip`,
        });
        await context.close();
        if (video) {
          await video.saveAs(
            `${output}/iteration3-transitions-${direction}-${theme}-1440.webm`,
          );
          await video.delete();
        }
      }
    });
