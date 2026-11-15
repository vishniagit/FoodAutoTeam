import { preview } from "vite";
import { chromium } from "@playwright/test";
import { writeFile } from "node:fs/promises";
const server = await preview({
  preview: { host: "127.0.0.1", port: 13119, strictPort: true },
});
const browser = await chromium.launch();
const results = [];
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  for (const density of ["compact", "comfort", "spacious"]) {
    await page.goto(
      `http://127.0.0.1:13119/lab/screens/day?density=${density}&direction=b`,
    );
    await page.locator(".mini-waterfall .chart svg").waitFor();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(500);
    await page.locator(".mini-waterfall").scrollIntoViewIfNeeded();
    results.push(
      await page.locator(".mini-waterfall .chart").evaluate((el, density) => {
        const box = el.getBoundingClientRect();
        return {
          density,
          width: box.width,
          height: box.height,
          texts: [...el.querySelectorAll("svg text")].map((t) => {
            const b = t.getBoundingClientRect();
            return {
              text: t.textContent,
              x: b.x - box.x,
              y: b.y - box.y,
              w: b.width,
              h: b.height,
              font: getComputedStyle(t).fontSize,
            };
          }),
        };
      }, density),
    );
    await page
      .locator(".mini-waterfall")
      .screenshot({ path: `../../artifacts/platform/P1-axis-${density}.png` });
  }
  await writeFile(
    "../../artifacts/platform/P1-axis-inspection.json",
    JSON.stringify(results, null, 2),
  );
  console.log(JSON.stringify(results));
} finally {
  await browser.close();
  await new Promise((done) => server.httpServer.close(done));
}
