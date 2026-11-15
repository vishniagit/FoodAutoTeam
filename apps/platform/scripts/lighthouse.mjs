import { preview } from "vite";
import lighthouse from "lighthouse";
import { chromium } from "@playwright/test";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import { resolve } from "node:path";
const output = resolve("../../artifacts/platform");
const reports = resolve("../../docs/platform/reports");
await mkdir(output, { recursive: true });
const server = await preview({
  preview: { host: "127.0.0.1", port: 13113, strictPort: true },
});
const browser = await chromium.launch({
  args: [
    "--remote-debugging-address=127.0.0.1",
    "--remote-debugging-port=13114",
  ],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  const start = performance.now();
  await page.goto("http://127.0.0.1:13113/lab");
  await page
    .getByRole("heading", { name: "10 рабочих сценариев", exact: true })
    .waitFor();
  await page.evaluate(() => document.fonts.ready);
  const labReadyMs = performance.now() - start;
  // All scripts actually requested for the first viewport, including its lazy route.
  // Separate worker precache is excluded: it is an install-time background download.
  const initialScripts = await page.evaluate(() =>
    performance
      .getEntriesByType("resource")
      .filter(
        (e) =>
          ["script", "link"].includes(e.initiatorType) &&
          new URL(e.name).pathname.endsWith(".js"),
      )
      .map((e) => new URL(e.name).pathname),
  );
  const routes = [
    ["products", "Товары"],
    ["tasks", "Задачи"],
    ["day", "Мой день"],
    ["sales", "Продажи"],
    ["reports", "Конструктор отчётов"],
  ];
  for (const [path] of routes) {
    await page.locator(`nav a[href="/lab/screens/${path}"]`).click();
    await page.locator(`[data-screen="${path}"]`).waitFor();
    if (["sales", "reports"].includes(path))
      await page.locator(".chart svg").waitFor();
  }
  const transitions = [];
  for (const [path, title] of routes) {
    const milliseconds = await page.evaluate(
      async ({ path, title }) => {
        const start = performance.now();
        document.querySelector(`nav a[href="/lab/screens/${path}"]`).click();
        for (let i = 0; i < 60; i++) {
          await new Promise(requestAnimationFrame);
          if (
            document.querySelector("main h1")?.textContent === title &&
            document.querySelector(`[data-screen="${path}"]`) &&
            (path !== "tasks" ||
              document.querySelector(".virtual-task-row .task-line"))
          ) {
            await new Promise(requestAnimationFrame);
            return performance.now() - start;
          }
        }
        throw Error("Navigation did not settle");
      },
      { path, title },
    );
    transitions.push({ screen: path, milliseconds });
  }
  await page.goto("http://127.0.0.1:13113/lab/screens/sales");
  await page.locator(".chart svg").waitFor();
  await page.evaluate(() => {
    const entries = [];
    Reflect.set(window, "p1Timing", entries);
    const observer = new PerformanceObserver((list) => {
      for (const e of list.getEntries())
        if (e.interactionId)
          entries.push({
            interactionId: e.interactionId,
            duration: e.duration,
            inputDelay: e.processingStart - e.startTime,
          });
    });
    observer.observe({ type: "event", buffered: true, durationThreshold: 16 });
    Reflect.set(window, "p1TimingObserver", observer);
  });
  for (const month of [
    "15.09–14.10",
    "15.10–13.11",
    "15.09–14.10",
    "15.10–13.11",
  ]) {
    await page.getByRole("combobox", { name: "Период", exact: true }).click();
    await page.getByRole("option", { name: month, exact: true }).click();
  }
  await page.getByRole("button", { name: "Тёмная тема", exact: true }).click();
  await page.getByRole("button", { name: "Светлая тема", exact: true }).click();
  await page.keyboard.press("Control+k");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  const events = await page.evaluate(() => Reflect.get(window, "p1Timing"));
  const interactionMap = new Map();
  for (const event of events)
    interactionMap.set(
      event.interactionId,
      Math.max(interactionMap.get(event.interactionId) ?? 0, event.duration),
    );
  const inpUpperBoundMs = Math.max(16, ...interactionMap.values());
  const manifest = JSON.parse(await readFile("dist/.vite/manifest.json"));
  const visited = new Set();
  async function walk(key) {
    if (visited.has(key)) return 0;
    visited.add(key);
    const chunk = manifest[key];
    let bytes = gzipSync(await readFile(`dist/${chunk.file}`)).length;
    for (const dependency of chunk.imports ?? [])
      bytes += await walk(dependency);
    return bytes;
  }
  const entry = Object.keys(manifest).find((k) => manifest[k].isEntry);
  const initialShellGzipBytes = await walk(entry);
  const viewportFiles = new Set([
    ...initialScripts,
    ...[...visited].map((key) => `/${manifest[key].file}`),
  ]);
  let initialViewportGzipBytes = 0;
  for (const path of viewportFiles)
    initialViewportGzipBytes += gzipSync(await readFile(`dist${path}`)).length;

  const audits = [];
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"]) {
      const result = await lighthouse(
        `http://127.0.0.1:13113/lab?theme=${theme}&direction=${direction}`,
        {
          port: 13114,
          output: "html",
          logLevel: "error",
          onlyCategories: ["performance", "accessibility", "best-practices"],
          formFactor: "desktop",
          screenEmulation: {
            mobile: false,
            width: 1440,
            height: 1000,
            deviceScaleFactor: 1,
            disabled: false,
          },
          throttlingMethod: "provided",
        },
      );
      if (!result) throw Error("Lighthouse returned no report");
      const lhr = result.lhr;
      await writeFile(
        `${output}/P1-lighthouse-${direction}-${theme}.json`,
        JSON.stringify(lhr, null, 2),
      );
      await writeFile(
        `${output}/P1-lighthouse-${direction}-${theme}.html`,
        result.report,
      );
      audits.push({
        direction,
        theme,
        lighthouseVersion: lhr.lighthouseVersion,
        categories: Object.fromEntries(
          Object.entries(lhr.categories).map(([key, value]) => [
            key,
            value.score,
          ]),
        ),
        firstContentfulPaintMs:
          lhr.audits["first-contentful-paint"].numericValue,
        largestContentfulPaintMs:
          lhr.audits["largest-contentful-paint"].numericValue,
        totalBlockingTimeMs: lhr.audits["total-blocking-time"].numericValue,
        cumulativeLayoutShift:
          lhr.audits["cumulative-layout-shift"].numericValue,
        failedAudits: Object.values(lhr.audits)
          .filter((a) => a.score !== null && a.score < 1)
          .map((a) => ({ id: a.id, score: a.score, title: a.title })),
      });
    }
  const summary = {
    measuredAt: new Date().toISOString(),
    dataSource:
      "Provided 2026-11-14 tenant demo snapshot; static same-origin model.json loaded separately from JS",
    environment:
      "Local production preview, desktop 1440, headless Chromium, provided network/CPU (no throttling), real tenant-demo snapshot. Lab metrics; field INP requires real users after deployment.",
    labReadyMs,
    initialShellGzipBytes,
    initialViewportGzipBytes,
    initialScripts: [...viewportFiles],
    initialShellModules: [...visited],
    transitions,
    inp: {
      upperBoundMs: inpUpperBoundMs,
      observedInteractions: interactionMap.size,
      eventCount: events.length,
      method:
        "EventTiming durationThreshold=16; maximum interaction duration for a short <50-interaction sample; no recorded event means <16ms, not a measured zero.",
      events,
    },
    audits,
    pwaNote:
      "Lighthouse 13 has no PWA category. Chromium installability, manifest and offline are separate Playwright assertions.",
  };
  await writeFile(
    `${reports}/P1-performance.json`,
    JSON.stringify(summary, null, 2) + "\n",
  );
  await writeFile(
    `${output}/P1-performance.json`,
    JSON.stringify(summary, null, 2) + "\n",
  );
  console.log(
    JSON.stringify(
      { ...summary, inp: { ...summary.inp, events: undefined } },
      null,
      2,
    ),
  );
  if (
    audits.some(
      (a) =>
        Object.values(a.categories).some((v) => v < 0.95) ||
        a.largestContentfulPaintMs >= 1500 ||
        a.cumulativeLayoutShift >= 0.05,
    ) ||
    inpUpperBoundMs >= 150 ||
    initialViewportGzipBytes >= 250000 ||
    labReadyMs >= 2000 ||
    transitions.some((t) => t.milliseconds >= 200)
  )
    process.exitCode = 1;
} finally {
  await browser.close();
  await new Promise((done, reject) =>
    server.httpServer.close((error) => (error ? reject(error) : done())),
  );
}
