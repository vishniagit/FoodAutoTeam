import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

const origin = "http://127.0.0.1:13284";
const calculations = "/settings?tab=calculations";
const work = process.env.TMPDIR!;
const writes = new Set([
  "PATCH /api/v3/me/prefs",
  "PUT /api/v3/me/prefs",
  "PUT /api/v3/settings/calculations",
  "POST /api/v3/settings/calculations/import/preview",
  "PUT /api/v3/settings/calculations/display",
  "POST /api/v3/products/matrix/preview",
  "POST /api/v3/products/matrix/items",
]);

async function login(context: BrowserContext, role: "head" | "manager") {
  await context.route("**/*", (route) => {
    const request = route.request();
    const { origin: source, pathname } = new URL(request.url());
    if (source !== origin) return route.abort();
    if (
      ["GET", "HEAD"].includes(request.method()) ||
      writes.has(`${request.method()} ${pathname}`)
    )
      return route.continue();
    return route.fulfill({
      status: 403,
      json: { detail: "Операция заблокирована на стенде GD2" },
    });
  });
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: { login: "gd-" + role, password: "gd-local-fixture-only" },
    },
  );
  expect(response.status()).toBe(200);
}

async function select(page: Page, label: string, value: string | RegExp) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page
    .getByRole("option", { name: value, exact: typeof value === "string" })
    .click();
}

async function preview(page: Page) {
  await page
    .getByRole("button", { name: /Сохранить изменения \(\d+\)/ })
    .click();
  const dialog = page.getByRole("dialog", { name: "Подтвердить изменения" });
  await expect(dialog).toBeVisible();
  return dialog;
}

async function save(page: Page) {
  const dialog = await preview(page);
  await dialog
    .getByRole("button", { name: "Применить выбранное", exact: true })
    .click();
  await expect(dialog).toHaveCount(0);
}

