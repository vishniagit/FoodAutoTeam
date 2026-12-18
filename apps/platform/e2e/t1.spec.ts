import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
const origin = "http://127.0.0.1:13190";
const evidence = resolve("../../docs/platform/reports/T1-evidence");
async function login(context: BrowserContext, role: string) {
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: { login: "t1-" + role, password: fixturePassword() },
    },
  );
  expect(response.status()).toBe(200);
  const me = await (await context.request.get(origin + "/api/v3/me")).json();
  const prefs = await context.request.put(origin + "/api/v3/me/prefs", {
    headers: { Origin: origin },
    data: {
      ...me.prefs,
      help_progress: { "shell-v1": "skipped", "tasks-v1": "skipped" },
      tasks: {
        ...me.prefs.tasks,
        view: "list",
        scope: "team",
        status: "active",
        source: "",
        assignee_id: "",
        overdue: false,
      },
      open_tabs: [],
    },
  });
  expect(prefs.status()).toBe(200);
}
async function view(page: Page, label: string) {
  await page
    .getByRole("combobox", { name: "Представление", exact: true })
    .click();
  await page.getByRole("option", { name: label, exact: true }).click();
}
test.beforeEach(async ({ context }) => {
  mkdirSync(evidence, { recursive: true });
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
test("header, collapsed rule group, Moscow calendar and versioned drag", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await page.goto("/tasks");
  await expect(
    page.getByRole("combobox", { name: "Представление", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("tab", { name: "Доска", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".p31-more")).toHaveCount(0);
  const group = page.getByRole("button", {
    name: "Склад: 8 товаров требуют внимания",
    exact: true,
  });
  await expect(group).toHaveAttribute("aria-expanded", "false");
  await expect(page.locator('[data-task-id="t1-rule-0"]')).toHaveCount(0);
  await group.click();
  await expect(page.locator('[data-task-id="t1-rule-0"]')).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Отложить на неделю", exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Календарь", exact: true }).click();
  await expect(page.locator(".t1-calendar-chip").first()).toBeVisible();
  const initial = await (
    await context.request.get(origin + "/api/v3/tasks/t1-review")
  ).json();
  const date = new Date(initial.due_at);
  date.setUTCDate(date.getUTCDate() + 1);
  const day = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Moscow",
  }).format(date);
  const transfer = await page.evaluateHandle(() => new DataTransfer());
  const chip = page.getByRole("button", {
    name: "Проверить карточку товара",
    exact: true,
  });
  await chip.dispatchEvent("dragstart", { dataTransfer: transfer });
  await page
    .getByRole("region", { name: day, exact: true })
    .dispatchEvent("drop", { dataTransfer: transfer });
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(origin + "/api/v3/tasks/t1-review")
          ).json()
        ).version,
    )
    .toBeGreaterThan(initial.version);
});
test("head sends, manager approves, head sees result; designer cannot see chain", async ({
  browser,
  page,
  context,
}) => {
  await login(context, "head");
  const created = await context.request.post(origin + "/api/v3/tasks", {
    headers: { Origin: origin },
    data: {
      title: "Согласование T1 " + Date.now(),
      role: "marketplace_manager",
      assignee_id: "employee-marketplace_manager",
    },
  });
  expect(created.status()).toBe(201);
  const taskId = (await created.json()).id;
  await page.goto("/tasks?task=" + taskId);
  const panel = page.getByRole("dialog", { name: "Задачи", exact: true });
  await panel
    .getByRole("button", { name: "Отправить на согласование", exact: true })
    .click();
  await panel
    .getByRole("combobox", { name: "Согласующий", exact: true })
    .click();
  await page
    .getByRole("option", { name: "Менеджер маркетплейсов", exact: true })
    .click();
  await panel
    .getByRole("button", { name: "Отправить на согласование", exact: true })
    .click();
  await expect(panel.getByText("Ждёт решения", { exact: true })).toBeVisible();
  await expect(
    panel.getByRole("button", { name: "Согласовать", exact: true }),
  ).toHaveCount(0);
  await view(page, "Мои на согласовании");
  await expect(
    page.locator(`[data-task-id="${taskId}"]:visible`),
  ).toBeVisible();
  const manager = await browser.newContext();
  await login(manager, "marketplace_manager");
  const managerPage = await manager.newPage();
  await managerPage.goto(origin + "/tasks?view=approvals_mine&task=" + taskId);
  const managerPanel = managerPage.getByRole("dialog", {
    name: "Задачи",
    exact: true,
  });
  await managerPanel
    .getByRole("button", { name: "Вернуть на доработку", exact: true })
    .click();
  await expect(managerPanel.getByRole("alert")).toHaveText(
    "Для возврата или пропуска укажите причину",
  );
  await managerPanel
    .getByRole("textbox", { name: "Комментарий к решению", exact: true })
    .fill("Карточка проверена");
  await managerPanel
    .getByRole("button", { name: "Согласовать", exact: true })
    .click();
  await expect(
    managerPanel.getByText("Согласовано", { exact: true }).first(),
  ).toBeVisible();
  await page.goto("/tasks?task=" + taskId);
  await expect(
    page
      .getByRole("dialog", { name: "Задачи", exact: true })
      .getByText("Карточка проверена", { exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: evidence + "/approval-head-1440-light.png" });
  const designer = await browser.newContext();
  await login(designer, "designer");
  expect(
    (await designer.request.get(origin + "/api/v3/tasks/" + taskId)).status(),
  ).toBe(404);
  const designerPage = await designer.newPage();
  await designerPage.goto(origin + "/tasks?view=approvals_mine");
  await expect(
    designerPage.getByText("В этом представлении задач нет", { exact: true }),
  ).toBeVisible();
  await manager.close();
  await designer.close();
});
test("admin edits ordered templates in task settings", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  await page.goto("/tasks");
  await page
    .getByRole("button", { name: "Настройки задач", exact: true })
    .click();
  await page
    .getByRole("tab", { name: "Цепочки согласований", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Создать шаблон", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "Название шаблона", exact: true })
    .fill("Карточка · T1");
  await page.getByRole("button", { name: "Добавить шаг", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Шаг 2", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(
    page.getByText("Карточка · T1 · 2 · Активен", { exact: true }),
  ).toBeVisible();
});
test("light/dark × three densities and responsive evidence", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const audits: unknown[] = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await context.route("**/api/v3/me", async (route) => {
        const response = await route.fetch();
        const me = await response.json();
        me.prefs = {
          ...me.prefs,
          theme,
          density,
          open_tabs: [],
          tasks: {
            view: "list",
            scope: "team",
            status: "active",
            overdue: false,
            assignee_id: "",
            source: "",
          },
        };
        await route.fulfill({ response, json: me });
      });
      await context.route("**/api/v3/me/prefs", (route) =>
        route.fulfill({ json: route.request().postDataJSON() }),
      );
      for (const width of density === "comfort" ? [1440, 1920, 390] : [1440]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.goto("/tasks");
        await expect(page.locator('[data-task-id="t1-review"]')).toBeVisible();
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
        const audit = await new AxeBuilder({ page }).include("main").analyze();
        audits.push({ theme, density, width, violations: audit.violations });
        writeFileSync(evidence + "/axe.json", JSON.stringify(audits, null, 2));
        expect(audit.violations).toEqual([]);
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}/after-${width}-${theme}.png`,
          });
      }
      await context.unroute("**/api/v3/me");
    }
});
