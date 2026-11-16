import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { guides } from "../src/help/content";
const evidence = "../../docs/platform/reports/X1-evidence";
mkdirSync(evidence, { recursive: true });
const credentials = Object.fromEntries(readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
  .split("\n").filter(line => line.includes("=")).map(line => {
    const index = line.indexOf("=");
    return [line.slice(0, index), line.slice(index + 1).replace(/^["']|["']$/g, "")];
  }));
test.afterEach(async ({ context }) => {
  await context.request.post("/api/auth/logout", { headers: { Origin: "http://127.0.0.1:13110" } }).catch(() => undefined);
});
async function login(context: BrowserContext, page: Page, role = "head") {
  await context.route(/^https?:\/\//, route => new URL(route.request().url()).hostname === "127.0.0.1" ? route.continue() : route.abort());
  // Keep stand preferences unchanged; onboarding is unrelated to recovery tests.
  await context.route("**/api/v3/me", async route => {
    const response = await route.fetch();
    if (!response.ok()) { await route.fulfill({ response }); return; }
    const data = await response.json();
    data.prefs.help_progress = Object.fromEntries(["shell", ...guides.map(guide => guide.id)].map(id => [`${id}-v1`, "done"]));
    await route.fulfill({ response, json: data });
  });
  await context.route("**/api/v3/me/prefs", route => route.request().method() === "PUT"
    ? route.fulfill({ json: route.request().postDataJSON() }) : route.continue());
  const response = await context.request.post("/api/auth/local/login", {
    headers: { Origin: "http://127.0.0.1:13110" }, data: { login: `stand-${role}`, password: credentials[`STAND_${role.toUpperCase()}_PASSWORD`] },
  });
  expect(response.status()).toBe(200);
  await page.goto("/home");
  await expect(page.getByRole("navigation", { name: s.navigation })).toBeVisible();
}
async function go(page: Page, section: keyof typeof s.sections) {
  await (section === "settings" ? page : page.getByRole("navigation", { name: s.navigation }))
    .getByRole("link", { name: s.sections[section], exact: true }).first().click();
}
test("each lazy section survives its first JS 502", async ({ page, context }) => {
  await login(context, page);
  const failed = new Set<string>(), retried = new Set<string>();
  const errors: string[] = [];
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
  const manifest = JSON.parse(readFileSync("/tmp/codex-X1-build/.vite/manifest.json", "utf8")) as Record<string, { file: string }>;
  const targets = new Set(Object.entries(manifest).filter(([key]) => key.startsWith("src/sections/") && key.endsWith(".tsx") &&
    !key.endsWith("/TaskDetails.tsx") && !key.endsWith("/Packaging.tsx")).map(([, value]) => "/" + value.file));
  await page.route(/\/assets\/.*\.js(?:\?.*)?$/, async route => {
    const path = new URL(route.request().url()).pathname;
    if (targets.has(path) && !failed.has(path)) { failed.add(path); await route.fulfill({ status: 502, contentType: "text/javascript", body: "" }); }
    else { if (failed.has(path)) retried.add(path); await route.continue(); }
  });
  for (const section of ["products", "sales", "finance", "tasks", "tables", "reports", "factory", "editor", "feedback", "supply", "new-products", "team", "settings", "autopilot", "insights"] as const) {
    console.log("X1 section:", section);
    await go(page, section);
    await expect(page.getByRole("navigation", { name: s.navigation })).toBeVisible();
    // Wait until the chunk's second network attempt has settled before the next screen.
    await page.waitForTimeout(1700);
    if (section === "tables") {
      const table = page.locator("main .p23-route:not([hidden]) .p89-open").first();
      await expect(table).toBeVisible();
      await table.click();
      await expect(page).toHaveURL(/\/tables\/.+/);
      await page.waitForTimeout(2200);
    }
    const visibleError = page.locator("main .p23-route:not([hidden])").getByText("Не удалось загрузить раздел", { exact: true });
    if (await visibleError.count()) console.log("X1 diagnostic:", JSON.stringify({ section, failed: [...failed], errors }));
    await expect(visibleError).toHaveCount(0);
  }
  writeFileSync(`${evidence}/chunks.json`, JSON.stringify({ failed: [...failed], retried: [...retried] }, null, 2));
  expect(failed.size).toBeGreaterThanOrEqual(10);
  expect([...failed].filter(path => !retried.has(path))).toEqual([]);
});
test("persistent JS 502 preserves menu and offers recovery", async ({ page, context }) => {
  await login(context, page);
  await page.route(/\/assets\/Supply-[^/]+\.js(?:\?.*)?$/, route => route.fulfill({ status: 502, contentType: "text/javascript", body: "" }));
  await go(page, "supply");
  await expect(page.getByText("Не удалось загрузить раздел", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Обновить страницу", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: s.navigation })).toBeVisible();
  const axe = [];
  for (const theme of ["light", "dark"]) {
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(({ theme, density }) => { document.documentElement.dataset.theme = theme; document.documentElement.dataset.density = density; }, { theme, density });
      const result = await new AxeBuilder({ page }).analyze();
      axe.push({ theme, density, violations: result.violations });
    }
  }
  writeFileSync(`${evidence}/axe.json`, JSON.stringify(axe, null, 2));
  expect(axe.flatMap(row => row.violations)).toEqual([]);
  for (const width of [1440, 1920, 390]) {
    await page.evaluate(theme => { document.documentElement.dataset.theme = theme; document.documentElement.dataset.density = "comfort"; }, width === 1920 ? "dark" : "light");
    await page.setViewportSize({ width, height: 1000 });
    await page.screenshot({ path: `${evidence}/error-${width}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await go(page, "products");
  await expect(page.locator("main .p23-route:not([hidden])").getByText("Не удалось загрузить раздел", { exact: true })).toHaveCount(0);
  await page.screenshot({ path: `${evidence}/recovered-products-1440.png`, fullPage: true });
});
for (const role of ["head", "manager", "designer"]) test(`${role}: live shell and cached navigation`, async ({ page, context }) => {
  await login(context, page, role);
  await go(page, "products");
  await page.waitForTimeout(1200);
  await go(page, "tasks");
  await page.waitForTimeout(800);
  // Measure the browser's navigation and paint, excluding Playwright's locator
  // actionability checks and transport latency between the runner and Chromium.
  const elapsed = await page.evaluate(async () => {
    const started = performance.now();
    document.querySelector<HTMLAnchorElement>('nav a[href="/products"]')!.click();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return performance.now() - started;
  });
  await expect(page.getByRole("navigation", { name: s.navigation })).toBeVisible();
  await expect(page).toHaveURL(/\/products$/);
  writeFileSync(`${evidence}/${role}-navigation.json`, JSON.stringify({ elapsed_ms: elapsed }));
  expect(elapsed).toBeLessThan(200);
});
