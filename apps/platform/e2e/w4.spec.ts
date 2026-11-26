import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { f } from "../src/sections/finance/copy";
import { f2 } from "../src/sections/finance/f2Copy";
import { inputCopy } from "../src/sections/finance/inputCopy";
import { p3 } from "../src/i18n/p3";
import { p24 } from "../src/i18n/p24";
import { f3 } from "../src/sections/autopilot/f3-copy";
import { ff } from "../src/sections/supply/fulfillment-copy";
import { charts } from "../src/i18n/charts";
import { p23 } from "../src/i18n/p23";
const require = createRequire(import.meta.url);
const { buttonTextOverflow } = require("../../../tools/ui-check/button-text.cjs");
const work = process.env.W4_WORK_DIR || "/tmp/codex-W4-work";
const evidence = work + "/evidence";
mkdirSync(evidence, { recursive: true });
const paths = ["home", "tasks", "products", "sales", "feedback", "finance", "supply", "tables", "reports", "factory", "editor", "new-products", "team", "autopilot", "settings"];

test.beforeAll(async ({ request }) => {
  await expect.poll(async () => {
    try { return (await request.get("/api/v3/me")).status(); }
    catch { return 0; }
  }, { timeout: 60000, message: "Temporary W4 API must finish migrations before acceptance" }).toBe(401);
});

async function setup(context: BrowserContext, role = "head") {
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname) && !["data:", "blob:"].includes(url.protocol)) return route.abort();
    if (url.pathname === "/api/v3/events") return route.fulfill({ contentType: "text/event-stream", body: ": W4 fixture\n\n" });
    return route.continue();
  });
  const response = await context.request.post("/api/auth/local/login", { data: { login: "stand-" + role, password: "fixture-only" } });
  expect(response.status()).toBe(200);
  const me = await (await context.request.get("/api/v3/me")).json();
  expect(me.tenant_id).toBe("pa1");
  expect((await context.request.put("/api/v3/me/prefs", { data: {
    ...me.prefs, theme: "light", density: "comfort", reduced_motion: true, open_tabs: [], screen_layouts: {},
    help_progress: Object.fromEntries(["shell", ...paths].map(id => [id + "-v1", "skipped"])),
    sales: { period: "2026-10", provider: "all", compare: "previous_period" },
  } })).status()).toBe(200);
}

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.locator("main#content")).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0);
  await page.waitForTimeout(200);
}

