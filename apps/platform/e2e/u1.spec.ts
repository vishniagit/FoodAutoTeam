import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { unitSync as t } from "../src/sections/finance/unit-sync-copy";
import { ff } from "../src/sections/supply/fulfillment-copy";

const work = "/tmp/codex-U1-work";
const evidence = resolve("../../docs/platform/reports/U1-evidence");
const fixture = JSON.parse(readFileSync(`${work}/fixture.json`, "utf8"));
const headers = { Origin: "http://127.0.0.1:13164" };
mkdirSync(evidence, { recursive: true });
test.beforeEach(async ({ context }) => {
  await context.route("**/*", route => new URL(route.request().url()).hostname === "127.0.0.1" ? route.continue() : route.abort());
});
async function login(context: BrowserContext, role: string) {
  const response = await context.request.post("/api/auth/local/login", { headers, data: fixture.accounts[role] });
  expect(response.status()).toBe(200);
  await prefs(context, "light", "comfort");
}
async function prefs(context: BrowserContext, theme: string, density: string) {
  const me = await (await context.request.get("/api/v3/me")).json();
  const response = await context.request.put("/api/v3/me/prefs", { headers, data: { ...me.prefs, theme, density,
    help_progress: { "shell-v1": "skipped", "supply-v1": "skipped", "finance-v1": "skipped", "settings-v1": "skipped" } } });
  expect(response.status()).toBe(200);
}
async function screen(page: Page, kind: string) {
  await page.goto(kind === "matching" ? "/supply?tab=fulfillment" : kind === "sync" ? "/settings/synchronizations" : "/finance?tab=unit&months=2026-10");
  if (kind === "matching") {
    await page.getByRole("tab", { name: t.articles, exact: true }).click();
    await expect(page.locator(".ff-decision").first()).toBeVisible();
  } else if (kind === "sync") await expect(page.getByRole("heading", { name: "ЮНИТ ОБЩИЙ", exact: true })).toBeVisible();
  else await expect(page.getByText(t.plan, { exact: true }).first()).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0);
}

for (const kind of ["matching", "sync", "unit"]) test(`руководитель: ${kind}, размеры и доступность`, async ({ page, context }) => {
  await login(context, "head");
  const audits: unknown[] = [];
  {
    for (const theme of ["light", "dark"]) for (const density of ["comfort", "compact", "spacious"]) {
      await prefs(context, theme, density); await screen(page, kind);
      const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      audits.push({ kind, theme, density, violations: audit.violations.map(v => ({ id: v.id, impact: v.impact, targets: v.nodes.map(n => n.target) })) });
      writeFileSync(`${evidence}/accessibility-${kind}.json`, JSON.stringify(audits, null, 2));
      expect(audit.violations).toEqual([]);
      if (density === "comfort") await page.screenshot({ path: `${evidence}/${kind}-1440-${theme}.png` });
    }
    await prefs(context, "light", "comfort");
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 }); await screen(page, kind);
      await page.screenshot({ path: `${evidence}/${kind}-${width}-light.png` });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
  }
  if (kind === "matching") {
    const first = page.locator(".ff-decision").first();
    const name = await first.getByRole("heading").innerText();
    await first.getByRole("spinbutton").fill("2");
    await first.getByRole("button", { name: t.confirm, exact: true }).click();
    const changed = page.locator(".ff-decision").filter({ has: page.getByRole("heading", { name, exact: true }) });
    await expect(changed.getByText(ff.statuses.confirmed_human, { exact: true })).toBeVisible();
    await changed.getByRole("button", { name: t.decisionHistory }).click();
    await expect(page.getByRole("dialog").getByText(ff.statuses.confirmed_human, { exact: false })).toBeVisible();
    await page.screenshot({ path: `${evidence}/matching-history-1440-light.png` });
  }
  if (kind !== "sync") return;
  await screen(page, "sync");
  const elapsed = await page.evaluate(async label => {
    const tabs = [...document.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    tabs.find(tab => tab.textContent === "Профиль")?.click();
    await new Promise(resolve => requestAnimationFrame(resolve));
    const start = performance.now();
    tabs.find(tab => tab.textContent === label)?.click();
    await new Promise(resolve => requestAnimationFrame(resolve));
    return performance.now()-start;
  }, t.sync);
  writeFileSync(`${evidence}/performance.json`, JSON.stringify({ cached_transition_ms: elapsed }, null, 2));
  expect(elapsed).toBeLessThan(200);
  const unit = page.locator("article").filter({ has: page.getByRole("heading", { name: "ЮНИТ ОБЩИЙ", exact: true }) });
  await unit.getByRole("button", { name: t.history }).click();
  const history = page.getByRole("dialog");
  await expect(history.getByRole("button", { name: t.preview }).first()).toBeVisible();
  await history.getByRole("button", { name: t.preview }).first().click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: t.comparison })).toBeVisible();
  await page.screenshot({ path: `${evidence}/preview-1440-light.png` });
  await page.keyboard.press("Escape");
  await unit.getByRole("button", { name: t.now }).click();
  await expect(page.getByRole("status").filter({ hasText: t.queued })).toBeVisible();
});

for (const role of ["manager", "designer"]) test(`${role}: закрытые финансовые данные и доступный реестр площадок`, async ({ context, page }) => {
  await login(context, role);
  expect((await context.request.get("/api/v3/finance/unit-links")).status()).toBe(403);
  expect((await context.request.get("/api/v3/finance/linked-sources/"+fixture.source_id+"/runs")).status()).toBe(403);
  expect((await context.request.post("/api/v3/finance/linked-sources/"+fixture.source_id+"/sync", { headers, data: { version: 1 } })).status()).toBe(403);
  expect((await (await context.request.get("/api/v3/settings/synchronizations")).json()).items).toEqual([]);
  await page.goto("/settings/synchronizations");
  await expect(page.getByRole("heading", { name: t.sync, exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "ЮНИТ ОБЩИЙ", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: t.now })).toHaveCount(0);
});
