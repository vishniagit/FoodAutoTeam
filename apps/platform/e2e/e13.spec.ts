import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
const origin = "http://127.0.0.1:13198";
const shots = "../../docs/platform/reports/E13-shots";
async function login(context: BrowserContext, key: string) {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: { login: "e13-" + key, password: fixturePassword() },
    },
  );
  expect(response.status()).toBe(200);
}
async function role(page: Page, name: string) {
  await page.goto("/settings?tab=roles");
  await page
    .getByRole("navigation", { name: "Выберите роль" })
    .getByRole("button", { name: new RegExp("^" + name) })
    .click();
}
function financeArea(page: Page) {
  return page.getByRole("group", { name: "Финансы", exact: true }).last();
}
async function screenshot(page: Page, name: string) {
  mkdirSync(shots, { recursive: true });
  await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
}
test("admin: логист получает финансы со следующего запроса и теряет после сброса", async ({
  browser,
}) => {
  const admin = await browser.newContext(),
    logistician = await browser.newContext();
  await login(admin, "admin");
  await login(logistician, "logistician");
  const page = await admin.newPage(),
    observer = await logistician.newPage();
  await observer.goto("/team");
  await expect(
    observer.getByRole("link", { name: "Финансы / P&L", exact: true }),
  ).toHaveCount(0);
  await role(page, "Логист");
  await financeArea(page)
    .getByRole("button", { name: "Чтение", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Сохранить", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("button", { name: "Предпросмотр изменений", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Кто получит и потеряет доступ" }),
  ).toContainText("Лев Логист");
  await expect(
    page.getByRole("region", { name: "Кто получит и потеряет доступ" }),
  ).toContainText("Откроются разделы: Финансы");
  await screenshot(page, "admin-logistician-preview-1440");
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(
    financeArea(page).getByRole("button", { name: "Чтение", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    page.getByRole("region", { name: "Кто получит и потеряет доступ" }),
  ).toHaveCount(0);
  await observer.reload();
  await expect(
    observer.getByRole("link", { name: "Финансы / P&L", exact: true }),
  ).toBeVisible();
  await screenshot(observer, "logistician-finance-menu-1440");
  await page
    .getByRole("button", { name: "Сбросить к стандарту", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Предпросмотр сброса" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(
    financeArea(page).getByRole("button", { name: "Нет", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await observer.reload();
  await expect(
    observer.getByRole("link", { name: "Финансы / P&L", exact: true }),
  ).toHaveCount(0);
  await admin.close();
  await logistician.close();
});
test("своя роль на основе head назначается человеку и не даёт запись финансов", async ({
  browser,
}) => {
  const admin = await browser.newContext();
  await login(admin, "admin");
  const page = await admin.newPage();
  await page.goto("/settings?tab=roles");
  await page.getByRole("button", { name: "Новая роль", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название роли").fill("Ассистент руководителя");
  await dialog
    .getByRole("button", { name: "Создать роль", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Ассистент руководителя", exact: true }),
  ).toBeVisible();
  await financeArea(page)
    .getByRole("button", { name: "Чтение", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Предпросмотр изменений", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Сохранить", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Кто получит и потеряет доступ" }),
  ).toHaveCount(0);
  await page.goto("/team");
  await page
    .getByRole("button", { name: "София Ассистент", exact: true })
    .click();
  await expect(
    page.getByLabel("Ассистент руководителя (на основе: Руководитель)"),
  ).toBeVisible();
  await page.getByRole("checkbox", { name: "Дизайнер", exact: true }).uncheck();
  await expect(
    page.getByRole("checkbox", { name: "Дизайнер", exact: true }),
  ).not.toBeChecked();
  await page
    .getByRole("checkbox", {
      name: "Ассистент руководителя (на основе: Руководитель)",
      exact: true,
    })
    .check();
  await expect(
    page.getByRole("checkbox", {
      name: "Ассистент руководителя (на основе: Руководитель)",
      exact: true,
    }),
  ).toBeChecked();
  await screenshot(page, "team-assign-custom-role-1440");
  await page
    .getByRole("button", { name: "Сохранить роли", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const assistant = await browser.newContext();
  await login(assistant, "assistant");
  const person = await assistant.newPage();
  const me = await (await assistant.request.get(origin + "/api/v3/me")).json();
  expect(me.roles[0]).toMatch(/^custom_/);
  expect(me.effective_roles).toEqual(["head"]);
  expect(me.permissions).toContain("finance.read");
  expect(me.permissions).not.toContain("finance.write");
  await person.goto("/finance?tab=expenses");
  await expect(
    person.getByRole("heading", { name: /^Журнал ·/ }).first(),
  ).toBeVisible();
  await expect(
    person.getByRole("button", { name: /Добавить расход|Новый расход/ }),
  ).toHaveCount(0);
  await screenshot(person, "assistant-finance-read-only-1440");
  expect(
    (
      await new AxeBuilder({ page: person })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  await admin.close();
  await assistant.close();
});

test("снимки ролей и команды: три входа, две ширины и две темы", async ({ browser }) => {
  test.slow();
  for (const account of ["head", "admin", "manager"]) {
    for (const theme of ["light", "dark"]) {
      for (const width of [1440, 390]) {
        const context = await browser.newContext({viewport: {width, height: 1000}, reducedMotion: "reduce"});
        await login(context, account);
        const me = await (await context.request.get(origin+"/api/v3/me")).json();
        const prefs = await context.request.put(origin+"/api/v3/me/prefs", {headers: {Origin: origin}, data: {...me.prefs, theme}});
        expect(prefs.status()).toBe(200);
        const page = await context.newPage();
        for (const [route, name] of [["/settings?tab=roles", "roles"], ["/team", "team"]]) {
          await page.goto(route);
          if (name === "team") await expect(page.getByRole("button", {name: "София Ассистент", exact: true})).toBeVisible();
          else if (account !== "manager") await expect(page.getByRole("navigation", {name: "Выберите роль"})).toBeVisible();
          else await expect(page.getByRole("tab", {name: "Профиль", exact: true})).toBeVisible();
          await page.evaluate(() => document.fonts.ready);
          await screenshot(page, `${account}-${name}-${theme}-${width}`);
        }
        await context.close();
      }
    }
  }
});
