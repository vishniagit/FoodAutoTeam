import { preview } from "vite";
import { chromium } from "@playwright/test";
import { mkdir, writeFile, readdir, stat } from "node:fs/promises";
import { resolve } from "node:path";
const output = resolve("../../docs/platform/reports/P1-images");
// Evidence must describe the current source, rather than an older dist.
async function newestInput(directory) {
  let newest = 0;
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = `${directory}/${entry.name}`;
    if (entry.isDirectory()) newest = Math.max(newest, await newestInput(path));
    else if (
      /\.(tsx?|css|json|webp|woff2|svg|png)$/.test(path) &&
      !path.includes(".test.")
    )
      newest = Math.max(newest, (await stat(path)).mtimeMs);
  }
  return newest;
}
if ((await newestInput("src")) > (await stat("dist/index.html")).mtimeMs)
  throw Error(
    "Source changed after build; rebuild before capturing review evidence.",
  );
const server = await preview({
  plugins: [
    {
      name: "review-collage-origin",
      configurePreviewServer(server) {
        server.middlewares.use((req, res, next) => {
          if (req.url !== "/__p1_collage__") return next();
          res.setHeader("Content-Type", "text/html; charset=utf-8");
          res.end(
            '<!doctype html><html lang="ru"><title>Сравнение плотностей</title></html>',
          );
        });
      },
    },
  ],
  preview: { host: "127.0.0.1", port: 13115, strictPort: true },
});
const browser = await chromium.launch();
await mkdir(output, { recursive: true });
const catalog = [];
async function ready(page, screen) {
  await page.locator(`[data-screen=${screen}]`).waitFor();
  await page.evaluate(() => document.fonts.ready);
  if (screen !== "products") await page.locator(".chart svg").first().waitFor();
  await page.locator("img").evaluateAll(async (els) =>
    Promise.all(
      els.map(async (img) => {
        img.loading = "eager";
        await img.decode().catch(() => {});
      }),
    ),
  );
  await page.waitForTimeout(240);
}
async function capture(page, screen, opts, name) {
  await page.setViewportSize({ width: Number(opts.width), height: 1000 });
  await page.goto(
    `http://127.0.0.1:13115/lab/screens/${screen}?${new URLSearchParams(opts)}`,
  );
  await ready(page, screen);
  await page.screenshot({
    path: `${output}/${name}.png`,
    animations: "disabled",
  });
  await page.screenshot({
    path: `${output}/${name}-full.png`,
    fullPage: true,
    animations: "disabled",
  });
  catalog.push({
    file: name + ".png",
    full: name + "-full.png",
    screen,
    ...opts,
  });
}
try {
  const context = await browser.newContext();
  const page = await context.newPage();
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"])
      for (const accent of theme === "light"
        ? [
            "green",
            "blue",
            "indigo",
            "violet",
            "pink",
            "orange",
            "teal",
            "graphite",
          ]
        : ["blue", "pink", "orange"])
        for (const width of [1440, 1920])
          for (const screen of ["day", "products"])
            await capture(
              page,
              screen,
              {
                theme,
                direction,
                accent,
                width: String(width),
                density: "comfort",
              },
              `iteration3-accent-${accent}-${screen}-${direction}-${theme}-${width}`,
            );
  for (const direction of ["a", "b"])
    for (const density of ["compact", "comfort", "spacious"])
      for (const width of [1440, 1920])
        for (const screen of ["day", "products", "pnl"])
          await capture(
            page,
            screen,
            {
              theme: "light",
              direction,
              accent: "green",
              width: String(width),
              density,
            },
            `iteration3-density-${density}-${screen}-${direction}-light-${width}`,
          );
  for (const direction of ["a", "b"])
    for (const theme of ["light", "dark"])
      for (const accent of ["pink", "orange"]) {
        await page.setViewportSize({ width: 1440, height: 1000 });
        await page.goto(
          `http://127.0.0.1:13115/lab/screens/products?direction=${direction}&theme=${theme}&accent=${accent}&density=comfort`,
        );
        await ready(page, "products");
        await page.getByRole("button", { name: /Профиль и настройки/ }).click();
        await page
          .getByRole("dialog", { name: "Профиль и настройки" })
          .waitFor();
        const file = `iteration3-profile-${accent}-${direction}-${theme}-1440.png`;
        await page.screenshot({
          path: `${output}/${file}`,
          animations: "disabled",
        });
        catalog.push({ file, screen: "profile", theme, direction, accent });
        await page.keyboard.press("Escape");
      }
  await context.close();
  for (const direction of ["a", "b"])
    for (const screen of ["day", "products", "pnl"]) {
      const context = await browser.newContext({
        reducedMotion: "reduce",
        viewport: { width: 4320, height: 1064 },
      });
      const page = await context.newPage();
      const labels = {
        compact: "Компактный",
        comfort: "Комфорт",
        spacious: "Просторный",
      };
      await page.goto("http://127.0.0.1:13115/__p1_collage__");
      await page.setContent(
        `<html lang="ru"><head><title>Плотности SlimTeam</title><style>body{margin:0;display:grid;grid-template-columns:repeat(3,1440px);font:24px Arial;background:white;color:black}header{height:64px;display:flex;align-items:center;justify-content:center}iframe{width:1440px;height:1000px;border:0;display:block}</style></head><body>${Object.entries(
          labels,
        )
          .map(
            ([density, label]) =>
              `<section><header>${label} · ${direction.toUpperCase()} · 1440×1000</header><iframe title="${label}" src="http://127.0.0.1:13115/lab/screens/${screen}?direction=${direction}&theme=light&accent=green&density=${density}"></iframe></section>`,
          )
          .join("")}</body></html>`,
      );
      await page.waitForFunction(
        () =>
          document.querySelectorAll("iframe").length === 3 &&
          [...document.querySelectorAll("iframe")].every((f) =>
            f.contentDocument?.querySelector("[data-screen]"),
          ),
      );
      for (const frame of page.frames().slice(1)) await ready(frame, screen);
      const file = `iteration3-density-collage-${screen}-${direction}.png`;
      await page.screenshot({
        path: `${output}/${file}`,
        animations: "disabled",
      });
      catalog.push({
        file,
        screen,
        kind: "collage",
        direction,
        width: 4320,
        height: 1064,
      });
      await context.close();
    }
  await writeFile(
    resolve("../../docs/platform/reports/P1-iteration3-captures.json"),
    JSON.stringify(catalog, null, 2) + "\n",
  );
  console.log(
    `${catalog.length} review groups: 88 accent pairs, 36 density pairs, 8 profiles, 6 collages.`,
  );
} finally {
  await browser.close();
  await new Promise((done) => server.httpServer.close(done));
}
