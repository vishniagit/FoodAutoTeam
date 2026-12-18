import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const origin = "http://127.0.0.1:13170";
async function login(context: BrowserContext, role = "head", theme = "light") {
  expect(
    (
      await context.request.post(origin + "/api/auth/local/login", {
        headers: { Origin: origin },
        data: { login: "t1-" + role, password: fixturePassword() },
      })
    ).status(),
  ).toBe(200);
  const me = await (await context.request.get(origin + "/api/v3/me")).json();
  expect(
    (
      await context.request.put(origin + "/api/v3/me/prefs", {
        headers: { Origin: origin },
        data: {
          ...me.prefs,
          theme,
          accent: "graphite",
          collapsed: false,
          nav_pins: [],
          nav_groups: [],
          panel_width: 440,
          tasks: {
            ...me.prefs.tasks,
            scope: "team",
            view: "list",
            status: "active",
            source: "",
            assignee_id: "",
            overdue: false,
          },
          help_progress: { "shell-v1": "skipped", "tasks-v1": "skipped" },
        },
      })
    ).status(),
  ).toBe(200);
}
test.beforeEach(async ({ context }) => {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
});
test("every creation entry keeps the task visible, including an excluded view", async ({
  page,
  context,
}) => {
  const suffix = Date.now();
  const outsideTitle = `V6 задача вне согласований ${suffix}`,
    quickTitle = `V6 быстрая задача ${suffix}`,
    commandTitle = `V6 задача из команд ${suffix}`;
  await login(context);
  await page.goto("/tasks?view=approvals_mine");
  await page
    .getByRole("button", { name: "Создать задачу", exact: true })
    .click();
  const form = page.getByRole("dialog", { name: "Создать задачу" });
  await expect(
    form.getByRole("combobox", { name: "Исполнитель", exact: true }),
  ).toHaveText(/Я/);
  await form.getByLabel("Название задачи", { exact: true }).fill(outsideTitle);
  await form.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(
    page.getByText("Задача создана · не входит в «На согласовании у меня»", {
      exact: true,
    }),
  ).toBeVisible();
  const inspector = page.locator(".object-inspector");
  await expect(inspector).toBeVisible();
  await expect(
    inspector.locator(".unified-panel-heading").getByRole("heading", {
      name: outsideTitle,
      exact: true,
    }),
  ).toBeVisible();
  await inspector.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.goto("/tasks?view=all");
  await expect(
    page.getByRole("button", {
      name: outsideTitle,
      exact: true,
    }),
  ).toBeVisible();
  await page.keyboard.press("n");
  await expect(page.getByLabel("Новая задача…", { exact: true })).toBeFocused();
  await page.getByLabel("Новая задача…", { exact: true }).fill(quickTitle);
  await page.keyboard.press("Enter");
  await expect(page.locator(".object-inspector")).toBeVisible();
  await expect(
    page
      .locator(".object-inspector .unified-panel-heading")
      .getByRole("heading", { name: quickTitle }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Control+k");
  await page
    .getByRole("dialog", { name: "Поиск и команды" })
    .getByRole("option", { name: "Создать задачу", exact: true })
    .click();
  await page
    .getByRole("dialog", { name: "Создать задачу" })
    .getByLabel("Название задачи", { exact: true })
    .fill(commandTitle);
  await page
    .getByRole("dialog", { name: "Создать задачу" })
    .getByRole("button", { name: "Создать", exact: true })
    .click();
  await expect(
    page
      .locator(".object-inspector .unified-panel-heading")
      .getByRole("heading", { name: commandTitle }),
  ).toBeVisible();
});
test("navigation, persisted resize, neutral B and mobile More", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  await page.goto("/tasks?view=all");
  await page
    .getByRole("button", { name: "Закрепить: Товары", exact: true })
    .click();
  await expect(page.locator(".nav-favorites")).toContainText("Товары");
  await page.keyboard.press("Control+b");
  await expect(page.locator(".app-shell")).toHaveClass(/collapsed/);
  await expect(page.locator(".sidebar")).toHaveCSS("width", "64px");
  await page.keyboard.press("Control+b");
  await page
    .getByRole("button", { name: "Проверить карточку товара", exact: true })
    .click();
  const panel = page.locator(".task-inspector");
  await expect(panel).toHaveCSS("width", "440px");
  await panel.getByRole("separator", { name: "Ширина панели" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(panel).toHaveCSS("width", "456px");
  await page.reload();
  await expect(page.locator(".task-inspector")).toHaveCSS("width", "456px");
  await expect(page.locator("html")).toHaveAttribute("data-direction", "b");
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 960 });
  await page
    .getByRole("navigation", { name: "Рабочее пространство" })
    .getByRole("button", { name: "Ещё", exact: true })
    .click();
  await expect(page.locator(".mobile-navigation")).toBeVisible();
  await expect(
    page
      .locator(".mobile-navigation")
      .getByRole("button", { name: "Продажи", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Визуальное направление", { exact: true }),
  ).toHaveCount(0);
});
for (const role of ["head", "admin"])
  for (const width of [1440, 1920, 390])
    for (const theme of ["light", "dark"]) {
      test(`shell, task inspector, notifications and assistant AA: ${role}/${width}/${theme}`, async ({
        page,
        context,
      }) => {
        await page.setViewportSize({ width, height: 960 });
        await login(context, role, theme);
        await page.goto("/tasks?view=all");
        await expect(
          page.getByRole("button", {
            name: "Проверить карточку товара",
            exact: true,
          }),
        ).toBeVisible();
        const check = async () => {
          const result = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          expect(
            result.violations.map((v) => ({
              id: v.id,
              nodes: v.nodes.map((n) => n.target),
            })),
          ).toEqual([]);
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          ).toBe(true);
        };
        await check();
        await page
          .getByRole("button", {
            name: "Проверить карточку товара",
            exact: true,
          })
          .click();
        await expect(page.locator(".task-inspector")).toBeVisible();
        await check();
        await page.keyboard.press("Escape");
        await page.getByRole("button", { name: /^Уведомления/ }).click();
        await expect(page.locator(".notification-panel")).toBeVisible();
        await check();
        await page.keyboard.press("Escape");
        await page
          .getByRole("button", { name: "ИИ-ассистент", exact: true })
          .click();
        await expect(page.locator(".assistant-panel")).toBeVisible();
        await check();
        await page.keyboard.press("Escape");
        await page
          .getByRole("button", { name: "Фильтры", exact: true })
          .click();
        await expect(page.locator(".task-filters")).toBeVisible();
        await check();
      });
    }
test("profile and lab expose no direction setting", async ({
  page,
  context,
}) => {
  await login(context, "admin");
  await page.goto("/settings?tab=profile");
  await expect(
    page.getByRole("combobox", { name: "Визуальное направление" }),
  ).toHaveCount(0);
  await page.goto("/lab");
  await expect(page.locator("html")).toHaveAttribute("data-direction", "b");
  await expect(
    page.getByRole("group", { name: "Визуальное направление" }),
  ).toHaveCount(0);
});

test("task board, calendar and filters share the compact toolbar", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/tasks?view=all");
  await page.getByRole("button", { name: "Вид", exact: true }).click();
  await page.getByRole("tab", { name: "Доска", exact: true }).click();
  await expect(page.locator(".p31-board")).toBeVisible();
  await expect(page.locator(".v6-board-add")).toHaveCount(5);
  await page.getByRole("tab", { name: "Календарь", exact: true }).click();
  await expect(page.locator(".p3-calendar")).toBeVisible();
  await expect(page.locator(".t1-calendar-chip").first()).toBeVisible();
  await page.getByRole("button", { name: "Фильтры", exact: true }).click();
  await page
    .locator(".task-filters")
    .getByRole("button", { name: "Применить", exact: true })
    .click();
  await expect(page.locator(".task-filters")).toHaveCount(0);
});
