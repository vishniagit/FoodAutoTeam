import { preview } from "vite";
import { chromium } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
const output = resolve("../../artifacts/platform/P1-iteration3-preview");
await mkdir(output, { recursive: true });
const server = await preview({
  preview: { host: "127.0.0.1", port: 13115, strictPort: true },
});
const browser = await chromium.launch();
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  const metrics = [];
  for (const density of ["compact", "comfort", "spacious"])
    for (const screen of ["products", "day", "pnl"]) {
      await page.goto(
        `http://127.0.0.1:13115/lab/screens/${screen}?density=${density}&accent=green&theme=light&direction=b`,
      );
      await page.locator(`[data-screen=${screen}]`).waitFor();
      await page.evaluate(() => document.fonts.ready);
      if (screen !== "products")
        await page.locator(".chart svg").first().waitFor();
      await page.waitForTimeout(300);
      if (screen === "products")
        metrics.push(
          await page.evaluate(
            (density) => ({
              density,
              visible: [
                ...document.querySelectorAll(
                  ".products-page > .table-scroll tbody tr",
                ),
              ].filter((el) => {
                const r = el.getBoundingClientRect();
                return r.top >= 0 && r.bottom <= innerHeight;
              }).length,
              tableTop: document
                .querySelector(".products-page > .table-scroll")
                .getBoundingClientRect().top,
              row: document.querySelector("tbody tr").getBoundingClientRect()
                .height,
              tableWidth: document.querySelector(
                ".products-page > .table-scroll",
              ).scrollWidth,
              container: document.querySelector(
                ".products-page > .table-scroll",
              ).clientWidth,
            }),
            density,
          ),
        );
      await page.screenshot({ path: `${output}/${screen}-${density}.png` });
    }
  console.log(JSON.stringify(metrics, null, 2));
  await writeFile(`${output}/metrics.json`, JSON.stringify(metrics, null, 2));
} finally {
  await browser.close();
  await new Promise((done) => server.httpServer.close(done));
}
