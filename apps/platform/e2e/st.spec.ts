import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

const origin = "http://127.0.0.1:13286";
const settings = "/settings?tab=calculations";
const temporary = process.env.TMPDIR ?? "";
const findParameter = (page: Page, key: string) =>
  page.getByRole("searchbox", { name: "Поиск по названию, описанию и ключу" }).fill(key);

async function login(context: BrowserContext, role: "head" | "manager") {
  await context.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const response = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "st-" + role, password: "st-local-fixture-only" },
  });
  expect(response.status()).toBe(200);
}

async function save(page: Page, count: number) {
  await page.getByRole("button", { name: `Сохранить изменения (${count})` }).click();
  const dialog = page.getByRole("dialog", { name: "Подтвердить изменения" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("Изменения сохранены", { exact: true })).toBeVisible();
}

test("ST head edits five screen defaults, a marketplace override, a workbook and a reason", async ({ context, page }) => {
  await login(context, "head");
  await page.goto(settings);
  for (const [key, label, value] of [
    ["trends.analytics_days", "Окно трендов на платформе", "21"],
    ["stock.stuck_price_days", "Окно цены проблемного запаса", "20"],
    ["supply.stockout_days", "Горизонт «Закончатся за N дней»", "9"],
    ["products.lost_days", "Окно упущенной выручки", "14"],
    ["catalog.idle_days", "Период без продаж для вывода", "10"],
  ]) {
    await findParameter(page, key);
    await page.getByRole("textbox", { name: label, exact: true }).fill(value);
  }
  await save(page, 5);
  await page.screenshot({ path: join(temporary, "head-parameters.png") });

  await page.goto("/sales?tab=trends");
  await expect(page.getByText("Окно 21 дн.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Настроить «Тренды»" })).toHaveAttribute("href", /trends.analytics_days$/);
  await page.goto("/supply?tab=stuck");
  await expect(page.getByText("Окно 20 дн.")).toBeVisible();
  await page.goto("/supply?tab=replenishment");
  await expect(page.getByRole("button", { name: /Закончатся за 9/ })).toBeVisible();
  await page.goto("/products?tab=registry");
  await page.getByText(/Кандидаты на вывод:/).click();
  await expect(page.getByText("Без продаж 10 дн. и без остатка")).toBeVisible();

  await page.goto(settings);
  await findParameter(page, "products.lost_days");
  await page.getByText("Задать отдельно для площадки", { exact: true }).click();
  await page.getByRole("textbox", { name: "Окно упущенной выручки · WB", exact: true }).fill("7");
  await save(page, 1);
  const loss = await page.request.get(origin + "/api/v3/products?provider=wb&limit=1");
  const { lost_revenue_period: period } = await loss.json();
  expect((Date.parse(period.until) - Date.parse(period.since)) / 86_400_000 + 1).toBe(7);

  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Экспорт JSON" }).click();
  const file = await (await downloaded).path();
  const backup = JSON.parse(await readFile(file, "utf8")) as { entries: Array<{ key: string; scope: string; value: unknown }> };
  backup.entries.find(row => row.key === "trends.analytics_days" && !row.scope)!.value = 16;
  backup.entries.find(row => row.key === "stock.stuck_price_days" && !row.scope)!.value = 27;
  await page.getByLabel("Файл настроек JSON").setInputFiles({
    name: "st-settings.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(backup)),
  });
  const imported = page.getByRole("dialog", { name: "Импорт параметров" });
  await expect(imported).toBeVisible();
  await imported.getByRole("checkbox", { name: "Окно цены проблемного запаса · Компания" }).click();
  await page.screenshot({ path: join(temporary, "head-import.png") });
  await imported.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(imported).toHaveCount(0);
  await page.goto("/sales?tab=trends");
  await expect(page.getByText("Окно 16 дн.")).toBeVisible();
  await page.goto("/supply?tab=stuck");
  await expect(page.getByText("Окно 20 дн.")).toBeVisible();

  await page.goto(settings);
  await findParameter(page, "catalog.matrix_workbook");
  await page.getByText("Словари и листы матрицы", { exact: true }).click();
  await page.getByLabel("Код товара · синонимы при загрузке").fill("Наш артикул");
  await page.getByLabel("Имя листа в XLSX").focus();
  await save(page, 1);

  await page.goto("/products?tab=matrix");
  await expect(page.getByRole("button", { name: "Сверить матрицу и статусы" })).toBeVisible();
  await page.locator('input[type="file"][accept=".xlsx"]').setInputFiles(join(temporary, "st-renamed.xlsx"));
  const matrix = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
  await expect(matrix.getByText("Распознанные синонимы колонок")).toBeVisible();
  await expect(matrix.getByText(/Наш артикул → Новое SKU Slim Team/)).toBeVisible();
  await page.screenshot({ path: join(temporary, "head-matrix.png") });

  await page.goto("/settings?tab=dictionaries");
  await page.getByRole("button", { name: "Добавить причину" }).click();
  const reason = page.getByRole("dialog", { name: "Добавить причину" });
  await reason.getByRole("textbox", { name: "Код причины" }).fill("reorder_test");
  await reason.getByRole("textbox", { name: "Подпись причины" }).fill("Проверка новой поставки");
  await reason.getByRole("combobox", { name: "Действие по умолчанию" }).click();
  await page.getByRole("option", { name: "Пауза" }).click();
  await reason.getByRole("textbox", { name: "Вернуть через, дн." }).fill("12");
  await reason.getByRole("button", { name: "Подтвердить изменения" }).click();
  await reason.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(page.getByText("Проверка новой поставки", { exact: true })).toBeVisible();
  await page.screenshot({ path: join(temporary, "head-reasons.png") });
});

test("ST manager reads company parameters and saves a personal display preference", async ({ context, page }) => {
  await login(context, "manager");
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto(settings);
  await findParameter(page, "products.lost_days");
  await expect(page.getByRole("textbox", { name: "Окно упущенной выручки", exact: true })).toHaveAttribute("readonly", "");
  await expect(page.getByRole("button", { name: "Импорт JSON", exact: true })).toHaveCount(0);
  await page.screenshot({ path: join(temporary, "manager-parameters.png") });
  await page.goto("/settings?tab=profile");
  await page.getByRole("combobox", { name: "Период аналитики" }).click();
  await page.getByRole("option", { name: "7 дней", exact: true }).click();
  await page.getByRole("button", { name: "Сохранить настройки отображения" }).click();
  await expect(page.getByText("Изменения сохранены", { exact: true })).toBeVisible();
  const data = await (await page.request.get(origin + "/api/v3/me")).json();
  expect(data.display_settings["display.period"]).toBe("7 дней");
});
