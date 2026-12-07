import { join } from "node:path";
import { expect, type Locator, type Page, type Route } from "@playwright/test";
import type { Shot } from "../src/help/article";
import { dataNotices } from "../src/i18n/data-notices";
import { externalAccess as ext } from "../src/i18n/terms";
import { t as autopilot } from "../src/sections/autopilot/copy";
import { shotTargets } from "./doc-shot-targets";

const work = process.env.TMPDIR!;
const product = "Арахис печёный с паприкой";
const chooseProduct = (page: Page) =>
  main(page).locator('[data-focus-key="product-preview:issues"]').first();
const matrixSearch = "Поиск по артикулу или штрихкоду";

const button = (scope: Page | Locator, name: string | RegExp) =>
  scope.getByRole("button", { name, exact: typeof name === "string" }).first();
const field = (scope: Page | Locator, name: string) =>
  scope.getByLabel(name, { exact: true }).first();
const text = (scope: Page | Locator, value: string | RegExp) =>
  scope.getByText(value, { exact: typeof value === "string" }).first();
const dialog = (page: Page) => page.getByRole("dialog").last();
const row = (page: Page, value: string) =>
  page.getByRole("row").filter({ hasText: value }).first();
const main = (page: Page) => page.locator(".p23-route:not([hidden])");
const click = async (locator: Locator) => {
  await locator.click();
  return locator;
};
const check = async (locator: Locator) => {
  await expect(locator).toBeVisible();
  return locator;
};
const mobileScreen = (page: Page) => (page.viewportSize()?.width ?? 1440) < 720;
const filter = async (page: Page, label: string, value: string | RegExp) => {
  const trigger = page
    .getByRole("combobox", { name: label, exact: true })
    .first();
  await trigger.click();
  await page.getByRole("option", { name: value, exact: typeof value === "string" }).click();
  return trigger;
};
type Flow = (page: Page) => Promise<Locator>;

async function shopProfileStep(page: Page, mode: "feed" | "server", name?: string) {
  await click(button(main(page), /^(?:Подключить магазин|Создать ещё один ключ для магазина)$/));
  if (name) await field(dialog(page), "Название ключа").fill(name);
  if (mode === "server") await filter(page, "Способ подключения", "Разработчик подключает API");
  await click(button(dialog(page), "Продолжить"));
  await expect(dialog(page).getByRole("combobox", { name: "Состав данных" })).toHaveText("SKU и остатки");
  await expect(dialog(page).getByText(/Поля · .*quantity/)).toBeVisible();
  return dialog(page);
}

export async function issueShopKey(page: Page, mode: "feed" | "server") {
  await shopProfileStep(page, mode, `Учебное подключение · ${mode === "feed" ? "YML" : "API"}`);
  await click(button(dialog(page), "Продолжить"));
  await field(dialog(page), "Разрешённые IP-адреса").fill("127.0.0.1");
  await click(button(dialog(page), "Создать ключ"));
  await expect(field(dialog(page), mode === "feed" ? "Каталог YML" : "Запрос curl")).toBeVisible();
  await click(button(dialog(page), "Проверить"));
  await expect(dialog(page).getByRole("status")).toContainText(/Строк в результате · [1-9]/);
  return dialog(page);
}

export async function shopRowAction(page: Page, name: string, action: string) {
  await button(main(page), `Действия · ${name}`).click();
  await page.getByRole("menuitem", { name: action, exact: true }).click();
  return dialog(page);
}

async function shopConnectionShot(page: Page, mode: "feed" | "server") {
  const target = await issueShopKey(page, mode);
  // Links in a captured illustration use placeholders instead of reusable secrets.
  await target.locator("input[readonly]").evaluateAll((inputs) => {
    for (const input of inputs as HTMLInputElement[])
      input.value = input.value.replace(/st[fs]_[A-Za-z0-9]{40}/g, "ВАШ_КЛЮЧ");
  });
  return target;
}

async function matrixPreview(page: Page, filename: string) {
  await page
    .locator('input[type="file"][accept=".xlsx"]')
    .setInputFiles(join(work, filename));
  const preview = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
  const statuses = preview.locator("details").filter({
    has: page.locator("summary").filter({ hasText: /^Статусы/ }),
  });
  if (!(await statuses.evaluate((element) => (element as HTMLDetailsElement).open)))
    await statuses.locator("summary").click();
  await statuses.getByRole("checkbox").first().check();
  await expect(button(preview, "Применить")).toBeEnabled();
  return statuses;
}