test("параметры компании: поиск, связь с экраном, предпросмотр, журнал, сброс и JSON", async ({
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto("/help?section=settings#settings-calculations");
  await expect(
    page.getByRole("heading", { name: "Выгрузить или восстановить параметры" }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: "Открыть вкладку", exact: true })
    .click();
  await page.getByRole("button", { name: /^Тренды и сигналы/ }).click();
  const search = page.getByRole("searchbox", {
    name: "Поиск по названию, описанию и ключу",
  });
  await search.fill("trends.change_pct");
  const input = page.getByRole("textbox", {
    name: "Порог роста и падения",
    exact: true,
  });
  await page.getByText("На что влияет", { exact: true }).click();
  await expect(
    page.getByRole("link", { name: "Тренды", exact: true }),
  ).toBeVisible();
  await page.getByText("Задать отдельно для площадки", { exact: true }).click();
  await page
    .getByRole("textbox", { name: "Порог роста и падения · WB" })
    .fill("35");
  await input.fill("40");
  const dialog = await preview(page);
  await expect(dialog.getByText(/30.+→.+40/)).toBeVisible();
  await dialog.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Только изменённые" }).check();
  await expect(input).toHaveValue("40");

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Экспорт JSON" }).click();
  const backup = await readFile(await (await download).path());
  await page.getByRole("button", { name: "Сбросить группу" }).click();
  await save(page);
  await expect(
    page.getByText("Параметры не найдены", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Журнал изменений" }).click();
  await select(page, "Фильтр истории по группе", "Тренды и сигналы");
  await expect(page.getByText(/40.+→.+30/)).toBeVisible();

  await page.getByLabel("Файл настроек JSON").setInputFiles({
    name: "gd2-settings.json",
    mimeType: "application/json",
    buffer: backup,
  });
  const imported = page.getByRole("dialog", { name: "Импорт параметров" });
  await expect(imported.getByText(/30.+→.+35/)).toBeVisible();
  await imported
    .getByRole("checkbox", { name: "Порог роста и падения · WB" })
    .uncheck();
  await imported.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(imported).toHaveCount(0);
  await page.getByRole("button", { name: "Параметры компании" }).click();
  await expect(input).toHaveValue("40");
  await page
    .getByRole("button", {
      name: "Сбросить «Порог роста и падения»",
      exact: true,
    })
    .click();
  await save(page);
});

test("справочник причин: пауза на 12 дней, переименование и скрытие", async ({
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto("/help?section=settings#settings-dictionaries");
  await expect(page.getByText(/Введите код supply_check/)).toBeVisible();
  await page
    .getByRole("link", { name: "Открыть вкладку", exact: true })
    .click();
  await expect(
    page
      .getByText("Выбирает сотрудник при отключении", { exact: true })
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Добавить причину" }).click();
  let dialog = page.getByRole("dialog", { name: "Добавить причину" });
  await dialog.getByLabel("Код причины").fill("supply_check");
  await dialog.getByLabel("Подпись причины").fill("Проверка новой поставки");
  await select(page, "Действие по умолчанию", "Пауза");
  await dialog.getByLabel("Вернуть через, дн.").fill("12");
  await dialog.getByRole("button", { name: "Подтвердить изменения" }).click();
  await expect(dialog).toContainText("12 дн.");
  await dialog.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("Пауза · 12 дн.", { exact: true })).toBeVisible();

  await page
    .getByRole("button", { name: "Изменить причину «Проверка новой поставки»" })
    .click();
  dialog = page.getByRole("dialog", { name: "Изменить причину" });
  await dialog.getByLabel("Подпись причины").fill("Сверка новой поставки");
  await dialog.getByLabel("Скрыть из списка причин").check();
  await dialog.getByRole("button", { name: "Подтвердить изменения" }).click();
  await dialog.getByRole("button", { name: "Применить выбранное" }).click();
  await expect(
    page.getByRole("listitem").filter({ hasText: "Сверка новой поставки" }),
  ).toContainText("Скрыта");
});

test("формат матрицы: синоним «Статус товара» распознаётся в предпросмотре", async ({
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto("/help?section=products#products-matrix");
  await expect(
    page.getByRole("heading", {
      name: "Научить загрузку читать новый заголовок",
    }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: /Настройки → Параметры → Каталог и матрица/ })
    .first()
    .click();
  await page.getByText("Словари и листы матрицы", { exact: true }).click();
  await select(page, "Колонка", "Статус");
  await page
    .getByLabel("Статус · синонимы при загрузке", { exact: true })
    .fill("Статус товара");
  await page.getByLabel("Имя листа в XLSX").focus();
  await page.getByText("Слова для статусов", { exact: true }).click();
  await expect(page.getByLabel("Архив · синонимы при загрузке")).toBeVisible();
  await page.getByText("Отмечать при загрузке", { exact: true }).click();
  await page.getByRole("checkbox", { name: "Статусы", exact: true }).check();
  await save(page);

  await page.goto("/products?tab=matrix");
  await page
    .getByLabel("XLSX для сверки матрицы")
    .setInputFiles(join(work, "renamed-matrix.xlsx"));
  const matrix = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
  await expect(matrix.getByText("Распознанные синонимы колонок")).toBeVisible();
  await expect(matrix.getByText(/Статус товара → Статус/)).toBeVisible();
});

test("отображение: выбор компании, личное значение и «Как на экране»", async ({
  browser,
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto(calculations + "&parameter=display.period");
  await select(page, "Период аналитики", "28 дней");
  await save(page);

  const personal = await browser.newContext({
    baseURL: origin,
    serviceWorkers: "block",
  });
  try {
    await login(personal, "manager");
    const manager = await personal.newPage();
    await manager.goto("/help?section=settings#settings-profile");
    await expect(manager.getByText(/Что значит «Как на экране»/)).toBeVisible();
    await manager
      .getByRole("link", { name: "Открыть вкладку", exact: true })
      .click();
    const period = manager.getByRole("combobox", { name: "Период аналитики" });
    await expect(period).toHaveText("Как в компании · 28 дней");
    for (const [value, effective] of [
      ["Как на экране", "Как на экране"],
      ["7 дней", "7 дней"],
      [/Как в компании/, "28 дней"],
    ] as const) {
      await select(manager, "Период аналитики", value);
      await manager
        .getByRole("button", { name: "Сохранить настройки отображения" })
        .click();
      await expect(
        manager.getByText("Изменения сохранены", { exact: true }),
      ).toBeVisible();
      const response = await personal.request.get("/api/v3/me");
      expect((await response.json()).display_settings["display.period"]).toBe(
        effective,
      );
    }
  } finally {
    await personal.close();
  }
});

test("первая настройка: ⚙ по ролям и значения для нового товара", async ({
  browser,
  context,
  page,
}) => {
  await login(context, "head");
  await page.goto("/settings?tab=guide#guide-first-setup");
  await page
    .getByRole("link", { name: "значения для нового товара", exact: true })
    .click();
  await page
    .getByRole("searchbox", { name: "Поиск по названию, описанию и ключу" })
    .fill("new_product.lead_days");
  const lead = page.getByRole("textbox", {
    name: "Срок поставки",
    exact: true,
  });
  await lead.fill("19");
  await save(page);

  await page.goto("/products?tab=matrix");
  await page
    .getByRole("button", { name: "Создать товар", exact: true })
    .click();
  const create = page.getByRole("dialog", {
    name: "Создать товар",
    exact: true,
  });
  await create
    .getByLabel("Код Slim Team", { exact: true })
    .fill("GD2-DEFAULTS");
  await create
    .getByLabel("Название", { exact: true })
    .fill("Учебный товар GD2");
  await create.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(create).toHaveCount(0);
  const db = new DatabaseSync(join(work, "gd.sqlite"), { readOnly: true });
  try {
    const sku = db.prepare("SELECT policy_defaults FROM skus WHERE code = ?");
    expect(
      JSON.parse(String(sku.get("GD2-DEFAULTS")?.policy_defaults)),
    ).toMatchObject({
      min_margin_pct: "20",
      max_drr_pct: "15",
      max_price_step_pct: "10",
      lead_days: 19,
      safety_days: 7,
      shelf_life_days: 180,
    });
    expect(
      JSON.parse(String(sku.get("GD-BUNDLE")?.policy_defaults)).lead_days,
    ).toBe(14);
  } finally {
    db.close();
  }

  await page.goto("/sales?tab=trends");
  const settingsLink = page.getByRole("link", {
    name: "Настроить «Тренды»",
    exact: true,
  });
  await expect(settingsLink).toHaveAttribute(
    "href",
    calculations + "&parameter=trends.analytics_days",
  );
  await settingsLink.click({ noWaitAfter: true });
  await expect(page).toHaveURL(
    /\/settings\?tab=calculations&parameter=trends\.analytics_days$/,
  );
  await expect(
    page.getByRole("searchbox", {
      name: "Поиск по названию, описанию и ключу",
    }),
  ).toHaveValue("trends.analytics_days");

  const personal = await browser.newContext({
    baseURL: origin,
    serviceWorkers: "block",
  });
  try {
    await login(personal, "manager");
    const manager = await personal.newPage();
    const trends = manager.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v3/sales/trends" &&
        response.ok(),
    );
    await manager.goto("/sales?tab=trends");
    await trends;
    await expect(manager.getByText(/^Окно /)).toBeVisible();
    await expect(
      manager.getByRole("link", { name: "Настроить «Тренды»", exact: true }),
    ).toHaveCount(0);
    await manager.goto(calculations + "&parameter=trends.analytics_days");
    await expect(
      manager.getByRole("textbox", {
        name: "Окно трендов на платформе",
        exact: true,
      }),
    ).toHaveAttribute("readonly", "");
    await expect(
      manager.getByRole("button", { name: "Импорт JSON", exact: true }),
    ).toHaveCount(0);
  } finally {
    await personal.close();
  }
});
