import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/settings/p18-copy";
import { shell as shell } from "../src/i18n/shell";
import { p12 } from "../src/i18n/p12";
import { aiSettings as a } from "../src/i18n/terms";
const origin = "http://127.0.0.1:13120";
const evidence = resolve("../../docs/platform/reports/P18-evidence");
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((v) => v.includes("=") && !v.startsWith("#"))
    .map((v) => {
      const at = v.indexOf("=");
      return [v.slice(0, at), v.slice(at + 1).replace(/^["']|["']$/g, "")];
    }),
);

async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer" | "admin",
) {
  await expect
    .poll(async () => {
      try {
        return (await context.request.get(`${origin}/api/v3/health`)).status();
      } catch {
        return 0;
      }
    })
    .toBe(401);
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: {
        login: role === "admin" ? "stand-p18-admin" : `stand-${role}`,
        password:
          accounts[
            `STAND_${role === "admin" ? "HEAD" : role.toUpperCase()}_PASSWORD`
          ],
      },
    },
  );
  expect(response.status()).toBe(200);
}
async function stable(page: Page) {
  await expect(page.locator("main h1")).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0);
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => resolve(null))),
  );
}
async function settings(page: Page, tab: string) {
  await page.goto(`/settings/${tab}`);
  await expect(page.locator(`[data-p12-settings="${tab}"]`)).toBeVisible();
  await stable(page);
}
async function choose(page: Page, label: string, option: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}
async function quick(page: Page, title: string) {
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: title, exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: title, exact: true }),
  ).toBeVisible();
}
async function prefs(
  context: BrowserContext,
  theme: "light" | "dark",
  density: "comfort" | "compact" | "spacious",
) {
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const response = await context.request.put(`${origin}/api/v3/me/prefs`, {
    headers: { Origin: origin },
    data: { ...me.prefs, theme, density },
  });
  expect(response.status()).toBe(200);
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1" || url.pathname === "/api/v3/events")
      await route.abort();
    else await route.continue();
  });
});
test.afterEach(async ({ context }) => {
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: settings, knowledge, import and command rights on real stand`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    await settings(page, "integrations");
    await expect(
      page.getByRole("heading", { name: t.streams, exact: true }),
    ).toBeVisible();
    const manage = page.getByRole("button", { name: t.configure, exact: true });
    if (role === "head") await expect(manage.first()).toBeVisible();
    else await expect(manage).toHaveCount(0);
    await page.screenshot({
      path: `${evidence}/${role}-integrations-1440.png`,
    });
    await settings(page, "notifications");
    await expect(
      page.getByRole("heading", { name: t.telegram, exact: true }),
    ).toHaveCount(role === "head" ? 1 : 0);
    await settings(page, "ai");
    await expect(page.getByText(a.adminOnly, { exact: true })).toBeVisible();
    await expect(
      page.getByRole("button", { name: a.newRequest, exact: true }),
    ).toHaveCount(0);
    await page.goto("/team");
    await page.getByRole("tab", { name: t.knowledge, exact: true }).click();
    await stable(page);
    await expect(
      page.getByRole("button", { name: t.newArticle, exact: true }),
    ).toHaveCount(role === "head" ? 1 : 0);
    await page.goto("/supply?tab=stock");
    await stable(page);
    await expect(page.getByLabel(t.file, { exact: true })).toHaveCount(
      role === "head" ? 1 : 0,
    );
    await expect(
      page.getByRole("heading", { name: t.snapshots, exact: true }),
    ).toBeVisible();
    await page.keyboard.press("Control+k");
    await expect(
      page.getByRole("option", { name: shell.createTask, exact: true }),
    ).toBeVisible();
    for (const title of [t.quickProduct, t.quickIdea, t.quickExpense])
      await expect(
        page.getByRole("option", { name: title, exact: true }),
      ).toHaveCount(role === "head" ? 1 : 0);
    await page.keyboard.press("Escape");
    if (role !== "head") {
      const response = await context.request.get(
        `${origin}/api/v3/settings/queues`,
      );
      expect(response.status()).toBe(403);
    }
  });
}

test("head: configure a local stream, create and revise an article, search a supplier", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await settings(page, "integrations");
  await page.getByRole("button", { name: t.registerStream }).click();
  let dialog = page.getByRole("dialog");
  await dialog
    .getByLabel(t.name, { exact: true })
    .fill("Источник P18 для проверки");
  await dialog.getByLabel(t.importStream, { exact: true }).fill("catalog:csv");
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  const row = page
    .getByRole("row")
    .filter({ hasText: "Источник P18 для проверки" });
  await row.getByRole("button", { name: t.configure }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.interval, { exact: true }).fill("60");
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(row).toContainText("60");
  await page.goto("/team");
  await page.getByRole("tab", { name: t.knowledge, exact: true }).click();
  await page.getByRole("button", { name: t.newArticle }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.code, { exact: true }).fill("p18_browser_article");
  await dialog
    .getByLabel(t.name, { exact: true })
    .fill("Регламент проверки P18");
  await dialog
    .getByLabel(t.source, { exact: true })
    .fill("Сценарий приёмки P18");
  await dialog.getByLabel(t.sectionTitle, { exact: true }).fill("Приёмка");
  await dialog
    .getByLabel(t.sectionText, { exact: true })
    .fill("Сверить комплект документов и дату партии.");
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Регламент проверки P18", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.newVersion, exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog
    .getByLabel(t.sectionText, { exact: true })
    .fill("Сверить документы, дату партии и целостность упаковки.");
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("table", { name: t.history }).getByRole("row"),
  ).toHaveCount(3);
  await page.screenshot({ path: `${evidence}/knowledge-version-1440.png` });
  const suppliers = await (
    await context.request.get(`${origin}/api/v3/supply/suppliers`)
  ).json();
  expect(suppliers.items.length).toBeGreaterThan(0);
  await page.keyboard.press("Control+k");
  await page
    .getByRole("combobox", { name: shell.search, exact: true })
    .fill(suppliers.items[0].name);
  await page
    .getByRole("option", { name: suppliers.items[0].name, exact: true })
    .click();
  await expect(page).toHaveURL(/\/supply\?tab=suppliers&selected=/);
  await stable(page);
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(2);
  await page.screenshot({ path: `${evidence}/supplier-search-1440.png` });
  await page.keyboard.press("Control+k");
  await page
    .getByRole("combobox", { name: shell.search, exact: true })
    .fill("Партия P18");
  await page.getByRole("option", { name: /^Заказ.*Партия P18/ }).click();
  await expect(page).toHaveURL(/\/supply\?tab=orders&selected=/);
  await stable(page);
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(2);
  await page.screenshot({ path: `${evidence}/order-search-1440.png` });
});

test("head: Telegram presets, local preview and disabled schedule save", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await settings(page, "notifications");
  let saves = 0;
  page.on("request", (request) => {
    if (
      request.url().endsWith("/v3/settings/telegram") &&
      request.method() === "PUT"
    )
      saves++;
  });
  const report = page.locator("section.card").filter({
    has: page.getByRole("heading", { name: t.telegram, exact: true }),
  });
  await expect(
    report.getByRole("switch", { name: t.sendEnabled, exact: true }),
  ).not.toBeChecked();
  await report.getByRole("combobox", { name: t.preset, exact: true }).click();
  await page.getByRole("option").first().click();
  const preview = page.waitForResponse((response) =>
    response.url().endsWith("/v3/settings/telegram/preview"),
  );
  await report.getByRole("button", { name: t.preview, exact: true }).click();
  expect((await preview).status()).toBe(200);
  await expect(report.locator("output")).not.toBeEmpty();
  expect(saves).toBe(0);
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith("/v3/settings/telegram") &&
      response.request().method() === "PUT",
  );
  await report.getByRole("button", { name: t.save, exact: true }).click();
  expect((await saved).status()).toBe(200);
  expect(saves).toBe(1);
  await page.screenshot({ path: `${evidence}/telegram-preview-1440.png` });
});

test("head: quick create product, import 1C with preview, create expense and idea", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const uploads: boolean[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/v3/supply/warehouse/file"))
      uploads.push(request.postDataJSON().dry_run);
  });
  await settings(page, "profile");
  await quick(page, t.quickProduct);
  let dialog = page.getByRole("dialog");
  await dialog
    .getByLabel(t.name, { exact: true })
    .fill("Товар P18 для импорта");
  await dialog.getByLabel(t.code, { exact: true }).fill("991818001");
  await dialog
    .getByLabel(t.category, { exact: true })
    .fill("Тестовая категория");
  await dialog.getByLabel(t.price, { exact: true }).fill("123.45");
  await dialog.getByLabel(t.cost, { exact: true }).fill("45.67");
  await dialog.getByRole("button", { name: t.create, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page).toHaveURL(/\/products\//);
  await page.goto("/supply?tab=stock");
  await stable(page);
  const report =
    "Ведомость по товарам на складах\nПериод: 16 октября 2026 г.\nСклад\nНоменклатура.Артикул     Конечный остаток\nНоменклатура\n\nСклад P18    7,000\n991818001    7,000\nТовар P18 для импорта    7,000\n";
  await page.getByLabel(t.file, { exact: true }).setInputFiles({
    name: "p18-onec.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(report),
  });
  await page
    .getByLabel(t.asOf, { exact: true })
    .fill(new Date().toISOString().slice(0, 10).split("-").reverse().join("."));
  await page.getByRole("button", { name: t.preview, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.mapping, exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("table", { name: t.mapping })
      .getByRole("row")
      .filter({ hasText: "991818001" }),
  ).toContainText("7");
  await page.getByRole("checkbox", { name: t.confirmStock }).check();
  await page.getByRole("button", { name: t.apply, exact: true }).click();
  await expect(page.getByText(t.uploadDone, { exact: true })).toBeVisible();
  expect(uploads).toEqual([true, false]);
  await page.screenshot({ path: `${evidence}/onec-import-1440.png` });
  await quick(page, t.quickExpense);
  dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.amount, { exact: true }).fill("18.18");
  const options = await (
    await context.request.get(`${origin}/api/v3/quick-create/expense-options`)
  ).json();
  await choose(page, t.account, options.accounts[0].name);
  const category = options.categories.find(
    (v: { kind: string; direction: string }) =>
      v.kind === "opex" && v.direction === "out",
  );
  await choose(page, t.category, category.name);
  await dialog.getByLabel(t.note, { exact: true }).fill("Приёмка P18");
  await dialog.getByRole("button", { name: t.create, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await quick(page, t.quickIdea);
  dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.name, { exact: true }).fill("Идея P18");
  await dialog
    .getByLabel(t.concept, { exact: true })
    .fill("Тестовая идея продукта");
  await dialog.getByLabel(t.price, { exact: true }).fill("120");
  await dialog.getByLabel(t.cost, { exact: true }).fill("40");
  await dialog.getByRole("button", { name: t.create, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await quick(page, shell.createTask);
  dialog = page.getByRole("dialog");
  await dialog
    .getByLabel(shell.taskTitle, { exact: true })
    .fill("Задача P18 из поиска");
  await dialog
    .getByLabel(shell.due, { exact: true })
    .fill(new Date().toISOString().slice(0, 10).split("-").reverse().join("."));
  await dialog.getByRole("button", { name: shell.create, exact: true }).click();
  await expect(dialog).toHaveCount(0);
});

test("admin: budget CAS, task switch, prompt versions and local contract", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  await settings(page, "ai");
  await expect(
    page.getByRole("heading", { name: t.budgets, exact: true }),
  ).toBeVisible();
  await page
    .getByRole("heading", { name: t.budgets, exact: true })
    .locator("..")
    .getByRole("button", { name: t.create, exact: true })
    .click();
  let dialog = page.getByRole("dialog");
  await choose(page, t.scope, t.scopes.task);
  await choose(page, a.taskType, "Сводка дня");
  await dialog.getByLabel(t.limit, { exact: true }).fill("123.4567");
  await dialog.getByRole("button", { name: t.save, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("row").filter({ hasText: "Сводка дня" }),
  ).toBeVisible();
  const task = page.getByRole("article", { name: "Сводка дня" }).getByRole("switch");
  if (await task.isChecked()) await task.click();
  await page.getByRole("button", { name: a.newRequest, exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel(t.name, { exact: true }).fill("Текст запроса P18");
  await dialog.getByRole("combobox", { name: a.taskType, exact: true }).click();
  await page.getByRole("option").first().click();
  await dialog
    .getByLabel(a.requestText, { exact: true })
    .fill("Обобщи только подтверждённые данные источника.");
  await dialog.getByRole("button", { name: t.create, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await page
    .getByRole("row")
    .filter({ hasText: "Текст запроса P18" })
    .getByRole("button", { name: t.history, exact: true })
    .click();
  dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: t.edit, exact: true }).click();
  await dialog.getByRole("button", { name: t.evaluate, exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: t.activate, exact: true }),
  ).toBeEnabled();
  await dialog.getByRole("button", { name: t.activate, exact: true }).click();
  await dialog
    .getByLabel(a.requestText, { exact: true })
    .fill("Новый текст запроса P18: только подтверждённые данные источника.");
  await dialog.getByRole("button", { name: t.newVersion, exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await page.screenshot({ path: `${evidence}/admin-ai-1440.png` });
});

test("head: all P18 screens pass axe in both themes and all densities, mobile containment", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const results: unknown[] = [];
  for (const theme of ["light", "dark"] as const)
    for (const density of ["comfort", "compact", "spacious"] as const) {
      await prefs(context, theme, density);
      for (const tab of ["integrations", "notifications", "system", "ai"]) {
        await settings(page, tab);
        const violations = (await new AxeBuilder({ page }).analyze())
          .violations;
        expect(violations).toEqual([]);
        results.push({ theme, density, tab, violations: violations.length });
        if (theme === "light" && density === "comfort")
          await page.screenshot({
            path: `${evidence}/${tab}-light-comfort-1440.png`,
          });
      }
      for (const section of ["knowledge", "warehouse"]) {
        await page.goto(
          section === "knowledge" ? "/team" : "/supply?tab=stock",
        );
        if (section === "knowledge")
          await page
            .getByRole("tab", { name: t.knowledge, exact: true })
            .click();
        await stable(page);
        const violations = (await new AxeBuilder({ page }).analyze())
          .violations;
        expect(violations).toEqual([]);
        results.push({
          theme,
          density,
          tab: section,
          violations: violations.length,
        });
        if (theme === "light" && density === "comfort")
          await page.screenshot({
            path: `${evidence}/${section}-light-comfort-1440.png`,
          });
      }
    }
  await prefs(context, "light", "comfort");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const tab of ["integrations", "notifications", "system", "ai"]) {
    await settings(page, tab);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({ path: `${evidence}/${tab}-light-390.png` });
  }
  for (const section of ["knowledge", "warehouse"]) {
    await page.goto(section === "knowledge" ? "/team" : "/supply?tab=stock");
    if (section === "knowledge")
      await page.getByRole("tab", { name: t.knowledge, exact: true }).click();
    await stable(page);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({ path: `${evidence}/${section}-light-390.png` });
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
  await prefs(context, "dark", "spacious");
  await settings(page, "integrations");
  await page.screenshot({
    path: `${evidence}/integrations-dark-spacious-1920.png`,
  });
  const timings: number[] = [];
  await page
    .getByRole("tab", { name: p12.settingsTabs.notifications, exact: true })
    .click();
  await stable(page);
  for (let i = 0; i < 3; i++) {
    await page
      .getByRole("tab", { name: p12.settingsTabs.integrations, exact: true })
      .click();
    await stable(page);
    const start = await page.evaluate(() => performance.now());
    await page
      .getByRole("tab", { name: p12.settingsTabs.notifications, exact: true })
      .click();
    await expect(
      page.locator('[data-p12-settings="notifications"]'),
    ).toBeVisible();
    timings.push((await page.evaluate(() => performance.now())) - start);
  }
  writeFileSync(
    `${evidence}/accessibility.json`,
    JSON.stringify(results, null, 2) + "\n",
  );
  writeFileSync(
    `${evidence}/cached-navigation.json`,
    JSON.stringify({ milliseconds: timings }, null, 2) + "\n",
  );
});

test("admin: AI settings axe in light and dark at every density", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  const results = [];
  for (const theme of ["light", "dark"] as const)
    for (const density of ["comfort", "compact", "spacious"] as const) {
      await prefs(context, theme, density);
      await settings(page, "ai");
      await expect(
        page.getByRole("button", { name: a.newRequest, exact: true }),
      ).toBeVisible();
      const violations = (await new AxeBuilder({ page }).analyze()).violations;
      expect(violations).toEqual([]);
      results.push({ theme, density, violations: violations.length });
      if (theme === "light" && density === "comfort")
        await page.screenshot({
          path: `${evidence}/admin-ai-light-comfort-1440.png`,
        });
    }
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.screenshot({
    path: `${evidence}/admin-ai-dark-spacious-1920.png`,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    )
    .toBe(true);
  await page.screenshot({ path: `${evidence}/admin-ai-390.png` });
  writeFileSync(
    `${evidence}/admin-accessibility.json`,
    JSON.stringify(results, null, 2) + "\n",
  );
});