for (const role of ["manager", "designer"]) test(role + ": restricted finance and fulfillment stay inaccessible", async ({ context, page }) => {
  await setup(context, role);
  for (const path of ["/api/v3/pnl?months=2026-10", "/api/v3/supply/fulfillment"])
    expect((await context.request.get(path)).status()).toBe(403);
  await open(page, "/supply?tab=fulfillment");
  expect(await page.getByRole("heading", { name: ff.title }).count()).toBe(0);
  await open(page, "/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
});

test("F2 + F5 + P23: finance period, grouped tabs, signed journal export and closed month", async ({ context, page }) => {
  await setup(context);
  await open(page, "/finance?tab=pnl&months=2026-09,2026-10");
  await expect(page.getByTestId("finance")).toBeVisible();
  await expect(page.getByRole("tab", { name: f.tabs.pnl, exact: true })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Ещё: " + f2.groups.sources }).click();
  await page.getByRole("menuitem", { name: f.tabs.expenses, exact: true }).click();
  await expect(page.getByRole("tab", { name: f.tabs.expenses, exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL(/tab=expenses/);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: inputCopy.export, exact: true }).click();
  const download = await downloadPromise;
  await download.saveAs(evidence + "/expenses.xlsx");
  expect(download.suggestedFilename()).toContain("2026-10");
  await page.reload();
  await expect(page.getByRole("tab", { name: f.tabs.expenses, exact: true })).toHaveAttribute("aria-selected", "true");
  await open(page, "/finance?tab=pnl&month=2026-09");
  const active = page.locator(".p23-route:not([hidden])");
  await expect(active.getByText(f.closed, { exact: true }).first()).toBeVisible();
  expect(await active.locator('[aria-label^="' + f.edit + ':"]').count()).toBe(0);
  await active.getByRole("button", { name: f.close, exact: true }).click();
  await expect(page.getByRole("button", { name: f2.reopen, exact: true })).toBeVisible();
});

test("F1 + F1b + F4: fulfillment review, CAS and stock calculation", async ({ context, page }) => {
  await setup(context);
  await open(page, "/supply?tab=fulfillment");
  await page.getByRole("tab", { name: ff.kits, exact: true }).click();
  await expect(page.locator('[data-ff-code="A100"]')).toBeVisible();
  const data = await (await context.request.get("/api/v3/supply/fulfillment")).json();
  const kit = data.items.find((row: { code: string }) => row.code === "A100");
  expect(kit.available).toBe(7 + Math.floor(11646 / 4));
  const pending = data.items.find((row: { code: string }) => row.code === "MAYBE");
  const body = { items: [{ id: pending.id, version: pending.version, action: "confirm" }] };
  expect((await context.request.post("/api/v3/supply/fulfillment/review", { data: body })).status()).toBe(200);
  expect((await context.request.post("/api/v3/supply/fulfillment/review", { data: body })).status()).toBe(409);
  await page.reload();
  const history = await (await context.request.get("/api/v3/supply/fulfillment/" + pending.id + "/history")).json();
  expect(history.items.at(-1).after.status).toBe("confirmed_human");
  writeFileSync(evidence + "/fulfillment.json", JSON.stringify({ kit, history }, null, 2));
});

test("F3 + F5 + F6a: safe readable action, task confirmation and export", async ({ context, page }) => {
  await setup(context);
  await open(page, "/");
  await page.getByRole("button", { name: p3.openAction, exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Новое название W4", { exact: true })).toBeVisible();
  await expect(dialog.locator("pre")).toHaveCount(0);
  await expect(dialog.getByLabel(f3.reason, { exact: true })).toBeVisible();
  // Missing reason cannot change a self-authored draft.
  const detail = await (await context.request.get("/api/v3/actions/w4-action")).json();
  expect(detail.status).toBe("draft");
  const confirm = await context.request.post("/api/v3/actions/w4-action/confirm", { data: {version: detail.version} });
  expect(confirm.status()).toBe(422);
  await dialog.getByLabel(f3.reason, { exact: true }).fill("Проверены изменения карточки W4");
  const confirmed = page.waitForResponse(response => response.url().endsWith("/w4-action/confirm"));
  await dialog.getByRole("button", { name: p3.confirm, exact: true }).click();
  expect((await confirmed).status()).toBe(200);
  await open(page, "/tasks?scope=team");
  const file = await context.request.post("/api/v3/tasks/tools/export");
  expect(file.status()).toBe(200);
  writeFileSync(evidence + "/tasks.xlsx", await file.body());
  const task = page.locator('[data-task-id="w4-task-0"]');
  await expect(task).toBeVisible();
  await task.locator('button[data-action="status"]').dblclick();
  await task.getByRole("combobox").selectOption("done");
  await task.getByRole("button", {name: p24.save, exact: true}).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: p24.confirm, exact: true }).click();
  await expect.poll(async () => (await (await context.request.get("/api/v3/tasks/w4-task-0")).json()).status).toBe("done");
  const batches: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/task-batches")) batches.push(request.url());
  });
  for (const index of [1, 2])
    await page.getByRole("checkbox", { name: p24.select + ": Проверка карточки W4 " + (index + 1), exact: true }).check();
  await page.getByRole("button", { name: p24.status, exact: true }).click();
  const bulk = page.getByRole("dialog");
  await bulk.getByRole("combobox", { name: p24.target, exact: true }).click();
  await page.getByRole("option", { name: p3.statuses.done, exact: true }).click();
  expect(batches).toHaveLength(0);
  const saved = page.waitForResponse(response => response.url().endsWith("/task-batches"));
  await bulk.getByRole("button", { name: p24.confirm, exact: true }).click();
  expect((await saved).status()).toBe(200);
  expect(batches).toHaveLength(1);
  for (const index of [1, 2])
    expect((await (await context.request.get("/api/v3/tasks/w4-task-" + index)).json()).status).toBe("done");
});

test("F6b + F5 + P23: chart menu, exported period and point navigation", async ({ context, page }) => {
  await setup(context);
  await open(page, "/sales?tab=overview&period=2026-10");
  const chart = page.locator("figure.chart-figure").first();
  await expect(chart).toBeVisible();
  await chart.locator("summary[aria-label='" + charts.actions + "']").click();
  expect(await page.evaluate(buttonTextOverflow)).toEqual([]);
  const csvPromise = page.waitForEvent("download");
  await chart.getByRole("button", { name: charts.csv, exact: true }).click();
  const csv = await csvPromise;
  expect(csv.suggestedFilename()).toContain("2026-10");
  await csv.saveAs(evidence + "/chart.csv");
  const xlsxPromise = page.waitForEvent("download");
  await chart.getByRole("button", { name: charts.xlsx, exact: true }).click();
  await (await xlsxPromise).saveAs(evidence + "/chart.xlsx");
  await expect(chart.getByRole("alert")).toHaveCount(0);
  const settings = chart.getByRole("button", { name: charts.settings, exact: true });
  await settings.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: charts.close, exact: true }).click();
  await chart.getByRole("img").focus();
  await chart.getByRole("img").press("ArrowRight");
  await chart.getByRole("img").press("Enter");
  await expect(page.locator("main#content")).toBeVisible();
});

