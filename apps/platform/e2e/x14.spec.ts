import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
const origin = "http://127.0.0.1:13200";
const shots = "../../docs/platform/reports/X14-shots";
test.beforeAll(async ({ request }) => {
  await expect
    .poll(
      async () =>
        (await request.get(origin + "/api/v3/imports/catalog")).status(),
      { timeout: 30_000 },
    )
    .toBe(401);
});
async function login(context: BrowserContext, role = "head") {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  expect(
    (
      await context.request.post(origin + "/api/auth/local/login", {
        headers: { Origin: origin },
        data: { login: "x14-" + role, password: fixturePassword() },
      })
    ).status(),
  ).toBe(200);
}
async function upload(
  page: Page,
  target: string,
  file: { name: string; mimeType: string; buffer: Buffer },
) {
  await page.goto("/settings?tab=import&target=" + target);
  await page
    .getByLabel("Файл XLSX или CSV", { exact: true })
    .setInputFiles(file);
  await page
    .getByRole("button", { name: "Прочитать файл", exact: true })
    .click();
  await page.getByRole("button", { name: "Далее", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Подобрать ИИ", exact: true }),
  ).toBeVisible();
}
async function shot(page: Page, name: string) {
  mkdirSync(shots, { recursive: true });
  await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
}

test("расходы: ИИ-мок → предпросмотр → применение → шаблон → повтор", async ({
  browser,
}) => {
  const context = await browser.newContext({ locale: "ru-RU" });
  await login(context);
  const page = await context.newPage();
  const file = {
    name: "expenses.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "Дата;Денег;Статья\n01.10.2026;1250,50;Аренда\n02.10.2026;25;Услуги",
    ),
  };
  await upload(page, "cash", file);
  await expect(
    page.getByRole("button", { name: "Предпросмотр", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Подобрать ИИ", exact: true }).click();
  await page
    .getByRole("button", { name: "Использовать подсказки", exact: true })
    .click();
  await shot(page, "cash-mapping");
  await page.getByRole("button", { name: "Предпросмотр", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Применить импорт", exact: true }),
  ).toBeDisabled();
  await shot(page, "cash-preview");
  await page
    .getByRole("checkbox", {
      name: "Проверил строки и подтверждаю применение",
      exact: true,
    })
    .check();
  await page
    .getByRole("button", { name: "Применить импорт", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "История импорта", exact: true }),
  ).toBeVisible();
  await page
    .getByLabel("Название шаблона", { exact: true })
    .fill("Расходы X14");
  await page
    .getByRole("button", { name: "Сохранить как шаблон", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Шаблон сохранён", exact: true }),
  ).toBeDisabled();
  await upload(page, "cash", file);
  await expect(page.getByText("Расходы X14", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Предпросмотр", exact: true }),
  ).toBeEnabled();
  await context.close();
});
test("XLSX: объединённая шапка, тыс. ₽, существующее применение стоимости", async ({
  browser,
}) => {
  const context = await browser.newContext({ locale: "ru-RU" });
  await login(context);
  const page = await context.newPage();
  await upload(page, "costs", {
    name: "costs.xlsx",
    mimeType:
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: readFileSync("/tmp/codex-X14-work/costs.xlsx"),
  });
  await expect(
    page.getByLabel("Единицы и множитель", { exact: true }),
  ).toContainText("Тыс. ₽");
  await page.getByRole("button", { name: "Предпросмотр", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Применить импорт", exact: true }),
  ).toBeDisabled();
  await page
    .getByLabel("Основание изменения", { exact: true })
    .fill("Контрольный файл X14");
  await page
    .getByRole("checkbox", {
      name: "Проверил строки и подтверждаю применение",
      exact: true,
    })
    .check();
  await shot(page, "cost-preview");
  await page
    .getByRole("button", { name: "Применить импорт", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "История импорта", exact: true }),
  ).toBeVisible();
  await context.close();
});
test("категории: объединение только после предпросмотра", async ({
  browser,
}) => {
  const context = await browser.newContext({ locale: "ru-RU" });
  await login(context);
  const page = await context.newPage();
  await page.goto("/settings?tab=dictionaries");
  await page
    .getByRole("combobox", { name: "Справочники", exact: true })
    .click();
  await page
    .getByRole("option", { name: "Категории товаров", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Объединить", exact: true })
    .first()
    .click();
  const dialog = page.getByRole("dialog", { name: "Объединить", exact: true });
  await dialog.getByLabel("Оставить запись", { exact: true }).click();
  await page.getByRole("option", { name: "Категория Б", exact: true }).click();
  await expect(
    dialog.getByRole("button", {
      name: "Подтвердить объединение",
      exact: true,
    }),
  ).toHaveCount(0);
  await dialog
    .getByRole("button", { name: "Предпросмотр объединения", exact: true })
    .click();
  await expect(dialog).toContainText("Затронуто строк: 1");
  await shot(page, "merge-preview");
  await dialog
    .getByRole("button", { name: "Подтвердить объединение", exact: true })
    .click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("В архиве", { exact: true })).toBeVisible();
  await page.goto("/products?tab=import");
  await expect(
    page.getByRole("heading", { name: "История импорта", exact: true }),
  ).toBeVisible();
  await shot(page, "products-import-history");
  await context.close();
});
test("настройки: head/manager, 1440/390, обе темы, axe", async ({
  browser,
}) => {
  for (const role of ["head", "manager"])
    for (const width of [1440, 390])
      for (const theme of ["light", "dark"]) {
        const context = await browser.newContext({
          viewport: { width, height: 900 },
          locale: "ru-RU",
          colorScheme: theme as "light" | "dark",
        });
        await login(context, role);
        await context.route("**/api/v3/me", async (route) => {
          const response = await route.fetch();
          const me = await response.json();
          await route.fulfill({
            response,
            json: { ...me, prefs: { ...me.prefs, theme } },
          });
        });
        const page = await context.newPage();
        for (const tab of ["import", "dictionaries"]) {
          await page.goto("/settings?tab=" + tab);
          await expect(
            page.locator(`[data-p12-settings="${tab}"]`),
          ).toBeVisible();
          await expect(page.locator(".skeleton")).toHaveCount(0);
          expect(
            (
              await new AxeBuilder({ page })
                .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
                .analyze()
            ).violations,
          ).toEqual([]);
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          ).toBe(true);
          await shot(page, `${role}-${width}-${theme}-${tab}`);
        }
        await context.close();
      }
});

test("Ctrl K открывает мастер из настроек; шаблон можно переименовать и архивировать", async ({
  browser,
}) => {
  const context = await browser.newContext({ locale: "ru-RU" });
  await login(context);
  const page = await context.newPage();
  await page.goto("/settings?tab=profile");
  await expect(page.locator('[data-p12-settings="profile"]')).toBeVisible();
  await page.keyboard.press("Control+k");
  const command = page.getByRole("dialog", {
    name: "Поиск и команды",
    exact: true,
  });
  await command.getByRole("combobox").fill("Импорт данных");
  await command
    .getByRole("option", { name: "Импорт данных", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Прочитать файл", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Шаблоны", exact: true }).click();
  await page
    .getByLabel("Название шаблона", { exact: true })
    .fill("Расходы X14 обновлено");
  await page
    .getByRole("button", { name: "Переименовать", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Расходы X14 обновлено", exact: true }),
  ).toBeVisible();
  await page
    .getByText("Сопоставление шаблона", { exact: true })
    .first()
    .click();
  await shot(page, "templates");
  await page.getByRole("button", { name: "В архив", exact: true }).click();
  await expect(page.getByText("В архиве", { exact: true })).toBeVisible();
  await context.close();
});
