import { chromium } from "@playwright/test";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
const sources = JSON.parse(
  await readFile(new URL("./research-sources.json", import.meta.url), "utf8"),
);
const output = fileURLToPath(
  new URL("../../../docs/platform/research/", import.meta.url),
);
await mkdir(output, { recursive: true });
const browser = await chromium.launch();
const selected = process.argv.slice(2);
const results = selected.length
  ? JSON.parse(await readFile(`${output}/sources.json`, "utf8")).filter(
      (r) => !selected.includes(r.id),
    )
  : [];
try {
  for (const source of sources.filter(
    (s) => !selected.length || selected.includes(s.id),
  )) {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
      ignoreHTTPSErrors: true,
    });
    // Public reference pages only. Never call a seller API, submit a form, or log in.
    await context.route("**/*", (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (
        request.method() !== "GET" ||
        ["xhr", "fetch", "websocket"].includes(request.resourceType()) ||
        /(^|\.)(([^.]+-)?api[^.]*|mc|metrika)\./i.test(url.hostname) ||
        /\/api\//i.test(url.pathname)
      )
        return route.abort();
      return route.continue();
    });
    const page = await context.newPage();
    try {
      const response = await page.goto(source.url, {
        waitUntil: "domcontentloaded",
        timeout: 18000,
      });
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${output}/${source.id}.png` });
      const title = await page.title();
      const body = (await page.locator("body").innerText()).slice(0, 250);
      const status = response?.status() ?? null;
      results.push({
        ...source,
        finalUrl: page.url(),
        status,
        title,
        excerpt: body,
        screenshot: `${source.id}.png`,
        capturedAt: new Date().toISOString(),
        evidence:
          status === 200 &&
          !/captcha|just a moment|access denied|robot/i.test(`${title} ${body}`)
            ? "public-material"
            : "unavailable",
      });
      console.log(`${source.id}: ${status} ${title.slice(0, 80)}`);
    } catch (error) {
      results.push({
        ...source,
        evidence: "unavailable",
        error: error.name,
        capturedAt: new Date().toISOString(),
      });
      console.log(`${source.id}: unavailable (${error.name})`);
    }
    await context.close();
    await writeFile(
      `${output}/sources.json`,
      `${JSON.stringify(results, null, 2)}\n`,
    );
  }
} finally {
  await browser.close();
}
