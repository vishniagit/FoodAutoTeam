import { join } from "node:path";
import {
  expect,
  test,
  type BrowserContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { helpAddress } from "../src/help/article";
import { articles } from "../src/help/articles";
import { captureInstruction } from "./gd-shots";
import { f1 } from "../src/sections/supply/f1-copy";

const origin = "http://127.0.0.1:13284";
const work = process.env.TMPDIR!;
const allowedWrites = new Set([
  "/api/v3/me/prefs",
  "/api/v3/views",
  "/api/v3/products/matrix/preview",
  "/api/v3/imports/inspect",
  "/api/v3/imports/preview",
  "/api/v3/supply/procurement/orders/preview",
  "/api/v3/feedback/send",
  "/api/v3/explain",
  "/api/v3/reports/query",
  "/api/v3/reports/chart-guidance",
]);
const product = "Арахис с замечаниями";
const chooseProduct = (page: Page) =>
  page
    .locator(
      '.p23-route:not([hidden]) [data-focus-key="product-preview:issues"]',
    )
    .first();
const matrixSearch = "Поиск по коду, ID, артикулу, SKU или ШК";

async function signIn(
  context: BrowserContext,
  role: string,
  blocked: string[],
) {
  await context.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) {
      if (request.resourceType() === "image")
        return route.fulfill({
          contentType: "image/svg+xml",
          body: '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
        });
      return route.abort();
    }
    if (
      request.method() === "GET" &&
      /^\/api\/v3\/pnl\/\d{4}-\d{2}\/close$/.test(url.pathname)
    ) {
      return route.fulfill({
        json: {
          month: url.pathname.split("/").at(-2),
          status: "draft",
          version: 1,
          source_hash: "gd-fixture",
          can_close: true,
          steps: ["Начисления площадок", "Документы", "Себестоимость"].map(
            (label, index) => ({
              code: ["marketplace", "sources", "costs"][index],
              label,
              state: "complete",
              issues: [],
            }),
          ),
        },
      });
    }
    if (
      !["GET", "HEAD"].includes(request.method()) &&
      !allowedWrites.has(url.pathname)
    ) {
      blocked.push(request.method() + " " + url.pathname);
      if (process.env.GD_DEBUG) console.warn("BLOCKED " + blocked.at(-1));
      return route.fulfill({
        status: 403,
        json: { detail: "Операция заблокирована на стенде GD" },
      });
    }
    return route.continue();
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

const button = (scope: Page | Locator, name: string | RegExp) =>
  scope.getByRole("button", { name, exact: typeof name === "string" }).first();
const tab = (page: Page, name: string) =>
  page.getByRole("tab", { name, exact: true }).first();
const field = (scope: Page | Locator, name: string) =>
  scope.getByLabel(name, { exact: true }).first();
const text = (scope: Page | Locator, value: string | RegExp) =>
  scope.getByText(value, { exact: typeof value === "string" }).first();
const link = (scope: Page | Locator, name: string) =>
  scope.getByRole("link", { name, exact: true }).first();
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
const filter = async (page: Page, label: string, value: string) => {
  const trigger = page
    .getByRole("combobox", { name: label, exact: true })
    .first();
  await trigger.click();
  await page.getByRole("option", { name: value, exact: true }).click();
  return trigger;
};
type Flow = (page: Page) => Promise<Locator>;

const flows: Record<string, Flow> = {
  "day-layout": async (page) => {
    const control = await click(button(page, "Настроить экран"));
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
    await click(button(page, "Отключить…"));
    await click(button(dialog(page), "Через месяц"));
    await check(button(dialog(page), /^Отключить 1/));
    return dialog(page);
  },
  "product-resume": async (page) => {
    await filter(page, "Статус", "Отключённые (все)");
    await field(main(page), "Поиск товара").fill("GD-PAUSED");
    await click(main(page).locator('[data-focus-key="product-preview:gd-paused"]'));
    await click(button(page, "Вернуть в работу"));
    return check(button(dialog(page), "Вернуть в работу"));
  },
  "product-audit": async (page) => {
    const filter = await click(
      page.getByText("Только с ошибками", { exact: true }).first(),
    );
    await check(tab(page, "Аудит карточек"));
    return filter;
  },
  "product-link": async (page) => {
    await field(main(page), "Поиск предложения").fill("GD-LINK");
    await click(button(row(page, "GD-LINK"), "Привязать"));
    await check(field(dialog(page), "Единиц товара в предложении"));
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "product-linked": async (page) => {
    await filter(page, "Показать", "Только привязанные");
    return check(row(page, "ISSUES"));
  },
  "matrix-upload": async (page) => {
    await page
      .locator('input[type="file"][accept=".xlsx"]')
      .setInputFiles(join(work, "matrix.xlsx"));
    const preview = page.getByRole("dialog", { name: "Расхождения матрицы и статусов" });
    const statuses = preview
      .locator("details")
      .filter({
        has: page.locator("summary").filter({ hasText: /^Статусы/ }),
      })
      .first();
    if (
      !(await statuses.evaluate(
        (element) => (element as HTMLDetailsElement).open,
      ))
    )
      await statuses.locator("summary").click();
    await statuses.getByRole("checkbox").first().check();
    await expect(button(preview, "Применить")).toBeEnabled();
    return statuses;
  },
  "matrix-code": async (page) => {
    await field(main(page), matrixSearch).fill("GD-BUNDLE");
    await click(button(row(page, "GD-BUNDLE"), "Сменить код"));
    await field(dialog(page), "Код Slim Team").fill("GD-BUNDLE-NEW");
    await field(dialog(page), "Причина").fill("Учебная проверка");
    await check(button(dialog(page), "Сохранить"));
    return dialog(page);
  },
  "matrix-bundle": async (page) => {
    await click(button(page, "Создать товар"));
    await field(dialog(page), "Код Slim Team").fill("GD-NEW-BUNDLE");
    await filter(page, "Вид", "Товар");
    await page.keyboard.press("Escape");
    await field(main(page), matrixSearch).fill("GD-BUNDLE");
    await click(button(row(page, "GD-BUNDLE"), "Изменить состав"));
    await click(button(dialog(page), "Добавить компонент"));
    await check(field(dialog(page), "Количество"));
    return dialog(page);
  },
  "matrix-export": async (page) => {
    const element = button(page, "Скачать матрицу")
      .or(link(page, "Скачать матрицу"))
      .first();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      element.click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/\.xlsx$/);
    return element;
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
  "task-overdue": async (page) => {
    await click(button(main(page), "Мои"));
    const control = await click(button(main(page), /Просроч/));
    await check(text(main(page), "Показано: 1 / 1"));
    return control;
  },
  "task-approve": async (page) => {
    await click(text(main(page), "Сверить поставку арахиса"));
    await check(button(page, "Согласовать"));
    return check(button(page, "Согласовать"));
  },
  "task-board": async (page) => {
    const board = await check(main(page).locator(".p3-tasks"));
    await click(text(board, "Сверить поставку арахиса"));
    await expect(page).toHaveURL(/task=gd-task|tasks\/gd-task/);
    await page.keyboard.press("Escape");
    return board;
  },
  "task-calendar": async (page) => {
    await click(button(main(page), /Следующий месяц/));
    await click(button(main(page), /Предыдущий месяц/));
    return check(main(page));
  },
  "sales-overview": async (page) => {
    await click(button(main(page), /^Период:/));
    await check(button(page, "7 дней"));
    return check(button(main(page), /^Период:/));
  },
  "sales-trends": async (page) => {
    const control = await click(button(main(page), /^Период:/));
    await click(button(page, "7 дней"));
    return control;
  },
  "sales-abc": async (page) => {
    await filter(page, "Площадка", "WB");
    return check(text(main(page), "ABC по выручке"));
  },
  "sales-funnel": async (page) => {
    await filter(page, "Площадка", "WB");
    return check(tab(page, "Воронка"));
  },
  "sales-signals": async (page) => {
    await filter(page, "Площадка", "WB");
    return check(tab(page, "Сигналы и фокус"));
  },
  "insights-seo": async (page) => {
    await check(tab(page, "Поиск и SEO"));
    return check(main(page).getByRole("table").first());
  },
  "ad-campaign": async (page) => {
    await check(tab(page, "Кампании площадок"));
    await filter(page, "Площадка", "WB");
    return click(button(main(page), /^Период:/));
  },
  "report-build": async (page) => {
    const control = page
      .getByRole("combobox", { name: "Источник", exact: true })
      .first();
    await control.click();
    await check(page.getByRole("option").first());
    await page.keyboard.press("Escape");
    return control;
  },
  "pnl-compare": async (page) => {
    const control = button(main(page), /^Месяц:/);
    await control.click();
    await check(page.getByRole("dialog").last());
    return control;
  },
  "finance-close": async (page) => {
    await click(button(main(page), /^Месяц:/));
    await page.keyboard.press("Escape");
    await click(button(main(page), "Закрыть месяц"));
    await field(dialog(page), "Комментарий и основание").fill(
      "Сверка учебного месяца",
    );
    return check(button(dialog(page), "Подтвердить закрытие"));
  },
  "finance-costs": async (page) => {
    await check(button(row(page, "ISSUES"), "История правок"));
    await click(button(row(page, "ISSUES"), "Новая версия"));
    await check(text(dialog(page), "Новая версия"));
    return check(dialog(page));
  },
  "finance-calendar": async (page) => {
    const control = await click(button(main(page), /^Месяц:/));
    await page.keyboard.press("Escape");
    return control;
  },
  "supply-stock": async (page) => {
    await field(main(page), "Поиск по названию или артикулу").fill("Арахис");
    return check(row(page, product));
  },
  "supply-order": async (page) => {
    await click(button(main(page), `Ещё: ${f1.groups.buying}`));
    await click(
      page.getByRole("menuitem", { name: "Заказы поставщикам", exact: true }),
    );
    await click(button(main(page), "Новый заказ"));
    await expect(dialog(page).getByText("Выберите поставщика", { exact: true })).toBeVisible();
    await filter(page, "Поставщик", "Учебный поставщик");
    await field(dialog(page), "Количество, шт.").fill("24");
    await field(dialog(page), "Цена за единицу, ₽").fill("100");
    await check(button(dialog(page), "Создать заказ"));
    return dialog(page);
  },
  "supply-warehouse": async (page) => {
    return check(tab(page, "Склад фулфилмента"));
  },
  "supply-suppliers": async (page) => {
    await field(main(page), "Поиск по названию или артикулу").fill("Учебный");
    return check(text(main(page), "Учебный поставщик"));
  },
  "feedback-review": async (page) => {
    await click(button(main(page), "Ещё фильтры"));
    await filter(page, "Тип обращения", "Отзыв");
    const filters = page.getByRole("dialog", { name: "Фильтры", exact: true });
    if (!(await filters.isVisible()))
      await click(button(main(page), "Ещё фильтры"));
    await click(button(filters, "Без ответа"));
    if (await filters.isVisible()) await click(button(filters, "Готово"));
    await click(button(main(page), "Открыть ответ"));
    await field(dialog(page), "Ответ покупателю").fill("Спасибо за ваш отзыв!");
    await dialog(page)
      .getByRole("checkbox", { name: "Ответ проверен", exact: true })
      .check();
    await click(button(dialog(page), "Отправить"));
    await check(button(dialog(page), "Подтвердить ответ"));
    return dialog(page);
  },
  "feedback-question": async (page) => {
    await click(button(main(page), "Ещё фильтры"));
    await filter(page, "Тип обращения", "Вопрос");
    if (
      !(await page
        .getByRole("dialog", { name: "Фильтры", exact: true })
        .isVisible())
    )
      await click(button(main(page), "Ещё фильтры"));
    return filter(page, "Срок ответа", "Срок истёк");
  },
  "feedback-template": async (page) => {
    await click(button(main(page), "Создать шаблон"));
    await field(dialog(page), "Название шаблона").fill("Учебный ответ");
    return check(dialog(page));
  },
  "auto-rule": async (page) => {
    await click(button(main(page), "Создать правило"));
    const enabled = dialog(page).getByRole("switch", { name: "Включено" });
    if ((await enabled.getAttribute("aria-checked")) === "true")
      await enabled.click();
    await enabled.click();
    await expect(enabled).toHaveAttribute("aria-checked", "true");
    return check(dialog(page));
  },
  "auto-log": async (page) => {
    await check(tab(page, "Журнал"));
    return click(button(main(page), "Обновить"));
  },
  "table-create": async (page) => {
    await click(button(main(page), "Создать таблицу"));
    return check(dialog(page));
  },
  "table-own": async (page) => {
    await click(tab(page, "Все таблицы"));
    const current = await click(tab(page, "Мои"));
    await expect(current).toHaveAttribute("aria-selected", "true");
    return current;
  },
  "table-shared": async (page) => {
    await click(tab(page, "Все таблицы"));
    const current = await click(tab(page, "Общие"));
    await expect(current).toHaveAttribute("aria-selected", "true");
    return current;
  },
  "factory-start": async (page) => {
    await click(button(main(page), /Арахис с замечаниями/));
    return check(text(main(page), "Товар и площадки"));
  },
  "factory-queue": async (page) => {
    await check(tab(page, "Очередь карточек"));
    return check(main(page));
  },
  "team-person": async (page) => {
    const search = field(main(page), "Поиск по имени или роли");
    await search.fill("Учебный сотрудник");
    await check(text(main(page), /Учебный сотрудник/));
    return search;
  },
  "team-workload": async (page) => {
    const week = field(main(page), "Неделя с");
    await week.fill("23.11.2026");
    await week.press("Tab");
    return check(row(page, "Учебный сотрудник · head"));
  },
  "marketing-placements": async (page) => {
    await check(tab(page, "Размещения"));
    await click(button(main(page), "Новое размещение"));
    return check(dialog(page));
  },
  "marketing-creators": async (page) => {
    await check(tab(page, "Блогеры"));
    await click(button(main(page), "Новый блогер"));
    return check(dialog(page));
  },
  "editor-packaging": async (page) =>
    check(
      main(page)
        .getByRole("heading", { name: "Упаковка", exact: true })
        .first(),
    ),
  "new-product-committee": async (page) => check(tab(page, "Комитет")),
  "import-file": async (page) => {
    await page
      .locator(".p23-route:not([hidden]) input[type=file]")
      .first()
      .setInputFiles(join(work, "import.csv"));
    await click(button(main(page), "Прочитать файл"));
    return check(text(main(page), "Куда загружаем"));
  },
  "ai-ready": async (page) => {
    await click(button(page, /^Фоновая очередь:/));
    const job = page
      .locator(".job-row")
      .filter({ hasText: "Объяснение блока" });
    await click(button(job, "Открыть результат"));
    await expect(page).toHaveURL(/ai_answer=gd-answer/);
    return check(
      dialog(page).getByText("Учебное объяснение сохранено.", { exact: true }),
    );
  },
  "ai-disabled": async (page) => check(tab(page, "ИИ")),
  "settings-synchronizations": async (page) => {
    await check(
      main(page)
        .getByRole("heading", { name: /Синхронизац/ })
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
    await expect(page.locator(".p12-tabs [role=tablist]").last()).toBeHidden();
    await expect(
      main(page).getByText("Глоссарий", { exact: true }).last(),
    ).toBeVisible();
    await page.emulateMedia({ media: "screen" });
    return control;
  },
};

test("пошаговые сценарии статей на стенде", async ({ page, context }) => {
  const blocked: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await signIn(context, "head", blocked);
  const scenarioById = new Map(
    Object.entries(articles).flatMap(([section, article]) =>
      (article.topics ?? []).flatMap((topic) =>
        topic.scenarios.map(
          (scenario) => [scenario.id, { section, topic, scenario }] as const,
        ),
      ),
    ),
  );
  const selected = process.env.GD_CASES?.split(",");
  const failures: string[] = [];
  for (const [id, flow] of Object.entries(flows)) {
    if (selected && !selected.includes(id)) continue;
    await test.step(id, async () => {
      try {
        const item = scenarioById.get(id);
        if (!item) throw new Error("Сценарий отсутствует в статье");
        await page.goto(helpAddress(item.section, item.topic.id), {
          waitUntil: "domcontentloaded",
        });
        await expect(
          main(page).getByRole("heading", {
            name: item.scenario.title,
            exact: true,
          }),
        ).toBeVisible();
        await link(
          main(page),
          item.topic.href.includes("?tab=")
            ? "Открыть вкладку"
            : "Открыть экран",
        ).click();
        await expect(page).toHaveURL(
          new RegExp(
            "/" + item.topic.href.split("/")[1].split("?")[0] + "(?:[/?]|$)",
          ),
        );
        const target = await flow(page);
        if (item.scenario.shot) await captureInstruction(page, target, id);
        console.log("OK " + id);
      } catch (error) {
        failures.push(id + " — " + String(error));
        console.warn(failures.at(-1));
        if (process.env.GD_DEBUG) {
          console.log(
            "SCREEN " +
              id +
              " " +
              (
                await main(page)
                  .first()
                  .innerText({ timeout: 1000 })
                  .catch(() => "")
              )
                .slice(0, 2400)
                .replaceAll("\n", " | "),
          );
          console.log(
            "DIALOG " +
              id +
              " " +
              (
                await dialog(page)
                  .innerText({ timeout: 1000 })
                  .catch(() => "")
              )
                .slice(0, 1500)
                .replaceAll("\n", " | "),
          );
        }
      }
    });
  }
  expect(blocked).toEqual([]);
  expect(errors).toEqual([]);
  expect(failures).toEqual([]);
});

for (const role of ["head", "manager", "designer"]) {
  test(
    "справка, поиск и инструкция для роли " + role,
    async ({ page, context }) => {
      const blocked: string[] = [];
      await signIn(context, role, blocked);
      await page.goto("/products");
      await click(tab(page, "Матрица"));
      await click(button(page, /^Справка по разделу:/));
      await expect(page).toHaveURL(/\/help\?section=products#products-matrix$/);
      await expect(
        page.locator(".p23-route:not([hidden]) #products-matrix"),
      ).toBeFocused();
      await page.keyboard.press("Control+k");
      await page
        .getByRole("combobox", { name: "Поиск и команды" })
        .fill("внутренний id");
      await click(
        page.getByRole("option", { name: /Справка: Товары и сопоставление/ }),
      );
      await expect(page).toHaveURL(/section=products/);
      await page.goto("/settings?tab=guide");
      await link(main(page), "Глоссарий").click();
      await expect(page).toHaveURL(/#guide-glossary$/);
      if (role === "head")
        await expect(
          link(main(page), "Первая настройка платформы"),
        ).toBeVisible();
      else
        await expect(
          link(main(page), "Первая настройка платформы"),
        ).toHaveCount(0);
      if (role === "head") {
        await page.goto("/help?section=home#home-overview");
        await main(page).locator("summary").click();
        await click(link(main(page), "Знакомство с разделом"));
        for (let step = 0; step < 3; step += 1) {
          await click(button(dialog(page), "Далее"));
        }
        await click(link(dialog(page), "Подробная инструкция"));
        await expect(page).toHaveURL(/\/help\?section=home#home-overview$/);
      }
      expect(blocked).toEqual([]);
    },
  );
}
