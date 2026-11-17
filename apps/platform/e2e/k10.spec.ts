import {
  test,
  expect,
  type BrowserContext,
  type Page,
  type Locator,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
const origin = "http://127.0.0.1:13184";
async function login(context: BrowserContext, role = "head", theme = "light") {
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: { login: "k10-" + role, password: "K10-fixture-password" },
    },
  );
  expect(response.status()).toBe(200);
  const me = await (await context.request.get(origin + "/api/v3/me")).json();
  expect(
    (
      await context.request.put(origin + "/api/v3/me/prefs", {
        headers: { Origin: origin },
        data: {
          ...me.prefs,
          theme,
          reduced_motion: true,
          direction: "b",
          accent: "graphite",
          appearance_v6: true,
          open_tabs: [],
          help_progress: Object.fromEntries(
            ["shell", "tasks", "settings", "autopilot"].map((s) => [
              s + "-v1",
              "skipped",
            ]),
          ),
          tasks: {
            scope: "team",
            status: "active",
            source: "",
            overdue: false,
            assignee_id: "",
            view: "list",
          },
        },
      })
    ).status(),
  ).toBe(200);
}
async function choose(
  page: Page,
  root: Page | Locator,
  label: string,
  option: string,
) {
  await root.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}
test.beforeEach(async ({ context }) => {
  await expect.poll(async () => (await context.request.get(origin + "/api/v3/me")).status(), { timeout: 30_000 }).toBe(401);
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v3/events")
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": K10\n\n",
      });
    return ["127.0.0.1", "localhost"].includes(url.hostname)
      ? route.continue()
      : route.abort();
  });
});
test("head creates a type, reorders its stages, edits and hides it", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/settings?tab=task-types");
  await page.getByRole("button", { name: "Создать тип", exact: true }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel("Название", { exact: true }).fill("Приёмка K10");
  await choose(page, panel, "Роль", "Менеджер маркетплейсов");
  await choose(page, panel, "Приоритет", "Высокий");
  await panel.getByLabel("Срок, дней", { exact: true }).fill("2");
  for (const [index, name] of ["Подготовка K10", "Готово K10"].entries()) {
    await panel
      .getByRole("button", { name: "Добавить: Этапы", exact: true })
      .click();
    await panel.getByLabel(`Этапы: ${index + 1}`, { exact: true }).fill(name);
  }
  await panel
    .getByRole("button", { name: "Добавить: Шаблон чек-листа", exact: true })
    .click();
  await panel
    .getByLabel("Шаблон чек-листа: 1", { exact: true })
    .fill("Проверить документы");
  const stages = panel.getByRole("list", { name: "Этапы", exact: true });
  await stages.getByRole("button", { name: "Выше: 2", exact: true }).click();
  const saved = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/task-types/company") &&
      r.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "Сохранить", exact: true }).click();
  const created = await (await saved).json();
  expect(created.stages).toEqual(["Готово K10", "Подготовка K10"]);
  expect(created.checklist).toEqual(["Проверить документы"]);
  await page
    .getByRole("button", { name: "Открыть: Приёмка K10", exact: true })
    .click();
  await page.getByRole("switch", { name: "Скрыть тип", exact: true }).click();
  await panel.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText("Тип скрыт", { exact: true })).toBeVisible();
});
test("task form defaults, quick create, inspector stages and scoped fields", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/tasks?view=all");
  await page
    .getByRole("button", { name: "Создать задачу", exact: true })
    .click();
  const form = page.getByRole("dialog");
  await choose(page, form, "Тип", "Запуск акции");
  await expect(
    form.getByRole("combobox", { name: "Роль", exact: true }),
  ).toContainText("Менеджер");
  await expect(
    form.getByRole("combobox", { name: "Приоритет", exact: true }),
  ).toContainText("Высокий");
  await form
    .getByLabel("Название задачи", { exact: true })
    .fill("Новая акция K10");
  const saved = page.waitForResponse(
    (r) => r.url().endsWith("/v3/tasks") && r.request().method() === "POST",
  );
  await form.getByRole("button", { name: "Создать", exact: true }).click();
  const task = await (await saved).json();
  expect(task.type_code).toBe("c_launch");
  expect(task.stage).toBe("Подготовка");
  expect(task.checklist).toHaveLength(2);
  const panel = page.locator(".task-inspector");
  await expect(panel).toBeVisible();
  await choose(page, panel, "Этап", "Запущена");
  await expect(
    panel.getByRole("combobox", { name: "Этап", exact: true }),
  ).toContainText("Запущена");
  await expect(panel.getByLabel("Проект", { exact: true })).toBeVisible();
  await expect(panel.getByLabel("Бюджет акции", { exact: true })).toBeVisible();
  await expect(
    panel.getByRole("switch", { name: "Макет утверждён", exact: true }),
  ).toHaveCount(0);
  await panel.getByLabel("Бюджет акции", { exact: true }).fill("250,5");
  await panel
    .getByRole("button", { name: "Сохранить: Бюджет акции", exact: true })
    .click();
  await expect(
    panel.getByRole("button", { name: "Сохранить: Бюджет акции", exact: true }),
  ).toHaveCount(0);
  await page.route("**/api/v3/tasks/*/stage", (route) =>
    route.fulfill({
      status: 422,
      json: { detail: "Такого этапа нет у типа задачи" },
    }),
  );
  await choose(page, panel, "Этап", "Итоги");
  await expect(panel.getByRole("alert")).toHaveText(
    "Такого этапа нет у типа задачи",
  );
  await expect(
    panel.getByRole("combobox", { name: "Этап", exact: true }),
  ).toContainText("Запущена");
  await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  const quick = page.locator(".p31-quick");
  await choose(page, quick, "Тип", "Запуск акции");
  await quick
    .getByLabel("Новая задача…", { exact: true })
    .fill("Быстрая акция K10");
  await choose(page, quick, "Приоритет", "Обычный");
  const quickSaved = page.waitForResponse(
    (r) => r.url().endsWith("/v3/tasks") && r.request().method() === "POST",
  );
  await quick.getByRole("button", { name: "Добавить", exact: true }).click();
  expect((await (await quickSaved).json()).priority).toBe("normal");
});
test("board groups a single custom type by stages and accepts drag", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/tasks?view=all");
  await page.getByRole("button", { name: /^Фильтры/, exact: false }).click();
  await choose(page, page.locator(".task-filters"), "Тип", "Запуск акции");
  await page
    .locator(".task-filters")
    .getByRole("button", { name: "Применить", exact: true })
    .click();
  await page.getByRole("button", { name: "Вид", exact: true }).click();
  await page.getByRole("tab", { name: "Доска", exact: true }).click();
  await page.getByRole("button", { name: "По этапам", exact: true }).click();
  await expect(
    page.locator('.p31-group[data-group="Подготовка"]'),
  ).toBeVisible();
  const card = page.locator('[data-task-id="k10-task-0"]').first();
  const transfer = await page.evaluateHandle(() => new DataTransfer());
  await card.dispatchEvent("dragstart", { dataTransfer: transfer });
  await page
    .locator('.p31-group[data-group="Итоги"]')
    .dispatchEvent("drop", { dataTransfer: transfer });
  await expect(
    page
      .locator('.p31-group[data-group="Итоги"] [data-task-id="k10-task-0"]')
      .first(),
  ).toBeVisible();
});
test("automations trial, validation, toggle, history and all action types", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/autopilot?tab=automations");
  await page
    .getByRole("button", {
      name: "Открыть: Срочное → руководителю",
      exact: true,
    })
    .click();
  const panel = page.getByRole("dialog");
  await panel
    .getByRole("button", { name: "Проверить на прошлых событиях", exact: true })
    .click();
  await expect(panel.getByText(/Сработало бы \d+ раз из \d+/)).toBeVisible();
  await panel.getByLabel("Название", { exact: true }).fill("Изменено K10");
  await expect(panel.getByText(/Сработало бы/)).toHaveCount(0);
  await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  const toggle = page.getByRole("switch", {
    name: "Правило включено: Срочное → руководителю",
    exact: true,
  });
  // T10 cannot serialize last_run_at in its update audit. Keep the error
  // visible; never present a failed update as a successful toggle.
  const rejected = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/automations/k10-rule") &&
      r.request().method() === "PATCH",
  );
  await toggle.click();
  expect((await rejected).status()).toBe(500);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await page
    .getByRole("button", {
      name: "История срабатываний: Срочное → руководителю",
      exact: true,
    })
    .click();
  await expect(
    panel.getByText("Роль получателя больше недоступна", { exact: false }),
  ).toBeVisible();
  await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page
    .getByRole("button", { name: "Создать правило", exact: true })
    .click();
  await panel.getByLabel("Название", { exact: true }).fill("Сезон K10");
  await choose(page, panel, "Когда", "Товар поставлен на паузу");
  await panel
    .getByRole("button", { name: "Добавить условие", exact: true })
    .click();
  await choose(page, panel, "Поле 1", "Причина");
  await choose(page, panel, "Оператор 1", "пусто");
  await expect(panel.getByLabel("Значение 1", { exact: true })).toHaveCount(0);
  await choose(page, panel, "Оператор 1", "равно");
  await panel.getByLabel("Значение 1", { exact: true }).fill("season");
  await panel
    .getByRole("button", { name: "Добавить действие", exact: true })
    .click();
  await panel
    .getByLabel("Название задачи", { exact: true })
    .fill("Вывезти остаток: ");
  await panel
    .getByRole("button", { name: "Название товара", exact: true })
    .click();
  await choose(page, panel, "Роль", "Логист");
  await panel
    .getByRole("button", { name: "Добавить действие", exact: true })
    .click();
  await choose(page, panel, "Действие 2", "Заполнить своё поле");
  await choose(page, panel, "Поле", "Сезон");
  await choose(page, panel, "Значение", "Зима");
  const saved = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/automations") && r.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await saved).status()).toBe(201);
  await expect(page.getByText("Сезон K10", { exact: true })).toBeVisible();
  const freshToggle = page.getByRole("switch", {
    name: "Правило включено: Сезон K10",
    exact: true,
  });
  await freshToggle.click();
  await expect(freshToggle).toHaveAttribute("aria-checked", "false");
  await freshToggle.click();
  await expect(freshToggle).toHaveAttribute("aria-checked", "true");
});
test("task-fields creation sends scope and labels its type", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/settings?tab=custom-fields");
  await choose(page, page, "Для типа", "Запуск акции");
  await page
    .getByRole("button", { name: "Добавить поле", exact: true })
    .click();
  const panel = page.getByRole("dialog");
  await panel
    .getByLabel("Название поля", { exact: true })
    .fill("Канал акции K10");
  const saved = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/custom-fields") && r.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await (await saved).json()).scope).toBe("c_launch");
  await expect(
    page.getByText("Канал акции K10", { exact: true }),
  ).toBeVisible();
});
test("empty automation examples and manager read-only type inspector", async ({
  page,
  context,
}) => {
  await login(context);
  const catalog = await (
    await context.request.get(origin + "/api/v3/automations")
  ).json();
  await page.route("**/api/v3/automations", (route) =>
    route.request().method() === "GET"
      ? route.fulfill({ json: { ...catalog, items: [] } })
      : route.continue(),
  );
  await page.goto("/autopilot?tab=automations");
  for (const [index, label] of [
    "Срочная задача → уведомить руководителя",
    "Товар на паузе по сезону → задача логисту вывезти остаток",
    "Задача выполнена → уведомить автора роли",
  ].entries()) {
    await page.getByRole("button", { name: label, exact: true }).click();
    const panel = page.getByRole("dialog");
    await expect(panel.getByLabel("Название", { exact: true })).toHaveValue(
      label,
    );
    if (index === 2) {
      await expect(
        panel.getByText(
          "Роль автора недоступна в событии. Выберите роль получателя явно.",
          { exact: true },
        ),
      ).toBeVisible();
      await panel
        .getByRole("button", {
          name: "Проверить на прошлых событиях",
          exact: true,
        })
        .click();
      await expect(panel.getByRole("alert")).toBeVisible();
    }
    await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  }
  await login(context, "marketplace_manager");
  await page.goto("/settings?tab=task-types");
  await page
    .getByRole("button", { name: "Открыть: Запуск акции", exact: true })
    .click();
  await expect(
    page.getByRole("dialog").getByLabel("Название", { exact: true }),
  ).toBeDisabled();
  await expect(
    page
      .getByRole("dialog")
      .getByRole("button", { name: "Сохранить", exact: true }),
  ).toHaveCount(0);
});
for (const role of ["head", "marketplace_manager"])
  for (const theme of ["light", "dark"])
    for (const width of [1440, 390]) {
      test(`screens: ${role}, ${theme}, ${width}`, async ({
        page,
        context,
      }) => {
        await login(context, role, theme);
        await page.setViewportSize({ width, height: 1000 });
        for (const [name, route] of [
          ["tasks", "/tasks?view=all"],
          ["types", "/settings?tab=task-types"],
          ["automations", "/autopilot?tab=automations"],
        ]) {
          await page.goto(route);
          await expect(page.locator("main")).toBeVisible();
          await expect(page.locator("main .skeleton")).toHaveCount(0);
          if (role === "marketplace_manager") {
            await expect(
              page.getByRole("button", { name: "Создать тип", exact: true }),
            ).toHaveCount(0);
            await expect(
              page.getByRole("button", {
                name: "Создать правило",
                exact: true,
              }),
            ).toHaveCount(0);
          }
          expect((await new AxeBuilder({ page }).analyze()).violations).toEqual(
            [],
          );
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth + 1,
            ),
          ).toBe(true);
          if (role === "head") {
            if (name === "tasks")
              await page
                .locator('[data-task-id="k10-task-0"] [data-action="open"]')
                .click();
            if (name === "types")
              await page
                .getByRole("button", {
                  name: "Открыть: Запуск акции",
                  exact: true,
                })
                .click();
            if (name === "automations")
              await page
                .getByRole("button", {
                  name: "Открыть: Срочное → руководителю",
                  exact: true,
                })
                .click();
            await expect(page.getByRole("dialog")).toBeVisible();
            expect(
              (await new AxeBuilder({ page }).analyze()).violations,
            ).toEqual([]);
            mkdirSync("../../docs/platform/reports/K10-shots", {
              recursive: true,
            });
            await page.screenshot({
              path: `../../docs/platform/reports/K10-shots/${name}-${theme}-${width}.png`,
            });
          }
        }
      });
    }