export const legacyFlows: Record<string, Flow> = {
  "day-layout": async (page) => {
    const control = main(page)
      .getByText("Настроить экран", { exact: true })
      .first();
    await click(control);
    await check(button(page, "Сбросить к стандартному"));
    await click(button(page, "Готово"));
    return control;
  },
  "product-find": async (page) => {
    const search = field(main(page), "Поиск товара");
    await search.fill("Арахис");
    await check(chooseProduct(page));
    return search;
  },
  "product-pause": async (page) => {
    await click(chooseProduct(page));
    await expect(page).toHaveURL(/\/products\/issues(?:[?#]|$)/);
    await page.reload({ waitUntil: "domcontentloaded" });
    await click(main(page).getByText("Отключить…", { exact: true }).first());
    await click(button(dialog(page), "Через месяц"));
    await check(button(dialog(page), /^Отключить 1/));
    return dialog(page);
  },
  "product-audit": async (page) => {
    const filter = await click(
      page.getByText("Только с ошибками", { exact: true }).first(),
    );
    await check(
      main(page).getByRole("tab", { name: "Аудит карточек", exact: true }),
    );
    return filter;
  },
  "product-link": async (page) => {
    await field(main(page), "Поиск карточки площадки").fill("TO-NUT-NEW");
    await click(button(row(page, "TO-NUT-NEW"), "Привязать к товару"));
    await check(field(dialog(page), "Единиц товара в карточке площадки"));
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "matrix-upload": (page) => matrixPreview(page, "matrix-guide.xlsx"),
  "matrix-code": async (page) => {
    await field(main(page), matrixSearch).fill("TO-START");
    await click(button(row(page, "TO-START"), "Действия с товаром"));
    await click(page.getByRole("menuitem", { name: "Сменить код" }));
    await field(dialog(page), "Артикул SlimTeam").fill("TO-START-NEW");
    await field(dialog(page), "Причина").fill("Учебная проверка");
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "matrix-bundle": async (page) => {
    await field(main(page), matrixSearch).fill("TO-START");
    const edit = button(row(page, "TO-START"), "Изменить состав");
    if (await edit.isVisible()) await click(edit);
    else {
      await click(button(row(page, "TO-START"), "Действия с товаром"));
      await click(page.getByRole("menuitem", { name: "Изменить состав" }));
    }
    await check(button(dialog(page), "Добавить компонент"));
    return dialog(page);
  },
  "task-create": async (page) => {
    await click(button(main(page), "Создать задачу"));
    await check(dialog(page));
    await dialog(page)
      .getByRole("textbox")
      .first()
      .fill("Подготовить учётный отчёт");
    return dialog(page);
  },
  "task-board": async (page) => {
    const board = await check(main(page).locator(".p3-tasks"));
    return check(text(board, "Сверить поставку арахиса"));
  },
  "sales-overview": async (page) => {
    await click(button(page, /^Период:/));
    return check(page.locator(".period-picker").filter({ visible: true }));
  },
  "sales-abc": async (page) => {
    return check(
      main(page)
        .getByRole("heading", { name: /ABC.*выруч/ })
        .first(),
    );
  },
  "sales-funnel": async (page) => {
    return check(
      main(page)
        .getByRole("heading", { name: "Воронка продаж · WB", exact: true })
        .first(),
    );
  },
  "report-build": async (page) => {
    const control = main(page)
      .getByRole("combobox", { name: "Источник", exact: true })
      .first();
    await click(control);
    await check(page.getByRole("option").first());
    await page.keyboard.press("Escape");
    return control;
  },
  "pnl-compare": async (page) => {
    await click(button(main(page), /^Месяц:/));
    return check(page.locator(".period-picker").filter({ visible: true }));
  },
  "finance-close": async (page) => {
    const current = new Date()
      .toLocaleString("sv-SE", {
        year: "numeric",
        month: "2-digit",
        timeZone: "Europe/Moscow",
      })
      .replaceAll(" ", "-");
    await page.goto("/finance?tab=close&month=" + current, {
      waitUntil: "domcontentloaded",
    });
    return check(main(page).locator(".p6-checklist li").first());
  },
  "finance-costs": async (page) => {
    await check(button(row(page, "TO-151"), "История правок"));
    await click(button(row(page, "TO-151"), "Новая версия"));
    await check(text(dialog(page), "Новая версия"));
    return check(dialog(page));
  },
  "supply-stock": async (page) => {
    await field(main(page), "Поиск по названию или артикулу").fill("Арахис");
    return check(main(page).getByText(product, { exact: true }).first());
  },
  "supply-order": async (page) => {
    await page.goto("/supply?tab=orders", { waitUntil: "domcontentloaded" });
    await click(button(main(page), "Новый заказ"));
    await filter(page, "Поставщик", "Северные зёрна");
    await field(dialog(page), "Количество, шт.").fill("24");
    await field(dialog(page), "Цена за единицу, ₽").fill("100");
    return check(button(dialog(page), "Создать заказ"));
  },
  "feedback-review": async (page) => {
    const reviews = main(page).locator(".p11-row").filter({
      hasText: "После перевозки шов пачки разошёлся.",
    });
    await click(button(reviews, "Ответить"));
    await field(dialog(page), "Ответ покупателю").fill("Спасибо за ваш отзыв!");
    await dialog(page)
      .getByRole("checkbox", { name: "Ответ проверен", exact: true })
      .check();
    await click(button(dialog(page), "Проверить и отправить"));
    return check(page.locator(".p11-preview"));
  },
  "feedback-template": async (page) => {
    await click(button(main(page), "Создать шаблон"));
    await field(dialog(page), "Название шаблона").fill("Учебный ответ");
    return check(dialog(page));
  },
  "auto-rule": async (page) => {
    await click(button(main(page), "Создать правило для площадки"));
    const enabled = dialog(page).getByRole("switch", { name: "Включено" });
    if ((await enabled.getAttribute("aria-checked")) === "true")
      await enabled.click();
    await enabled.click();
    await expect(enabled).toHaveAttribute("aria-checked", "true");
    return check(dialog(page));
  },
  "table-create": async (page) => {
    await click(button(main(page), "Создать таблицу"));
    return check(dialog(page));
  },
  "factory-start": async (page) => {
    await click(button(main(page), /Арахис печёный с паприкой/));
    return check(text(main(page), "Товар и площадки"));
  },
  "team-person": async (page) => {
    const search = field(main(page), "Поиск по имени или роли");
    await search.fill("Марина");
    await check(text(main(page), "Марина Соколова"));
    return search;
  },
  "settings-synchronizations": async (page) => {
    await check(
      main(page)
        .getByRole("heading", { name: "Расписание загрузок" })
        .first(),
    );
    return check(main(page).locator("[data-p12-settings=synchronizations]"));
  },
  "settings-attention": async (page) => {
    await click(button(main(page), "Справка: Пороги внимания"));
    await check(page.getByRole("dialog", { name: "Справка: Пороги внимания" }));
    return check(
      page.getByRole("dialog", { name: "Справка: Пороги внимания" }),
    );
  },
  "settings-guide": async (page) => {
    await page.evaluate(() => {
      window.print = () => {
        document.body.dataset.printRequested = "true";
      };
    });
    const control = await click(button(main(page), "Печать"));
    await expect(page.locator("body")).toHaveAttribute(
      "data-print-requested",
      "true",
    );
    await page.emulateMedia({ media: "print" });
    await expect(main(page).getByRole("button", { name: "Печать", exact: true })).toBeHidden();
    await expect(main(page).getByRole("button", { name: "ДРР", exact: true })).toBeVisible();
    await expect(
      main(page).getByText("Глоссарий", { exact: true }).last(),
    ).toBeVisible();
    await page.emulateMedia({ media: "screen" });
    return control;
  },
};

const roles = {
  кнопка: "button",
  вкладка: "tab",
  ссылка: "link",
  поле: "textbox",
  список: "combobox",
  диалог: "dialog",
  заголовок: "heading",
  строка: "row",
} as const;

function hintedElement(page: Page, instruction: string): Locator {
  const testId = /^(?:testid|data-testid)\s*[:=]\s*(.+)$/i.exec(instruction);
  if (testId)
    return page
      .getByTestId(testId[1].replace(/^["«]|["»]$/g, ""))
      .filter({ visible: true });
  const selector = /^selector:\s*(.+)$/i.exec(instruction);
  if (selector) return page.locator(selector[1]).filter({ visible: true });
  const explicitRole = /^role[=:]\s*(\w+)(?:\s+name[=:]\s*(.+))?$/.exec(
    instruction,
  );
  if (explicitRole) {
    const [, role, name] = explicitRole;
    return page
      .getByRole(role as Parameters<Page["getByRole"]>[0], {
        ...(name && { name: name.replace(/^["«]|["»]$/g, ""), exact: true }),
      })
      .filter({ visible: true });
  }
  const named =
    /^(кнопк[ау]|вкладк[ау]|ссылк[ау]|поле|список|диалог|заголовок|строка)\s*«([^»]+)»$/i.exec(
      instruction,
    );
  if (named) {
    const role = named[1]
      .toLowerCase()
      .replace(/([к])у$/, "$1а") as keyof typeof roles;
    return page
      .getByRole(roles[role], { name: named[2], exact: true })
      .filter({ visible: true });
  }
  if (/^диалог$/i.test(instruction)) return dialog(page);
  const label = /^«?([^«»]+)»?$/.exec(instruction)?.[1] ?? instruction;
  return page.getByText(label, { exact: true }).filter({ visible: true });
}

async function cardAction(page: Page, card: string, label: string) {
  const control = button(main(page), label);
  if (await control.isVisible()) return click(control);
  await click(button(main(page), `Действия блока: ${card}`));
  return click(page.getByRole("menuitem", { name: label, exact: true }));
}

function actionLabel(page: Page, label: string) {
  const partial = label.startsWith("~");
  const name = partial ? label.slice(1) : label;
  const scope = page.locator(
    ".p23-route:not([hidden]), [role=dialog], [role=listbox], [role=menu], [data-radix-popper-content-wrapper]",
  );
  return scope
    .getByRole("button", { name, exact: !partial })
    .or(scope.getByRole("menuitem", { name, exact: !partial }))
    .or(scope.getByRole("tab", { name, exact: !partial }))
    .or(scope.getByRole("option", { name, exact: !partial }))
    .or(scope.getByRole("link", { name, exact: !partial }))
    .or(scope.getByLabel(name, { exact: !partial }))
    .or(scope.getByText(name, { exact: !partial }))
    .filter({ visible: true })
    .first();
}

async function exercise(page: Page, commands: readonly string[]) {
  let target: Locator | undefined;
  for (const command of commands) {
    if (command === "!") target = dialog(page);
    else if (command.startsWith("@")) {
      target = main(page)
        .locator(command.slice(1))
        .filter({ visible: true })
        .first();
    } else if (command.startsWith(">")) {
      const label = command.slice(1);
      target = label.startsWith("@")
        ? main(page).locator(label.slice(1)).filter({ visible: true }).first()
        : actionLabel(page, label);
      await target.click({ timeout: 1600 });
      continue;
    } else if (command.includes("=")) {
      const [label, ...value] = command.split("=");
      target = page
        .getByLabel(label, { exact: true })
        .filter({ visible: true })
        .first();
      await target.fill(value.join("="), { timeout: 1600 });
    } else {
      target = actionLabel(page, command);
    }
    await expect(target, command).toBeVisible({ timeout: 1600 });
  }
  if (!target) throw new Error("В задании съёмки нет цели");
  return target;
}

function monthOffset(offset: number) {
  const [year, month] = new Date()
    .toLocaleDateString("sv-SE", { timeZone: "Europe/Moscow" })
    .split("-")
    .map(Number);
  return new Date(Date.UTC(year, month - 1 + offset, 1)).toISOString().slice(0, 7);
}

async function openWork(page: Page, href: string) {
  await page.goto(href, { waitUntil: "domcontentloaded" });
  await expect(main(page)).toBeVisible();
}

async function openProduct(page: Page, id = "issues") {
  await click(
    main(page).locator(`[data-focus-key="product-preview:${id}"]`).first(),
  );
  await expect(page).toHaveURL(new RegExp(`/products/${id}(?:[?#]|$)`));
  await page.reload({ waitUntil: "domcontentloaded" });
}

async function openTask(page: Page) {
  await click(text(main(page), "Сверить поставку арахиса"));
  return check(
    page
      .getByText("Согласование", { exact: true })
      .filter({ visible: true })
      .last(),
  );
}

async function closeMonth(page: Page) {
  await openWork(page, "/finance?tab=close&month=" + monthOffset(-1));
}

async function importWorkbook(
  page: Page,
  preview = false,
  file: string | { name: string; mimeType: string; buffer: Buffer } = "import.csv",
  target = "Товары",
) {
  await main(page)
    .locator('input[type="file"]')
    .first()
    .setInputFiles(typeof file === "string" ? join(work, file) : file);
  await click(button(main(page), "Прочитать файл"));
  await check(field(main(page), "Строка заголовков"));
  await check(text(main(page), "Куда загружаем"));
  await filter(page, "Куда загружаем", target);
  await click(button(main(page), "Далее"));
  await check(text(main(page), "Сопоставление колонок"));
  if (preview) await click(button(main(page), "Предпросмотр"));
  return check(
    main(page)
      .getByRole("heading", {
        name: preview ? "Предпросмотр" : "Сопоставление колонок",
        exact: true,
      })
      .last(),
  );
}

const fixtureSiteKey = "stp_" + "DocTeachingCompany0".padEnd(40, "0");

async function siteProduct(page: Page) {
  await click(
    main(page).getByRole("tab", { name: "Карточки товаров", exact: true }),
  );
  await click(button(main(page), "Арахис с морской солью"));
  return check(dialog(page));
}

async function factoryStep(page: Page, index: 1 | 2) {
  await legacyFlows["factory-start"](page);
  const steps = main(page).locator(".factory-steps");
  for (let step = 1; step <= index; step++) {
    await steps.getByRole("button").nth(step).click();
    await expect(steps.locator("li").nth(step)).toHaveAttribute(
      "aria-current",
      "step",
    );
  }
}

async function layoutEditor(page: Page) {
  await openWork(page, "/editor?mode=layout&sku=bulk-11&project=doc-layout-0");
  return check(main(page).locator("canvas").first());
}

const stepFlows: Record<string, Flow> = {
  "in1-bulk-parameters-preview": async (page) => {
    await main(page).getByRole("checkbox", { name: "Без параметров", exact: true }).click();
    await main(page).getByRole("checkbox", { name: "Выбрать все отфильтрованные" }).click();
    await button(main(page), "Задать для выбранных…").click();
    await field(dialog(page), "Срок поставки, дней").fill("12");
    await field(dialog(page), "Минимальная партия, шт.").fill("24");
    await field(dialog(page), "Кратность, шт.").fill("6");
    await button(dialog(page), "Проверить изменения").click();
    return check(dialog(page).getByRole("heading", { name: "Предпросмотр изменений" }));
  },
  "in1-import-parameters-preview": async (page) => {
    await importWorkbook(page, true, { name: "Параметры закупок.csv", mimeType: "text/csv",
      buffer: Buffer.from("Код товара;Срок поставки, дней;Минимальная партия;Кратность\nTO-155;12;24;6") }, "Параметры закупок");
    return check(main(page).getByRole("table", { name: "Предпросмотр" }));
  },
  "in1-missing-costs-preview": async (page) => {
    await importWorkbook(page, true, { name: "Себестоимость.csv", mimeType: "text/csv",
      buffer: Buffer.from("Код товара;Себестоимость\nTO-155;184,50") }, "Себестоимость");
    return check(main(page).getByRole("table", { name: "Предпросмотр" }));
  },
  "settings-external-access-webhook-result": async (page) => {
    await main(page).getByLabel(ext.name, { exact: true }).last().fill("Учебный приёмник SlimTeam");
    await field(main(page), ext.webhookUrl).fill("https://receiver.ext1.test/notify");
    await main(page).getByRole("checkbox", { name: ext.webhookEvent["task.created"], exact: true }).check();
    await click(button(main(page), ext.webhookAdd));
    await expect(field(main(page), ext.webhookSecret)).toBeVisible();
    await click(button(main(page), ext.closeSecret));
    await click(button(main(page), ext.webhookTest));
    const delivery = main(page).locator(".ext-hook");
    await expect(delivery.getByText(ext.deliveryStatus.delivered, { exact: true })).toBeVisible({ timeout: 15_000 });
    return delivery;
  },

  "settings-external-access-formula": async (page) => {
    await field(main(page), ext.name).fill("Учебная Google Таблица");
    await main(page).getByRole("checkbox", { name: ext.scope.tasks, exact: true }).check();
    const endpoint = "**/api/v3/settings/api-tokens";
    const redact = async (route: Route) => {
      if (route.request().method() !== "POST") return route.fallback();
      const response = await route.fetch();
      const data = await response.json();
      return route.fulfill({ response, json: { ...data, token: "ВАШ_ТОКЕН" } });
    };
    await page.route(endpoint, redact);
    try {
      await click(button(main(page), ext.issue));
      await expect(field(main(page), ext.formula)).toBeVisible();
      return main(page).locator(".ext-secret");
    } finally {
      await page.unroute(endpoint, redact);
    }
  },
  "shop-connect-yml": (page) => shopConnectionShot(page, "feed"),
  "shop-connect-api": (page) => shopConnectionShot(page, "server"),
  "shop-profile-sku": (page) => shopProfileStep(page, "server"),
  "shop-profile-edit": async (page) => {
    const target = await shopRowAction(page, "Учебная выгрузка магазина", "Состав данных");
    await filter(page, "Состав данных", "Каталог и остатки");
    await expect(target.getByText(/Поля · .*price/)).toBeVisible();
    return target;
  },
  "shop-handover": (page) => shopRowAction(page, "Учебный магазин по API", "Инструкция для магазина"),
  "shop-reserve": async (page) => {
    await row(page, "TO-152").getByRole("checkbox", { name: "Выбрать TO-152", exact: true }).check();
    await click(button(main(page), "Задать резерв"));
    await field(dialog(page), "Резерв, шт.").fill("25");
    return check(dialog(page));
  },
  "shop-zero": async (page) => {
    const target = row(page, "TO-SUMMER");
    await click(target.locator("summary"));
    return check(target.getByText(/Товар не активен/));
  },
  "sales-elasticity-elasticity": async (page) => {
    await openWork(page, "/sales?tab=elasticity&period=90d&provider=wb");
    const table = main(page).locator('[data-table-id="sales.elasticity"]');
    const estimate = table.getByRole("row").filter({ hasText: "Арахис с морской солью" });
    await expect(estimate).toContainText("Достаточно для оценки");
    return estimate;
  },
  "sales-elasticity-elasticity-missing": (page) =>
    check(row(page, "Мало данных. Нужно изменений цены")),
  "team-knowledge-knowledge-review": async (page) => {
    await click(button(main(page), "Приёмка и маркировка гранолы"));
    return check(main(page).getByText(/^Версия 1 · Кирилл Морозов/));
  },
  "sales-marketplaces-report-freshness": (page) =>
    check(text(main(page), /Полный период|Неполный период/)),
  "insights-analyses-analysis": (page) =>
    check(main(page).locator(".analysis-card:not(.analysis-unavailable)").first()),
  "insights-changes-changes": async (page) => {
    await openWork(page, "/insights?tab=changes&period=" + monthOffset(-1) + "&sku=bulk-3");
    return check(dialog(page).locator(".insights-detail > .insight-factors"));
  },
  "insights-seo-seo": (page) =>
    check(main(page).getByRole("table").first()),
  "finance-expenses-expense-rule": async (page) => {
    await click(main(page).getByRole("tab", { name: "Правила", exact: true }));
    const form = main(page).locator(".p6-rule-fields");
    await field(form, "Исходная метка").fill("Услуги");
    await filter(page, "Статья расходов", "Услуги");
    await click(button(form, "Предпросмотр"));
    return check(form.locator(".p6-preview"));
  },
  "finance-requests-request-payment": async (page) => {
    await click(button(main(page), "Тара для снека"));
    await field(main(page), "Контрагент").fill("Форма пакета");
    const payment = page.getByRole("combobox", { name: "Платёж из журнала расходов" });
    await click(payment);
    await click(page.getByRole("option", { name: /Форма пакета/ }).first());
    return check(payment.locator("../.."));
  },
  "finance-structure-structure-compare": (page) =>
    check(row(page, "Расходы маркетплейсов без рекламы")),
  "finance-unit-unit": async (page) => {
    const table = main(page).getByRole("table").first();
    await check(table);
    return check(row(page, "TO-152"));
  },
  "finance-reconciliation-reconciliation": async (page) => {
    await click(button(main(page), "Отметить поступление из банка").first());
    const entry = main(page).getByRole("region", { name: "Отметить поступление из банка" });
    await field(entry, "Платёжное поручение").fill("Поручение №114");
    await field(entry, "Сумма, ₽").fill("25800");
    return check(entry);
  },
  "finance-requests-requests": async (page) => {
    await click(button(main(page), "Создать заявку на расход"));
    const title = field(main(page), "Название расхода");
    await title.fill("Образцы упаковки");
    await field(main(page), "Сумма, ₽").fill("12000");
    return check(title.locator("xpath=ancestor::form"));
  },
  "finance-supplier-supplier": async (page) => {
    await click(button(main(page), /Ягодный берег/));
    return check(text(main(page), "График оплаты заказа"));
  },
  "finance-supplier-supplier-register": async (page) => {
    await stepFlows["finance-supplier-supplier"](page);
    await click(text(main(page), "Отметить оплату поставщику"));
    const form = main(page).locator("form").filter({ has: page.getByRole("button", { name: "Зарегистрировать оплату" }) });
    await filter(page, "Этап", "Аванс 30 %");
    await field(main(page), "Документ-основание").fill("Поручение №119");
    await field(main(page), "Основание решения").fill("Сверено с выпиской");
    await field(form, "Сумма, ₽").fill("2778");
    return check(form);
  },
  "finance-calculations-calculations-scenario": async (page) => {
    const form = main(page).locator("form").first();
    for (const [label, value] of [
      ["Цена продавца, ₽", "540"],
      ["Удержания площадки, % от цены", "17"],
      ["Реклама, %", "6"],
      ["Целевая маржа, %", "20"],
      ["Логистика / ед., ₽", "35"],
      ["Фулфилмент / ед., ₽", "17"],
      ["Другие прямые / ед., ₽", "6"],
      ["Продажи, ед.", "240"],
      ["Общие расходы за месяц, ₽", "4500"],
      ["Откуда взяты цифры (договор, отчёт или таблица)", "Расчёт фасовки №87"],
    ]) await field(form, label).fill(value);
    await click(button(form, "Рассчитать"));
    return check(form.locator(".p21-results"));
  },
  "finance-source-source": async (page) => {
    await openWork(page, "/finance?tab=pnl");
    await click(button(main(page), /^Источник \/ вопрос/));
    return check(main(page).getByRole("table").first());
  },
  "finance-source-source-missing": async (page) => {
    await openWork(page, "/finance?tab=source&group=result&month=" + monthOffset(0));
    return check(row(page, "Амортизация за месяц"));
  },
  "supply-replenishment-quantity": async (page) => {
    const line = row(page, "TO-151");
    const amount = line.getByRole("spinbutton");
    if (Number(await amount.inputValue()) <= 0) await amount.fill("120");
    await click(button(line, "Заказать"));
    await field(dialog(page), "Цена за единицу, ₽").fill("100");
    await click(button(dialog(page), "Предпросмотр заказа"));
    return check(dialog(page).getByText(/Создать заказы/));
  },
  "supply-replenishment-confirm": (page) =>
    stepFlows["supply-replenishment-quantity"](page),
  "supply-replenishment-first-gap": async (page) => {
    await click(button(main(page), "Вид таблицы"));
    await click(page.getByRole("checkbox", { name: /^Остаток на фулфилменте/ }));
    await page.keyboard.press("Escape");
    const details = row(page, "TO-153").locator(".f1-breakdown");
    await click(details.locator("summary"));
    await check(details.getByText("Первый дефицит"));
    return details;
  },
  "supply-marketplace-regions": async (page) => {
    await filter(page, "Площадка", "Ozon");
    await filter(page, "Группировка", "по регионам");
    return check(main(page).getByRole("table").first());
  },
  "supply-orders-receipt-result": async (page) => {
    await filter(page, "Статус заказов", "Все");
    await click(button(row(page, "Сухой фрукт"), /TO-124/));
    await check(dialog(page).getByRole("heading", { name: "Приёмки и партии" }));
    return check(text(dialog(page), "ТО-301"));
  },
  "supply-suppliers-profile": async (page) => {
    await click(button(main(page), /^Северные зёрна/));
    return check(text(dialog(page), "Договоры"));
  },
  "supply-shipments-detail": async (page) => {
    await click(button(main(page), "Открыть план"));
    const target = dialog(page);
    await click(button(target, "Отправлено"));
    await check(text(target, "История"));
    await check(text(target, /^План создан/));
    return check(field(target, "Комментарий к документу"));
  },
  "editor-packaging-project": (page) =>
    check(main(page).locator("#n11-brief")),
  "new-products-packaging-review": async (page) => {
    await openWork(page, "/editor?tab=packaging&sku=clean");
    return stepFlows["editor-packaging-project"](page);
  },
  "editor-packaging-review-ready": async (page) => {
    await click(button(main(page), /^Открыть вариант: Этикетка/));
    return check(dialog(page));
  },
  "new-products-packaging-assets": async (page) => {
    await openWork(page, "/editor?tab=packaging&sku=clean");
    return stepFlows["editor-packaging-review-ready"](page);
  },
  "new-products-funnel-create": async (page) => {
    await click(button(main(page), "Добавить идею"));
    await field(dialog(page), "Название").fill("Овсяный батончик с облепихой");
    return check(dialog(page));
  },
  "new-products-funnel-stage": async (page) => {
    await openWork(page, "/new-products?tab=funnel&kind=idea&selected=doc-idea-0");
    return check(dialog(page));
  },
  "new-products-research-sources": async (page) => {
    await openWork(page, "/new-products?tab=research&kind=idea&selected=doc-idea-1");
    const report = dialog(page).locator("[data-ir23-report]");
    await check(report.getByRole("link", { name: "Гранола ягодная" }));
    return report.locator(".ir23-section").filter({ hasText: "Гранола ягодная" });
  },
  "new-products-samples-compare": async (page) => {
    await filter(page, "Вид воронки", "Предложения поставщиков");
    return check(row(page, "КП № 81"));
  },
  "new-products-launch-checklist": async (page) => {
    await openWork(page, "/new-products?tab=launch&kind=idea&selected=doc-idea-5");
    return check(text(dialog(page), "Готовность к запуску"));
  },
  "new-products-launch-milestone": async (page) => {
    await stepFlows["new-products-launch-checklist"](page);
    await click(button(dialog(page), "Подготовить товар к запуску"));
    return check(dialog(page));
  },
  "new-products-committee-agenda": async (page) => {
    await click(button(main(page), "Открыть"));
    return check(text(main(page), "Гранола с чайной розой"));
  },
  "new-products-committee-protocol": async (page) => {
    const meeting = main(page).locator(".card").filter({ has: page.getByText("Прошедшие заседания", { exact: true }) });
    await click(button(meeting, /^Протокол/));
    return check(text(main(page), "Согласовать маркировку до запуска серии."));
  },
  "marketing-links-create": async (page) => {
    const card = main(page).locator(".m19-card").filter({ has: page.getByRole("heading", { name: "Ссылки", exact: true }) });
    await click(button(card.locator(".card-actions"), "Другие действия"));
    await click(button(page.getByRole("dialog", { name: "Другие действия" }), "Новая ссылка"));
    const form = page.getByRole("dialog", { name: "Новая ссылка" });
    await click(form.getByRole("combobox", { name: "Товар" }));
    await click(page.getByRole("option", { name: "Арахис печёный с паприкой" }));
    return check(form);
  },
  "settings-audit-result": async (page) => {
    await field(main(page), "Поиск по человеку или действию").fill("Изменены настройки отображения");
    return check(row(page, "Изменены настройки отображения"));
  },
  "settings-calendar-result": (page) =>
    exercise(page, [">~Праздники и рабочие выходные", "~Инвентаризация склада"]),
  "settings-calendar-deadline-result": async (page) => {
    const form = main(page).locator("form").filter({ hasText: "Рабочих минут" });
    const date = form.getByRole("textbox", { name: "Дата" });
    const today = new Date().toLocaleDateString("ru-RU", { timeZone: "Europe/Moscow" });
    await date.fill(today);
    await date.press("Enter");
    await click(button(form, "Проверить срок"));
    return check(text(form, /^Расчётный срок/));
  },
  "settings-parameter-edit-result": async (page) => {
    await field(main(page), "За сколько дней считать упущенную выручку").fill("35");
    await click(button(main(page), /^Сохранить изменения/));
    return check(dialog(page));
  },
  "settings-parameter-transfer-result": async (page) => {
    await main(page).locator('input[type="file"]').setInputFiles(join(work, "parameters.json"));
    return check(dialog(page));
  },
  "settings-reason-add-result": async (page) => {
    await click(button(main(page), "Добавить причину"));
    const form = dialog(page);
    await field(form, "Код причины").fill("supply_check");
    await field(form, "Подпись причины").fill("Проверка новой поставки");
    await filter(page, "Действие по умолчанию", "Пауза");
    await field(form, "Вернуть через, дн.").fill("12");
    await click(button(form, "Подтвердить изменения"));
    return check(form);
  },
  "settings-reason-edit-result": async (page) => {
    await click(button(main(page), "Изменить причину «Сезонность»"));
    await field(dialog(page), "Подпись причины").fill("Сезонная выкладка");
    await click(button(dialog(page), "Подтвердить изменения"));
    return check(dialog(page));
  },
  "settings-roles-history-result": async (page) => {
    await click(button(main(page), "История"));
    return check(main(page).locator(".e13-person-diff").filter({ hasText: "Марина Соколова" }).first());
  },
  "settings-dictionaries-result": async (page) => {
    await click(button(main(page), /Действия: Материалы для упаковки/));
    await click(page.getByRole("menuitem", { name: "Объединить", exact: true }));
    await filter(page, "Оставить запись", "Упаковочные материалы");
    return check(dialog(page));
  },
  "settings-sync-file-result": async (page) => {
    const source = row(page, "Каталог · ручная сверка");
    await click(button(source, "Запросить повтор импорта"));
    const form = dialog(page);
    await filter(page, "Исходный импорт", /^Осенняя линейка/);
    await field(form, "Причина").fill("Сверить наименования новой линейки");
    return check(form);
  },
  "settings-telegram-link-result": (page) =>
    check(text(main(page), "Чат не привязан")),
  "settings-ai-route-result": (page) =>
    check(main(page).getByRole("article", { name: "Объяснение блока («Почему?»)" })),
  "settings-automation-result": async (page) => {
    await check(main(page).getByRole("tab", { name: autopilot.rules, exact: true }));
    return check(text(main(page), dataNotices.dryRun));
  },
  "settings-automation-rule-result": async (page) => {
    await click(main(page).getByRole("tab", { name: autopilot.journal, exact: true }));
    return check(row(page, dataNotices.checked));
  },
  "ai-saved-answer-panel": async (page) => {
    await click(button(page, /^Фоновая очередь:/));
    const job = page.locator(".job-row").filter({ hasText: "Объяснение блока" });
    await click(button(job, "Открыть результат"));
    return check(dialog(page).filter({ hasText: "Ответ ИИ" }));
  },
  "ai-result-source-check": async (page) => {
    await openWork(page, "/home");
    await check(main(page).locator(".p3-kpis"));
    return stepFlows["ai-saved-answer-panel"](page);
  },
  "autopilot-journal-timeline": async (page) => {
    await click(button(main(page), "Подробнее"));
    return check(dialog(page));
  },
  "autopilot-journal-error-detail": async (page) => {
    await click(button(row(page, "Ошибка"), "Подробнее"));
    return check(text(dialog(page), /^Учебная ошибка/));
  },
  "autopilot-queue-preview": async (page) => {
    if (mobileScreen(page)) {
      await click(button(main(page), "Действия"));
      await click(page.getByRole("menuitem", { name: "Быстрый просмотр", exact: true }));
    } else {
      await click(button(main(page), "Предпросмотр"));
    }
    return check(dialog(page));
  },
  "autopilot-queue-defer-form": async (page) => {
    await stepFlows["autopilot-queue-preview"](page);
    await click(button(dialog(page), "Отложить"));
    await filter(page, "На какой срок", "До даты…");
    const tomorrow = new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10);
    await field(dialog(page), "Дата возврата").fill(tomorrow);
    await field(dialog(page), "Причина (необязательно)").fill("Сверяем новую себестоимость");
    return check(dialog(page));
  },
  "autopilot-queue-waiting": async (page) => {
    await filter(page, "Статус", "Отложенные");
    return check(row(page, "Отложенные"));
  },
  "settings-integrations-request": async (page) => {
    const target = main(page).locator(".p18-stream-accounts").getByRole("row").filter({ hasText: "Реклама Ozon по дням" }).first();
    await click(button(target, "Попросить подключить"));
    await expect(target.getByRole("link", { name: "Открыть задачу" })).toBeVisible();
    return check(target);
  },
  "finance-close-source-return": async (page) => {
    await openWork(page, "/finance?tab=close&month=" + monthOffset(-1));
    await click(main(page).locator('a[href*="tab=source"][href*="source="]').first());
    await expect(page.getByRole("link", { name: "← К закрытию месяца" })).toBeVisible();
    return check(main(page));
  },
  "autopilot-rules-trial": async (page) => {
    const rule = row(page, "Цены · WB");
    await click(button(rule, "Проверить без сохранения"));
    return check(dialog(page).getByText(/Готово к созданию|Не попадут в черновики/).first());
  },
  "autopilot-rules-exclusion": async (page) => {
    await stepFlows["autopilot-rules-trial"](page);
    await click(dialog(page).getByText(/Не попадут в черновики/).first());
    return check(dialog(page));
  },
  "autopilot-automations-trial": async (page) => {
    await click(button(main(page), /^Открыть: Срочная задача руководителю/));
    await click(button(page, "Проверить на прошлых событиях"));
    return check(page.getByText(/Сработало бы \d+ раз из \d+/));
  },
  "feedback-templates-trigger-form": async (page) => {
    const rule = row(page, "Ответы на отзывы и вопросы · WB");
    await click(button(rule, "Изменить правило"));
    const form = dialog(page);
    await click(button(form, "Добавить триггер"));
    return check(form);
  },
  "supply-fulfillment-match": async (page) => {
    const mapping = main(page).locator(".ff-decision").filter({ hasText: "FF-TO-152" });
    await click(button(mapping, "Изменить"));
    return check(dialog(page));
  },
  "supply-fulfillment-history-panel": async (page) => {
    const mapping = main(page).locator(".ff-decision").filter({ hasText: "FF-TO-152" });
    await click(button(mapping, "История изменений"));
    return check(dialog(page));
  },
  "marketing-placements-import-review": (page) =>
    check(row(page, "Обзор овсяных снеков")),
  "sales-signals-signals": async (page) => {
    const observations = main(page).locator(".p17-observations-grid");
    await check(text(observations, /доступный остаток равен нулю/));
    return observations;
  },
  "marketing-expenses-unlink": async (page) => {
    const expense = row(page, "Размещение Telegram");
    await click(button(expense, /^Дегустация · Городские завтраки/));
    return check(dialog(page).locator(".m19-detail-row").filter({ has: page.getByRole("button", { name: "Отвязать" }) }));
  },
  "factory-queue-action-result": async (page) => {
    await openWork(page, "/factory?tab=queue&action=doc-card-checked");
    return check(dialog(page));
  },
  "tables-own-history-panel": async (page) => {
    await openWork(page, "/tables/doc-table-0");
    const actions = button(main(page).locator(".p1089-table-toolbar"), "Ещё");
    await actions.scrollIntoViewIfNeeded();
    await actions.press("ArrowDown");
    await page.getByRole("menuitem", { name: "История таблицы", exact: true }).press("Enter");
    await check(dialog(page).getByText("Стоимость, ₽", { exact: true }));
    return dialog(page);
  },
  "tables-own-delete": async (page) => {
    await click(button(main(page), "Действия блока: Себестоимость упаковки"));
    await click(page.getByRole("menuitem", { name: "Удалить", exact: true }));
    return check(dialog(page));
  },
  "tables-shared-access": async (page) => {
    await openWork(page, "/tables/doc-table-2");
    await click(button(main(page), "Ещё"));
    await click(page.getByRole("menuitem", { name: "Переименовать", exact: true }));
    return check(dialog(page));
  },
  "imports-stock-as-of": async (page) => {
    await main(page).locator('input[type="file"]').setInputFiles(join(work, "warehouse.csv"));
    await click(button(main(page), "Прочитать файл"));
    await filter(page, "Куда загружаем", "Остатки склада");
    await click(button(main(page), "Далее"));
    return check(field(main(page), "Дата полного снимка склада"));
  },
  "imports-template-dialog": (page) =>
    stepFlows["settings-import-template-result"](page),
  "products-matrix-status-result": async (page) => {
    await matrixPreview(page, "matrix.xlsx");
    await click(button(dialog(page), "Применить"));
    await expect(
      page.getByRole("dialog", { name: "Расхождения матрицы и статусов" }),
    ).toBeHidden();
    await openWork(page, "/products?tab=registry&status=off");
    const search = field(main(page), "Поиск товара");
    await search.fill("TO-SUMMER");
    return check(row(page, "TO-SUMMER"));
  },
  "products-matrix-matrix-format": async (page) => {
    await openWork(
      page,
      "/settings?tab=calculations&parameter=catalog.matrix_workbook",
    );
    await click(text(main(page), "Словари и листы матрицы"));
    await check(field(main(page), "Лист"));
    return check(field(main(page), "Колонка"));
  },
  "products-import-import-verify": async (page) => {
    await importWorkbook(page, true);
    await main(page)
      .getByRole("checkbox", {
        name: "Проверил строки и подтверждаю применение",
      })
      .check();
    await click(button(main(page), "Применить импорт"));
    return check(main(page).getByRole("heading", { name: "Импорт применён" }));
  },
  "tasks-calendar-calendar-move": async (page) => {
    await click(button(main(page), "Сверить поставку арахиса"));
    await click(page.locator('[data-field="due"] button').first());
    return check(page.locator('.task-inspector [data-field="due"]'));
  },
  "tasks-kanban-board": async (page) => {
    const source = main(page)
      .locator('[draggable="true"]')
      .filter({ hasText: "Уточнить этикетку поставки" })
      .first();
    const destination = main(page).locator('[data-group="in_progress"]');
    const dataTransfer = await page.evaluateHandle(() => new DataTransfer());
    await source.dispatchEvent("dragstart", { dataTransfer });
    await destination.dispatchEvent("dragover", { dataTransfer });
    const saved = page.waitForResponse((response) =>
      response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/v3/interaction/tasks/doc-task-4",
    );
    await destination.dispatchEvent("drop", { dataTransfer });
    expect((await saved).ok()).toBe(true);
    await expect(
      destination.getByText("Уточнить этикетку поставки", { exact: true }),
    ).toBeVisible();
    await page.reload({ waitUntil: "domcontentloaded" });
    return check(
      destination.getByText("Уточнить этикетку поставки", { exact: true }),
    );
  },
  "reports-saved-duplicate-result": async (page) => {
    const report = main(page).locator("[data-interaction-row]").filter({ hasText: "Продажи по площадкам" });
    const actions = report.getByRole("button", { name: /Действия с отчётом/ });
    await click(actions);
    await expect(actions).toHaveAttribute("aria-expanded", "true");
    const menu = page.getByRole("menu").and(page.locator(".p24-context"));
    await click(menu.getByRole("menuitem", { name: "Удалить", exact: true }));
    const confirmation = page.getByRole("dialog", { name: "Подтверждение действия" });
    await expect(confirmation).toContainText("Продажи по площадкам");
    await confirmation.press("Escape");
    await expect(confirmation).toBeHidden();
    await click(actions);
    await click(menu.getByRole("menuitem", { name: "Дублировать", exact: true }));
    await expect(page).toHaveURL(/\/reports\/[^/?]+/);
    const name = main(page)
      .getByRole("textbox", { name: /Название/ })
      .first();
    await expect(name).toHaveValue(/Копия/);
    return name;
  },
  "reports-builder-build": async (page) => {
    const card = main(page);
    await click(
      card.getByRole("button", { name: "Продажи по товарам", exact: true }),
    );
    await card.getByRole("checkbox", { name: "Площадка", exact: true }).check();
    await click(card.getByRole("tab", { name: "Сводная", exact: true }));
    return check(
      card
        .getByText(/^Итого(?:$| ·)/)
        .filter({ visible: true })
        .first(),
    );
  },
  "reports-builder-builder-chart": async (page) => {
    const card = main(page);
    await click(
      card.getByRole("button", { name: "Продажи по дням", exact: true }),
    );
    const closedMonth = monthOffset(-2);
    const until = new Date(Date.parse(`${monthOffset(-1)}-01`) - 86_400_000).toISOString().slice(0, 10);
    await filter(page, "Правило периода", "Свои даты");
    await field(card, "С даты").fill(`${closedMonth}-01`);
    await field(card, "По дату").fill(until);
    await click(card.getByRole("tab", { name: "Линия", exact: true }));
    const chart = card.locator('[data-chart-id="report.preview.line"]');
    await check(chart.locator(".chart svg"));
    return chart;
  },
  "reports-builder-builder-table": async (page) => {
    await click(button(main(page), "Продажи по товарам"));
    await filter(page, "Источник", "Себестоимость упаковки");
    await click(main(page).locator(".r3-metrics summary"));
    await main(page).getByRole("checkbox", { name: "Стоимость, ₽", exact: true }).click();
    await main(page).locator(".r3-dimensions").getByRole("checkbox", { name: "Товар", exact: true }).check();
    await filter(page, "Колонка даты", "Дата закупки");
    return check(main(page).locator(".r3-builder > aside"));
  },
  "reports-builder-saved-result": async (page) => {
    await click(button(main(page), "Продажи по товарам"));
    await field(main(page), "Название отчёта").fill("Продажи перекусов по товарам");
    await click(button(main(page), "Сохранить отчёт"));
    await expect(page).toHaveURL(/\/reports\/[^/?]+/);
    return check(text(main(page), "Продажи перекусов по товарам"));
  },
  "reports-saved-share": async (page) => {
    const report = main(page).locator("[data-interaction-row]").filter({ hasText: "Продажи по площадкам" });
    await click(button(report, "Открыть отчёт"));
    await click(text(main(page), /^Доступ ·/));
    return filter(page, "Доступ", "Для команды");
  },
  "finance-expenses-expense-statement": async (page) => {
    await click(
      main(page).getByRole("tab", { name: "Импорт и источники", exact: true }),
    );
    await main(page)
      .getByLabel("Файл XLSX или CSV", { exact: true })
      .setInputFiles(join(work, "statement.xlsx"));
    await click(button(main(page), "Проверить файл"));
    const preview = page.getByRole("dialog", {
      name: "Предпросмотр",
      exact: true,
    });
    await expect(preview).toContainText("Добавится: 1");
    await expect(preview).toContainText("Ошибок строк: 1");
    return preview;
  },
  "finance-costs-costs-import": async (page) => {
    await main(page)
      .locator('input[type="file"]')
      .first()
      .setInputFiles(join(work, "costs.xlsx"));
    await click(button(main(page), "Проверить файл"));
    return check(
      page
        .getByText("Предпросмотр изменений по SKU", { exact: true })
        .filter({ visible: true })
        .last(),
    );
  },
  "imports-errors-preview": async (page) => {
    await importWorkbook(page, true, "import-errors.csv");
    return check(button(main(page), "Выгрузить ошибки XLSX"));
  },
  "settings-import-template-result": async (page) => {
    await importWorkbook(page, true, "import-template.csv");
    await main(page)
      .getByRole("checkbox", { name: "Проверил строки и подтверждаю применение" })
      .click();
    await click(button(main(page), "Применить импорт"));
    const input = field(main(page), "Название шаблона");
    await input.fill("Матрица учебных продуктов");
    return check(input);
  },
  "editor-editor-factory-check": async (page) => {
    await openWork(page, "/factory?tab=wizard&sku=doc-candidate&step=3");
    return check(main(page).locator(".p10-export").first());
  },
  "supply-orders-reschedule-form": async (page) => {
    const order = row(page, "TO-102");
    await check(order);
    await order.press("Shift+F10");
    await click(page.getByRole("menuitem", { name: "Перенести дату поставки" }));
    return check(dialog(page));
  },
  "factory-wizard-category": async (page) => {
    await factoryStep(page, 1);
    await filter(page, "Категория площадки", "Учебная категория · перекусы");
    await field(main(page), "Состав *").fill("Арахис и морская соль");
    await field(main(page), "Масса нетто, г *").fill("150");
    return check(field(main(page), "Состав *"));
  },
  "factory-wizard-media": async (page) => {
    await factoryStep(page, 2);
    await click(button(main(page), "Добавить фото 1"));
    return check(main(page).locator(".p10-photos li").first());
  },
  "factory-wizard-preview-ready": async (page) => {
    await openWork(page, "/factory?tab=wizard&sku=doc-candidate");
    const card = main(page);
    for (const channel of ["WB", "Яндекс Маркет"])
      await card
        .getByRole("checkbox", { name: channel, exact: true })
        .uncheck();
    const wizard = card.locator(".factory-steps").getByRole("button");
    await wizard.nth(1).click();
    await filter(page, "Категория площадки", "Учебная категория · перекусы");
    const values = [
      ["Название карточки", "Овсяный батончик · учебный выпуск"],
      ["Описание", "Хрустящий батончик из овса с какао."],
      ["Состав *", "Овёс, какао, сироп топинамбура"],
      ["Масса нетто, г *", "50"],
      ["Длина упаковки, см", "15"],
      ["Ширина упаковки, см", "4"],
      ["Высота упаковки, см", "3"],
      ["Масса брутто, г", "60"],
      ["Цена, ₽", "279"],
    ];
    for (const [label, value] of values) await field(card, label).fill(value);
    await wizard.nth(2).click();
    await click(button(card.locator(".p10-export"), "Добавить фото"));
    await wizard.nth(3).click();
    await click(button(card, "Проверить все площадки"));
    await check(text(card, "Проверка пройдена"));
    await card
      .getByRole("checkbox", {
        name: "Я проверил контент, атрибуты и требования к фото",
        exact: true,
      })
      .check();
    await wizard.nth(4).click();
    return check(card.locator(".p10-diff-head"));
  },
  "factory-wizard-existing-offer": async (page) => {
    await factoryStep(page, 1);
    await check(text(main(page), "Обновить существующую"));
    return check(text(main(page), /^Оффер на площадке:/));
  },
  "editor-editor-canvas": layoutEditor,
  "editor-editor-export-panel": async (page) => {
    await layoutEditor(page);
    return check(text(main(page), "Экспорт и прикрепление к товару"));
  },
  "guide-designer-export": async (page) =>
    stepFlows["editor-editor-export-panel"](page),
  "supply-orders-manual-form": async (page) => {
    await legacyFlows["supply-order"](page);
    return check(dialog(page));
  },
  "sales-overview-period-compare": async (page) => {
    if (await button(main(page), /^Фильтры/).isVisible())
      await click(button(main(page), /^Фильтры/));
    const picker = await legacyFlows["sales-overview"](page);
    if (mobileScreen(page)) {
      await button(picker, "Диапазон").press("Enter");
      return check(dialog(page).getByRole("combobox", { name: "Сравнение" }));
    }
    await click(button(picker, "Диапазон"));
    await check(picker.locator("input").first());
    return check(picker);
  },
  "sales-overview-explain-drop": async (page) => {
    await openWork(page, `/sales?tab=overview&period=${monthOffset(-2)}`);
    await click(button(main(page), /^Почему так · Выручка без возвратов/));
    return check(dialog(page));
  },
  "sales-trends-trends-season": async (page) => {
    const chart = main(page).locator('[data-chart-id="sales.trends.weekly"] .chart');
    await check(chart.locator("svg"));
    return chart;
  },
  "sales-funnel-funnel": async (page) => {
    const chart = main(page).locator('[data-chart-id="sales.funnel.wb"] .chart');
    await check(chart.locator("svg"));
    await check(main(page).getByRole("columnheader", { name: "Выбранный период" }).first());
    return chart;
  },
  "sales-funnel-funnel-wb-days": async (page) => {
    await cardAction(page, "Воронка продаж · WB", "По дням");
    return check(
      main(page).locator('[aria-label="Воронка WB по дням"]').last(),
    );
  },
  "ai-context-explanation": async (page) => {
    await openWork(page, "/home");
    return stepFlows["home-overview-day-kpi"](page);
  },
  "ai-disabled-state": async (page) => {
    await openWork(page, "/home");
    return check(
      main(page).locator('[data-block="ask"]').getByRole("status")
        .filter({ hasText: /выключена в настройках/ }),
    );
  },
  "tables-system-copy": async (page) => {
    await click(button(main(page), "Сделать рабочую таблицу"));
    await expect(page).toHaveURL(/\/tables\/[^/?]+/);
    return check(button(main(page), "Обновить сейчас"));
  },
  "tables-system-refresh": (page) => stepFlows["tables-system-copy"](page),
  "sales-geo-geo-coverage": async (page) => {
    await filter(page, "Площадка", "WB");
    await check(
      main(page).getByRole("heading", { name: "Страны", exact: true }),
    );
    return check(
      main(page).getByRole("heading", { name: "Склады", exact: true }),
    );
  },
  "sales-prices-prices": async (page) => {
    await filter(page, "Площадка", "WB");
    await click(button(main(page), "Изменить цену"));
    await field(dialog(page), "Цена WB до скидки, ₽").fill("520");
    await check(button(dialog(page), "Создать черновик"));
    return check(dialog(page));
  },
  "sales-prices-promo-review": async (page) => {
    await filter(page, "Площадка", "WB");
    await click(button(main(page), "Участвовать в акции"));
    await field(dialog(page), "ID акции").fill("2026");
    await field(dialog(page), "Цена в акции, ₽").fill("449");
    return check(dialog(page));
  },
  "team-processes-process-result": async (page) => {
    await click(button(main(page), "Зафиксировать результат"));
    await field(dialog(page), "Документ или основание").fill(
      "Учебный лист сверки №12",
    );
    await field(dialog(page), "Описание результата").fill(
      "Состав и масса совпадают с упаковкой.",
    );
    return check(dialog(page));
  },
  "team-chats-chat-object": async (page) => {
    await click(button(main(page), /^Запуск линии без сахара/));
    return check(button(main(page), "Сверить поставку арахиса"));
  },
  "settings-parameter-history-result": async (page) => {
    await click(button(main(page), "Журнал изменений"));
    return check(main(page).getByRole("combobox", { name: /групп/i }).first());
  },
  "site-brand-links": async (page) => {
    await click(main(page).getByRole("tab", { name: "Бренд", exact: true }));
    return check(field(main(page), "Страница бренда · Wildberries"));
  },
  "home-overview-day-focus": (page) => check(main(page).locator(".day-inputs")),
  "home-overview-day-layout": async (page) => {
    await click(text(main(page), "Настроить экран"));
    await check(button(main(page), "Сбросить к стандартному"));
    return check(
      main(page).locator("[data-block]").filter({ visible: true }).first(),
    );
  },
  "home-overview-day-kpi": async (page) => {
    const metric = main(page)
      .locator(".p3-kpis .kpi")
      .filter({ hasText: "Выручка" })
      .first();
    await click(metric.locator('[title="Почему так"]').first());
    return check(dialog(page));
  },
  "home-overview-day-decision": async (page) => {
    await click(button(main(page), /^Решения/));
    await click(button(page, "Открыть действие"));
    return check(dialog(page));
  },
  "products-registry-find": async (page) => {
    const search = field(main(page), "Поиск товара");
    await search.fill("OLD-TO-10");
    await check(
      main(page).locator("[data-focus-key^=product-preview]").first(),
    );
    return search;
  },
  "products-registry-pause": (page) => legacyFlows["product-pause"](page),
  "products-registry-resume": async (page) => {
    await filter(page, "Статус", "Отключённые (все)");
    await field(main(page), "Поиск товара").fill("TO-SUMMER");
    await openProduct(page, "doc-paused");
    await click(button(main(page), "Вернуть в работу"));
    return check(dialog(page));
  },
  "products-registry-bulk-tags": async (page) => {
    await check(chooseProduct(page));
    await main(page)
      .getByRole("checkbox", {
        name: "Выбрать Арахис с морской солью",
        exact: true,
      })
      .check();
    await main(page)
      .getByRole("checkbox", {
        name: "Выбрать Арахис печёный с паприкой",
        exact: true,
      })
      .check();
    await click(button(main(page), "Назначить метки"));
    await check(page.getByRole("combobox", { name: "Действие с метками" }));
    const form = page.getByRole("dialog", { name: "Метки выбранных товаров" });
    const tag = form.getByRole("checkbox", { name: "Сезонное", exact: true });
    await tag.click();
    await expect(tag).toHaveAttribute("aria-checked", "true");
    return check(form);
  },
  "products-registry-pulse": async (page) => {
    await openProduct(page);
    await click(main(page).getByRole("tab", { name: "Пульт", exact: true }));
    await check(main(page).locator(".ms1-pulse-charts").first());
    await check(text(main(page), "WB"));
    return check(main(page).locator(".ms1-pulse-charts .card").first());
  },
  "products-audit-audit-coverage": async (page) => {
    await openWork(page, "/products/issues?tab=audit");
    return check(
      main(page)
        .getByText(/Проверено \d+ из \d+/)
        .filter({ visible: true })
        .first(),
    );
  },
  "products-matching-link": async (page) => {
    const form = await legacyFlows["product-link"](page);
    await field(form, "Единиц товара в карточке площадки").fill("2");
    return form;
  },
  "products-matching-link-result": async (page) => {
    await filter(page, "Показать", "С привязанным товаром");
    await field(main(page), "Поиск карточки площадки").fill("TO-151");
    return check(row(page, "TO-151"));
  },
  "products-matching-linked": async (page) => {
    const linked = await stepFlows["products-matching-link-result"](page);
    await click(button(linked, "Действия с карточкой"));
    await click(page.getByRole("menuitem", { name: "История привязок" }));
    return check(dialog(page));
  },
  "products-matrix-matrix-upload": (page) => matrixPreview(page, "matrix.xlsx"),
  "products-matrix-matrix-code": (page) => legacyFlows["matrix-code"](page),
  "products-matrix-matrix-bundle": async (page) => {
    const form = await legacyFlows["matrix-bundle"](page);
    await click(button(form, "Добавить компонент"));
    await check(field(form, "Количество"));
    return form;
  },
  "products-import-import": (page) => importWorkbook(page, true),
  "imports-file-mapping": (page) => importWorkbook(page),
  "imports-file-preview": (page) => importWorkbook(page, true),
  "settings-import-result": (page) => importWorkbook(page, true),
  "tasks-list-create": async (page) => {
    const form = await legacyFlows["task-create"](page);
    await form
      .getByRole("textbox")
      .first()
      .fill("Передать три проверенных макета WB");
    return form;
  },
  "tasks-list-approve": openTask,
  "tasks-list-return": async (page) => {
    await openTask(page);
    const comment = field(page, "Комментарий к решению");
    await comment.fill("Добавьте дату сверки по накладной.");
    await check(button(page, "Вернуть на доработку"));
    return comment;
  },
  "tasks-kanban-board-blocked": openTask,
  "finance-close-close": async (page) => {
    const [year, month] = monthOffset(-1).split("-").map(Number);
    const ready = new Date(Date.UTC(year, month - 6, 1))
      .toISOString()
      .slice(0, 7);
    await openWork(page, "/finance?tab=close&month=" + ready);
    await click(button(main(page), "Закрыть месяц"));
    await field(dialog(page), "Комментарий и основание").fill(
      "Проверены документы и начисления учебного месяца",
    );
    await expect(button(dialog(page), "Подтвердить закрытие")).toBeEnabled();
    return check(dialog(page));
  },
  "finance-close-closed-result": async (page) => {
    await closeMonth(page);
    return check(text(main(page), "Месяц закрыт"));
  },
  "finance-close-close-reopen": async (page) => {
    await closeMonth(page);
    await click(button(main(page), "Открыть корректировку"));
    await field(dialog(page), "Комментарий и основание").fill(
      "Учебная сверка после уточнения накладной",
    );
    return check(dialog(page));
  },
  "finance-costs-costs": (page) => legacyFlows["finance-costs"](page),
  "feedback-feed-review-editor": async (page) => {
    const reviews = main(page)
      .locator(".p11-row")
      .filter({ hasText: "После перевозки шов пачки разошёлся." });
    await click(button(reviews, "Ответить"));
    await field(dialog(page), "Ответ покупателю").fill(
      "Спасибо, что сообщили. Проверим упаковку партии.",
    );
    return check(dialog(page));
  },
  "feedback-feed-review-confirm": (page) =>
    legacyFlows["feedback-review"](page),
  "feedback-feed-question-filter": async (page) => {
    await click(button(main(page), "Ещё фильтры"));
    await filter(page, "Тип обращения", "Вопрос");
    if (!(await dialog(page).isVisible()))
      await click(button(main(page), "Ещё фильтры"));
    return check(dialog(page));
  },
  "feedback-feed-question-answer": async (page) => {
    await openWork(page, "/feedback?tab=feed&kind=question");
    const question = main(page)
      .locator(".p11-row")
      .filter({ hasText: "Сколько пачек арахиса в коробке?" });
    await click(button(question, "Ответить"));
    await field(dialog(page), "Ответ покупателю").fill(
      "В коробке 12 пачек по 150 г.",
    );
    await dialog(page)
      .getByRole("checkbox", { name: "Ответ проверен", exact: true })
      .check();
    await click(button(dialog(page), "Проверить и отправить"));
    return check(page.locator(".p11-preview"));
  },
  "feedback-templates-form": (page) => legacyFlows["feedback-template"](page),
  "autopilot-rules-form": (page) => legacyFlows["auto-rule"](page),
  "settings-guide-result": (page) => legacyFlows["settings-guide"](page),
  "guide-management-closing": (page) => legacyFlows["finance-close"](page),
  "settings-user-disable-result": async (page) => {
    const identity = row(page, "doc-inactive");
    await check(identity.getByText(/Отключ/).first());
    return identity;
  },
  "settings-ai-result": async (page) => {
    const queue = main(page).getByRole("table", { name: "Очередь задач" });
    await check(queue.getByRole("rowheader", { name: /Объяснение блока/ }).first());
    return queue;
  },
  "guide-marketplace-morning-attention": async (page) => {
    const control = main(page).getByRole("checkbox", { name: /^Только требующие внимания/ });
    await control.check();
    return check(control);
  },
  "settings-profile-role-menu": async (page) => {
    return check(
      page.locator(".sidebar-profile").filter({ hasText: "Руководитель" }),
    );
  },
  "settings-platform-health-result": async (page) => {
    const list = main(page).locator(".platform-health-list");
    const disk = list.getByRole("listitem").filter({ hasText: "Место на диске" });
    const marketplaces = list.getByRole("listitem").filter({ hasText: "Потоки площадок" });
    await expect(disk).toContainText("Критично");
    await expect(marketplaces.getByRole("link", { name: "Открыть синхронизации" }))
      .toHaveAttribute("href", "/settings?tab=synchronizations");
    await expect(marketplaces).toContainText("Внимание");
    return mobileScreen(page) ? disk : list;
  },
  "settings-guide-read-result": async (page) => {
    await click(
      main(page).getByRole("link", { name: "Справочный центр", exact: true }),
    );
    await click(
      main(page).getByText("Настройки и профиль", { exact: true }).first(),
    );
    return check(main(page).getByTestId("help-article"));
  },
  "site-access-create": async (page) => {
    await cardAction(page, "Ключи доступа", "Создать ключ");
    await field(dialog(page), "Название ключа").fill("Учебная витрина");
    const origins = field(dialog(page), "Разрешённые адреса витрин, по одному в строке");
    await expect(origins).toHaveValue("");
    await origins.fill("https://quiet-oats.example");
    return check(dialog(page));
  },
  "site-access-server": async (page) => {
    await click(button(main(page), "Создать ключ"));
    await field(dialog(page), "Название ключа").fill("Учебный сервер");
    await filter(page, "Тип ключа", "Для сервера магазина (секретный)");
    return check(dialog(page));
  },
  "site-access-check": async (page) => {
    await click(button(main(page), "Проверить ключ"));
    await field(dialog(page), "Ключ для проверки").fill(fixtureSiteKey);
    await field(dialog(page), "Адрес витрины для проверки").fill(
      "https://quiet-oats.example",
    );
    await click(button(dialog(page), "Проверить ключ"));
    await check(
      dialog(page)
        .getByRole("status")
        .filter({ hasText: /Товаров: [1-9]/ }),
    );
    return check(dialog(page));
  },
  "site-access-revoke": (page) => shopRowAction(page, "Витрина «Тихий овёс»", "Отозвать"),
  "site-products-card": siteProduct,
  "site-products-photos": async (page) => {
    const product = await siteProduct(page);
    return check(product.getByText("Фото для магазина", { exact: true }).last());
  },
  "settings-site-preview-pane": async (page) => {
    const product = await siteProduct(page);
    return check(
      product.getByRole("region", { name: "Предпросмотр товара", exact: true }),
    );
  },
  "guide-first-setup-site": async (page) =>
    stepFlows["settings-site-preview-pane"](page),
};

export async function prepareStep(
  page: Page,
  shot: Shot,
  instruction?: string,
) {
  if (legacyFlows[shot.id]) return legacyFlows[shot.id](page);
  if (stepFlows[shot.id]) return stepFlows[shot.id](page);
  if (shotTargets[shot.id]) return exercise(page, shotTargets[shot.id]);
  const hint = shot.hint ?? shot.target;
  if (
    /^(?:testid:|selector:|role[=:]|(?:кнопк[ау]|вкладк[ау]|ссылк[ау]|поле|список|диалог|заголовок|строка) «[^»]+»(?: → |$))/i.test(
      hint,
    )
  ) {
    const hints = hint.split(/\s*→\s*/);
    for (const action of hints.slice(0, -1))
      await hintedElement(page, action).click({ timeout: 1600 });
    return hintedElement(page, hints.at(-1)!).first();
  }
  // Free-form instructions without an action can be verified by an exact UI label.
  // Actions that alter screen state must be listed above or scripted explicitly.
  if (
    instruction &&
    /^(?:сверьте|прочитайте|проверьте|сравните|найдите) /i.test(instruction) &&
    !/(?:нажмите|откройте|выберите|введите|после |сохраните)/i.test(instruction)
  ) {
    const names = [...hint.matchAll(/«([^»]+)»/g)].map(([, value]) => value);
    if (names.length) return exercise(page, names);
  }
  throw new Error(`${shot.id}: нужен сценарий для цели «${shot.target}»`);
}
