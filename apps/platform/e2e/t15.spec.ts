import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
const origin = "http://127.0.0.1:13202",
  shots = resolve("../../docs/platform/reports/T15-shots");
mkdirSync(shots, { recursive: true });
async function login(context: BrowserContext, role = "head") {
  const r = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "t15-" + role, password: fixturePassword() },
  });
  expect(r.status()).toBe(200);
}
async function createTask(context: BrowserContext, title: string) {
  const response = await context.request.post(origin + "/api/v3/tasks", {
    headers: { Origin: origin },
    data: {
      title,
      role: "marketplace_manager",
      assignee_id: "t15-manager",
      priority: "normal",
    },
  });
  expect(response.status()).toBe(201);
  return response.json();
}
async function screenshot(page: Page, name: string) {
  await page.screenshot({
    path: resolve(shots, name + ".png"),
    fullPage: true,
  });
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return ["127.0.0.1", "localhost"].includes(url.hostname) ||
      ["data:", "blob:"].includes(url.protocol)
      ? route.continue()
      : route.abort();
  });
  await context.route("**/api/v3/me", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({
      response,
      json: {
        ...data,
        prefs: {
          ...data.prefs,
          open_tabs: [],
          help_progress: Object.fromEntries(
            ["shell", "tasks", "team", "settings"].map((key) => [
              key + "-v1",
              "skipped",
            ]),
          ),
        },
      },
    });
  });
  await login(context);
});
test("QuickCreate: каждый понедельник, серия из инспектора", async ({
  page,
}) => {
  await page.goto("/tasks?view=all&scope=team");
  await page
    .getByLabel("Новая задача…", { exact: true })
    .fill("Еженедельная проверка каждый понедельник");
  await expect(
    page.getByRole("combobox", { name: "Повторять", exact: true }),
  ).toHaveText("Каждую неделю");
  const created = page.waitForResponse(
    (r) => r.url().endsWith("/api/v3/tasks") && r.request().method() === "POST",
  );
  await page.getByLabel("Новая задача…", { exact: true }).press("Enter");
  const response = await created;
  expect(response.status()).toBe(201);
  const body = await response.json();
  expect(body.series.weekday).toBe(0);
  await page.goto("/tasks/" + body.id);
  await expect(page.getByText("Следующая:")).toBeVisible();
  await page
    .getByRole("button", { name: "Остановить серию", exact: true })
    .click();
  await expect(page.getByText(/Серия остановлена/)).toBeVisible();
  await screenshot(page, "01-recurring");
});
test("подзадачи, предупреждение родителя, закрыть все, пункт становится задачей", async ({
  page,
  context,
}) => {
  const parent = await createTask(context, "Запуск подзадач");
  await context.request.patch(origin + "/api/v3/tasks/" + parent.id, {
    headers: { Origin: origin },
    data: {
      version: parent.version,
      checklist: [{ key: "", label: "Подготовить обложку", done: false }],
    },
  });
  await page.goto("/tasks/" + parent.id);
  await page
    .getByRole("textbox", { name: "Новая подзадача", exact: true })
    .fill("Согласовать обложку");
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Подзадачи · 0 из 1", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Перевести в статус", exact: true })
    .click();
  await page.getByRole("option", { name: "В работе", exact: true }).click();
  await expect(
    page.getByRole("combobox", { name: "Перевести в статус", exact: true }),
  ).toHaveText("В работе");
  await page
    .getByRole("combobox", { name: "Перевести в статус", exact: true })
    .click();
  await page.getByRole("option", { name: "Готово", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "Есть открытые подзадачи",
  );
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Закрыть все", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Подзадачи · 1 из 1", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Сделать задачей", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Подзадачи · 1 из 2", exact: true }),
  ).toBeVisible();
  await screenshot(page, "02-subtasks");
});
test("зависимость и подтверждение начала", async ({ page, context }) => {
  const dependent = await createTask(context, "Проверка зависимости");
  await page.goto("/tasks/" + dependent.id);
  await page
    .getByRole("textbox", { name: "Поиск задач", exact: true })
    .fill("Проверка макета");
  await page
    .getByRole("button", { name: "Ждать эту задачу", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Проверка макета", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Перевести в статус", exact: true })
    .click();
  await page.getByRole("option", { name: "В работе", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Есть открытая блокирующая задача",
  );
  await page
    .getByRole("button", { name: "Всё равно начать", exact: true })
    .click();
  await expect(
    page.getByRole("combobox", { name: "Перевести в статус", exact: true }),
  ).toHaveText("В работе");
  await screenshot(page, "03-dependencies");
});
test("@упоминание, правка и личное уведомление", async ({ page, context }) => {
  await page.goto("/tasks/t15-parent");
  await page
    .getByRole("textbox", { name: "Текст комментария", exact: true })
    .fill("@Мария");
  await page
    .getByRole("button", { name: "Мария Менеджер", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Добавить комментарий", exact: true })
    .click();
  await expect(
    page.getByText("@Мария Менеджер", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Изменить комментарий", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "Текст комментария", exact: true })
    .fill("@Мария Менеджер посмотри обложку");
  await page
    .getByRole("button", { name: "Сохранить", exact: true })
    .last()
    .click();
  await expect(
    page.getByText("@Мария Менеджер посмотри обложку", { exact: true }),
  ).toBeVisible();
  await login(context, "manager");
  await page.goto("/tasks?view=all");
  await page
    .getByRole("button", { name: /^Уведомления/ })
    .first()
    .click();
  await expect(
    page.getByText("Вас упомянули: Запуск карточки", { exact: true }),
  ).toBeVisible();
  await screenshot(page, "04-mention-notification");
});
test("загрузка, список сотрудника и массовое назначение", async ({
  page,
  context,
}) => {
  const reassigned = await createTask(context, "Перераспределить проверку");
  await page.goto("/team?tab=workload");
  await expect(
    page.getByText("Закрыто за 7 дней", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Мария Менеджер", exact: true })
    .first()
    .click();
  await page
    .getByRole("link", { name: "Открытые задачи: Мария Менеджер", exact: true })
    .click();
  await expect(page).toHaveURL(/assignee_id=t15-manager/);
  const row = page.locator(`[data-task-id="${reassigned.id}"]`);
  await row.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Назначить", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("combobox", { name: "Значение", exact: true })
    .click();
  await page
    .getByRole("option", { name: "Без исполнителя", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Подтвердить|Применить/ })
    .click();
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(origin + "/api/v3/tasks/" + reassigned.id)
          ).json()
        ).assignee_id,
    )
    .toBeNull();
  await page.goto("/team?tab=workload");
  await screenshot(page, "05-workload");
});
test("настройки Telegram и компактные справочники", async ({ page }) => {
  await page.goto("/settings?tab=notifications");
  await expect(
    page.getByRole("heading", { name: "Задачи в Telegram", exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("Время дайджеста (МСК)")).toHaveValue("09:00");
  await page.getByText("Предпросмотр дайджеста", { exact: true }).click();
  await expect(page.locator(".t15-digest-preview")).toContainText(
    "Открыть в платформе",
  );
  await screenshot(page, "06-telegram-settings");
  await page.goto("/settings?tab=dictionaries");
  await expect(page.getByRole("columnheader", { name: /^Тип/ })).toBeVisible();
  await screenshot(page, "07-dictionaries");
});
