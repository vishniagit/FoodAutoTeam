import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
const origin = "http://127.0.0.1:13188";
const shots = "../../docs/platform/reports/C11-shots";
async function login(context: BrowserContext, role: string, theme: string) {
  const response = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin }, data: { login: "c11-" + role, password: fixturePassword() },
  });
  expect(response.status()).toBe(200);
  await context.route("**/api/v3/me", async route => {
    const response = await route.fetch(); const me = await response.json();
    me.prefs = { ...me.prefs, theme, reduced_motion: true, direction: "b", appearance_v6: true, open_tabs: [],
      help_progress: Object.fromEntries(["shell", "home", "sales", "finance", "products", "tasks", "settings", "autopilot", "supply", "reports", "tables", "team", "feedback", "insights"].map(key => [key + "-v1", "skipped"])) };
    await route.fulfill({ response, json: me });
  });
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v3/events") return route.fulfill({ contentType: "text/event-stream", body: ": C11\n\n" });
    return ["127.0.0.1", "localhost"].includes(url.hostname) ? route.fallback() : route.abort();
  });
}
for (const role of ["head", "manager"]) for (const theme of ["light", "dark"]) for (const width of [1440, 390]) {
  test(`${role} ${theme} ${width}: menus and explanations on four screens`, async ({ page, context }) => {
    await login(context, role, theme); await page.setViewportSize({ width, height: 1000 }); mkdirSync(shots, { recursive: true });
    for (const route of ["home", "sales", "products", role === "head" ? "finance" : "supply"]) {
      await page.goto(`/${route}`);
      const block = page.locator('main [data-block-menu]:not(:has([data-block-menu])):visible').first();
      await expect(block).toBeVisible();
      await block.click({ button: "right", position: { x: 16, y: 16 } });
      const menu = page.getByRole("menu", { name: /^Действия блока:/ });
      await expect(menu).toBeVisible();
      const rect = await menu.boundingBox(); expect(rect!.x).toBeGreaterThanOrEqual(0); expect(rect!.x + rect!.width).toBeLessThanOrEqual(width);
      expect((await new AxeBuilder({ page }).include(".block-menu-content").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()).violations).toEqual([]);
      await page.screenshot({ path: `${shots}/${role}-${theme}-${width}-${route}-menu.png` });
      await menu.getByRole("menuitem", { name: "Как считается", exact: true }).click();
      const panel = page.getByRole("dialog", { name: "Как считается", exact: true });
      await expect(panel).toBeVisible(); await expect(panel.getByRole("status")).toBeVisible();
      expect((await new AxeBuilder({ page }).include(".block-menu-panel").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()).violations).toEqual([]);
      await page.screenshot({ path: `${shots}/${role}-${theme}-${width}-${route}-panel.png` });
      await page.keyboard.press("Escape"); await expect(panel).toBeHidden();
    }
  });
}
test("keyboard, native context menu, copy, task source, AI and layout persistence", async ({ page, context }) => {
  await login(context, "head", "light"); await page.goto("/sales?period=2026-10-01:2026-10-31&provider=wb");
  const block = page.locator("main .kpi[data-block-menu]:visible").first(); await expect(block).toBeVisible();
  const button = block.getByRole("button", { name: /^Действия блока:/ });
  await button.focus(); await page.keyboard.press("Enter"); await expect(page.getByRole("menu")).toBeVisible();
  await page.keyboard.press("Escape"); await expect(button).toBeFocused();
  await page.keyboard.press("Shift+F10"); await expect(page.getByRole("menu")).toBeVisible(); await page.keyboard.press("Escape");
  const native = await block.evaluate(element => {
    const event = new MouseEvent("contextmenu", { bubbles: true, cancelable: true, shiftKey: true }); element.dispatchEvent(event); return !event.defaultPrevented;
  }); expect(native).toBe(true); await expect(page.getByRole("menu")).toHaveCount(0);
  await page.evaluate(() => { Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { (window as unknown as { copied: string }).copied = text; } } }); });
  await block.click({ button: "right", position: { x: 16, y: 16 } }); await page.getByRole("menuitem", { name: "Скопировать значение" }).click();
  expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toBeTruthy();
  await block.click({ button: "right", position: { x: 16, y: 16 } }); await page.getByRole("menuitem", { name: "Создать задачу по блоку" }).click();
  const task = page.getByRole("dialog", { name: "Новая задача", exact: true }); await expect(task).toBeVisible();
  await expect(task.getByRole("textbox", { name: "Название задачи" })).toHaveValue(/Разобрать:.*01.10.2026.*31.10.2026/);
  const request = page.waitForRequest(request => request.url().endsWith("/api/v3/tasks") && request.method() === "POST");
  await task.getByRole("button", { name: "Создать задачу", exact: true }).click();
  const body = (await request).postDataJSON(); expect(body.description).toContain("/sales?period="); expect(body.description).toContain("provider=wb"); await expect(task).toBeHidden();
  await page.goto("/sales"); const kpi = page.locator("main .kpi[data-block-menu]:visible").first(); await expect(kpi).toBeVisible();
  await kpi.click({ button: "right", position: { x: 16, y: 16 } }); await page.getByRole("menuitem", { name: "Спросить ИИ об этом блоке" }).click();
  await expect(page.getByRole("dialog", { name: "Спросить ИИ", exact: true })).toBeVisible(); await page.keyboard.press("Escape");
  await kpi.click({ button: "right", position: { x: 16, y: 16 } });
  const section = kpi.locator("xpath=ancestor::section[@data-block][1]"); const id = await section.getAttribute("data-block");
  await page.getByRole("menuitem", { name: "Скрыть блок", exact: true }).click(); await expect(page.locator(`main [data-block="${id}"]:visible`)).toHaveCount(0);
  const me = await (await context.request.get(origin + "/api/v3/me")).json(); expect(me.prefs.screen_layouts.sales.blocks.find((block: { id: string }) => block.id === id).hidden).toBe(true);
  // Restore only the disposable fixture preference for subsequent local checks.
  await context.request.put(origin + "/api/v3/me/prefs", { headers: { Origin: origin }, data: { ...me.prefs, screen_layouts: { ...me.prefs.screen_layouts, sales: { blocks: [] } } } });
});