test("P23: block layout persists and help opens after merged section headers", async ({ context, page }) => {
  await setup(context);
  await open(page, "/");
  const customize = page.getByRole("button", { name: p23.configure, exact: true });
  await expect(customize).toBeVisible();
  await customize.click();
  const summary = page.locator('[data-layout="home"] [data-block="summary"]');
  // H17: collapsing is a block action; the block keeps only its header card.
  await summary.getByRole("button", { name: /^Свернуть:/ }).click();
  await expect(summary.first()).toHaveAttribute("data-collapsed", "true");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(summary.first()).toHaveAttribute("data-collapsed", "true");
  await expect(summary.first().getByRole("button", { name: /^Развернуть:/ })).toBeVisible();
  await page.getByRole("button", { name: /^Справка по разделу:/ }).click();
  await expect(page.getByTestId("help-article")).toBeVisible();
});

test("all sections: axe, one heading and ui-check in light/dark at 1440/390", async ({ context, page }) => {
  test.setTimeout(600000);
  await setup(context);
  const results: unknown[] = [], errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  for (const path of paths) {
    await open(page, path === "home" ? "/" : "/" + path);
    for (const theme of ["light", "dark"]) for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(theme => { document.documentElement.dataset.theme = theme; }, theme);
      await page.waitForTimeout(150);
      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
      const buttons = await page.evaluate(buttonTextOverflow);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
      const headings = await page.getByRole("heading", { level: 1 }).count();
      results.push({ path, theme, width, overflow, headings, buttons, violations: axe.violations.map(v => ({id: v.id, nodes: v.nodes.map(n => n.target)})) });
      writeFileSync(evidence + "/ui-check.json", JSON.stringify({ results, errors }, null, 2));
      if ((theme === "light" && width === 1440) || (theme === "dark" && width === 390))
        await page.screenshot({ path: evidence + "/" + path + "-" + theme + "-" + width + ".png" });
      expect.soft(axe.violations, path + " " + theme + " " + width).toEqual([]);
      expect.soft(overflow, path + " overflow " + width).toBe(false);
      expect.soft(headings, path + " h1").toBe(1);
      expect.soft(buttons, path + " button text " + width).toEqual([]);
    }
  }
  expect(errors).toEqual([]);
});

test("cached navigation and 1920 layout retain their budget after integration", async ({ context, page }) => {
  await setup(context);
  const start = Date.now();
  await open(page, "/home");
  const entry = Date.now() - start;
  await page.getByRole("link", {name: "Товары", exact: true}).click();
  await expect(page.locator(".p23-route:not([hidden]) .products-page")).toBeVisible();
  await page.getByRole("link", {name: "Мой день", exact: true}).click();
  await expect(page.locator('.p23-route:not([hidden]) [data-layout="home"]')).toBeVisible();
  const cached = await page.evaluate(async () => {
    const start = performance.now();
    (document.querySelector('a[href="/products"]') as HTMLElement).click();
    while (!document.querySelector(".p23-route:not([hidden]) .products-page")) {
      if (performance.now() - start > 5000) throw new Error("Cached route did not open");
      await new Promise(requestAnimationFrame);
    }
    return performance.now() - start;
  });
  await page.setViewportSize({width: 1920, height: 1080});
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  writeFileSync(evidence + "/performance.json", JSON.stringify({fresh_browser_entry_ms: entry, cached_navigation_ms: cached, width: 1920, overflow, api: "warm synthetic SQLite"}, null, 2));
  await page.screenshot({path: evidence + "/products-light-1920.png"});
  expect(overflow).toBe(false);
  expect(cached).toBeLessThan(200);
  expect(entry).toBeLessThan(2000);
});
