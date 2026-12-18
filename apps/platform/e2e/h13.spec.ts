import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
const evidence = "/tmp/codex-H13-work/evidence";
mkdirSync(evidence, { recursive: true });
const origin = "http://127.0.0.1:13176";
test.beforeAll(async ({ request }) => {
  await expect.poll(async () => {
    try { return (await request.get("/api/v3/me")).status(); }
    catch { return 0; }
  }, { timeout: 60000 }).toBe(401);
});
async function setup(context: BrowserContext, role: string) {
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname) && !["data:", "blob:"].includes(url.protocol)) return route.abort();
    
    return route.continue();
  });
  expect((await context.request.post("/api/auth/local/login", { headers: { Origin: origin }, data: { login: "stand-"+role, password: fixturePassword() } })).status()).toBe(200);
  const me = await (await context.request.get("/api/v3/me")).json();
  expect((await context.request.put("/api/v3/me/prefs", { headers: { Origin: origin }, data: { ...me.prefs, theme: "light", density: "comfort", reduced_motion: true, open_tabs: [], screen_layouts: {}, help_progress: Object.fromEntries(["shell", "home", "insights"].map(id => [id+"-v1", "skipped"])) } })).status()).toBe(200);
}
async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.locator("main#content")).toBeVisible();
  await expect(page.getByTestId("insights")).toBeVisible();
  await expect(page.locator("[data-insight]").first()).toBeVisible();
}
for (const role of ["head", "manager", "designer"]) test(role+": real copy, detail, task, home, financial ACL", async ({ context, page }) => {
  await setup(context, role);
  await open(page, "/insights");
  await expect(page.getByRole("heading", { name: "Выросло", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Упало", exact: true })).toBeVisible();
  const view = await (await context.request.get("/api/v3/insights")).json();
  expect(view.monetary).toBe(role === "head");
  if (role !== "head") {
    expect(JSON.stringify(view)).not.toContain("revenue_operational");
    await expect(page.getByText("Изменения в штуках", { exact: false })).toBeVisible();
  }
  await page.locator("[data-insight] .insight-product-open").first().click();
  const inspector = page.getByRole("dialog");
  await expect(inspector.getByRole("heading", { name: /Продажи по дням/ })).toBeVisible();
  await expect(inspector.locator(".chart-figure svg").first()).toBeVisible();
  await expect(inspector.getByText("Разложение изменения", { exact: true })).toBeVisible();
  await expect(inspector.getByRole("button", { name: "Объяснить", exact: true })).toBeDisabled();
  if (role === "head") await page.screenshot({ path: evidence+"/head-detail-1440.png" });
  if (role !== "designer") {
    await inspector.getByRole("button", { name: "Создать задачу", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Создать задачу", exact: true });
    await dialog.getByLabel("Название задачи", { exact: true }).fill("H13: проверить изменение продаж");
    await dialog.getByLabel("Срок", { exact: true }).fill("20.11.2026");
    const created = page.waitForResponse(r => r.url().endsWith("/api/v3/tasks") && r.request().method() === "POST");
    await dialog.getByRole("button", { name: "Создать", exact: true }).click();
    const response = await created;
    expect(response.status()).toBe(201);
    expect(response.request().postDataJSON().sku_id).toBeTruthy();
  }
  await page.goto("/home");
  await expect(page.getByRole("heading", { name: "Главные изменения", exact: true })).toBeVisible();
  await expect(page.locator(".insight-home-row").first()).toBeVisible();
  expect(await page.locator(".insight-home-row").count()).toBeLessThanOrEqual(6);
  if (role === "head") await page.screenshot({ path: evidence+"/head-home-1440.png" });
  await page.getByRole("button", { name: "Все подсказки", exact: true }).click();
  await expect(page.getByTestId("insights")).toBeVisible();
  await page.getByRole("tab", { name: "Что ещё можно анализировать", exact: true }).click();
  await expect(page.getByRole("heading", { name: "ABC/XYZ", exact: true })).toBeVisible();
});

test("accessibility: themes, densities, widths, inspector and cached navigation", async ({ context, page }) => {
  await setup(context, "head");
  const findings: unknown[] = [];
  for (const theme of ["light", "dark"]) for (const density of ["comfort", "compact", "spacious"]) {
    await context.route("**/api/v3/me", async route => {
      const response = await route.fetch(); const me = await response.json();
      await route.fulfill({ response, json: { ...me, prefs: { ...me.prefs, theme, density } } });
    });
    await open(page, "/insights");
    await page.waitForTimeout(300);
    const result = await new AxeBuilder({ page }).analyze();
    findings.push({ theme, density, violations: result.violations });
    expect(result.violations).toEqual([]);
    if (density === "comfort") for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({ path: evidence+`/head-insights-${theme}-${width}.png` });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await context.unroute("**/api/v3/me");
  }
  await page.locator("[data-insight] .insight-product-open").first().click();
  await expect(page.getByRole("heading", { name: /Продажи по дням/ })).toBeVisible();
  const result = await new AxeBuilder({ page }).analyze();
  findings.push({ inspector: true, violations: result.violations });
  expect(result.violations).toEqual([]);
  writeFileSync(evidence+"/axe.json", JSON.stringify(findings, null, 2));
  await page.getByRole("button", { name: "Закрыть", exact: true }).last().click();
  await page.getByRole("link", { name: "Мой день", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Главные изменения", exact: true })).toBeVisible();
  const elapsed = await page.evaluate(async () => {
    const start = performance.now();
    (document.querySelector('a[href="/insights"]') as HTMLAnchorElement).click();
    for (let i=0; i<60; i++) {
      await new Promise(requestAnimationFrame);
      const el = document.querySelector('[data-testid="insights"]');
      if (el && !el.closest('[hidden]')) return performance.now()-start;
    }
    return 1000;
  });
  writeFileSync(evidence+"/cached-navigation.json", JSON.stringify({ milliseconds: elapsed }));
  expect(elapsed).toBeLessThan(200);
  await page.goto("/lab/screens/day");
  await expect(page.locator(".skeleton")).toHaveCount(0);
  await page.screenshot({ path: evidence+"/p1-day-1440.png" });
});
