// Synthetic U7 stand only. External requests are blocked.
import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import path from "node:path";
import fs from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
const { chromium } = await import(
  pathToFileURL(path.join(process.env.PW, "index.mjs"))
);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const origin = "http://127.0.0.1:13174";
const out = path.resolve(
  __dirname,
  "../../..",
  "docs/platform/reports/U7-shots",
);
(async () => {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({
    executablePath: process.env.CH,
    args: ["--no-sandbox", "--js-flags=--max-old-space-size=192"],
  });
  try {
    for (const [name, route, width, theme] of [
      ["registry", "/products", 1440, "light"],
      ["off", "/products?status=off", 1440, "dark"],
      ["product", "/products/t1-paused", 390, "light"],
      ["insights", "/insights", 390, "dark"],
    ]) {
      if (process.env.NAMES && !process.env.NAMES.split(",").includes(name)) continue;
      const context = await browser.newContext({
        locale: "ru-RU",
        viewport: { width, height: 960 },
        serviceWorkers: "block",
        reducedMotion: "reduce",
      });
      await context.route("**/*", (route) =>
        new URL(route.request().url()).origin === origin
          ? route.continue()
          : route.abort(),
      );
      const login = await context.request.post(
        origin + "/api/auth/local/login",
        {
          headers: { Origin: origin },
          data: { login: "t1-head", password: fixturePassword() },
        },
      );
      if (!login.ok()) throw Error(await login.text());
      const me = await (
        await context.request.get(origin + "/api/v3/me")
      ).json();
      await context.request.put(origin + "/api/v3/me/prefs", {
        headers: { Origin: origin },
        data: {
          ...me.prefs,
          theme,
          accent: "graphite",
          products: {
            ...me.prefs.products,
            current: { name: "Все товары", filters: { status: "active" } },
          },
          help_progress: { "shell-v1": "skipped", "products-v1": "skipped" },
        },
      });
      const page = await context.newPage();
      await page.goto(origin + route);
      await page.locator("main h1").waitFor();
      await page.waitForTimeout(1600);
      if (name === "off") await page.locator(".data-table .table-scroll").evaluate(el => { el.scrollLeft = el.scrollWidth; });
      await page.screenshot({
        path: path.join(out, `${process.env.PHASE || "after"}-${name}.png`),
      });
      if (process.env.PHASE === "after" && name === "product") {
        await page
          .getByRole("button", { name: "Продлить паузу", exact: true })
          .click();
        await page.getByRole("dialog", { name: "Отключить товар" }).waitFor();
        await page.getByLabel("Комментарий", { exact: true }).waitFor();
        await page.screenshot({
          path: path.join(out, "after-dialog-mobile.png"),
        });
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
})();
