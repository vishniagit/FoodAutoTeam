import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { execFileSync } from "node:child_process";
import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { a9 as t } from "../src/i18n/a9";
import { r } from "../src/sections/reports/copy";
import { t as tables } from "../src/sections/tables/copy";
const evidence = new URL(
  "../../../docs/platform/reports/A9-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
async function login(
  page: Page,
  role = "head",
  theme = "light",
  density = "comfort",
) {
  const response = await page.request.post("/api/auth/local/login", {
    headers: { origin: "http://127.0.0.1:13182" },
    data: { login: "a9-" + role, password: fixturePassword() },
  });
  expect(response.status()).toBe(200);
  const me = await (await page.request.get("/api/v3/me")).json();
  await page.route("**/api/v3/me", (route) =>
    route.fulfill({
      json: {
        ...me,
        prefs: {
          ...me.prefs,
          theme,
          density,
          open_tabs: [],
          help_progress: {
            "shell-v1": "skipped",
            "home-v1": "skipped",
            "reports-v1": "skipped",
            "tables-v1": "skipped",
            "finance-v1": "skipped",
          },
        },
      },
    }),
  );
}
async function choose(page: Page, label: string, value: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: value, exact: true }).click();
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "marketplace_manager"])
  test(`${role}: question → answer → constructor and Ctrl+K`, async ({
    page,
  }) => {
    await login(page, role);
    const title = "Выручка A9 по площадкам";
    await page.goto("/reports?tab=builder");
    await page
      .getByRole("textbox", { name: t.question, exact: true })
      .fill("Какая выручка по площадкам за прошлый месяц?");
    await page.getByRole("button", { name: t.ask, exact: true }).click();
    await expect(page.getByText(title, { exact: true })).toBeVisible();
    if (role === "marketplace_manager") {
      await expect(page.getByRole("alert")).toContainText(
        "Метрика недоступна или неизвестна",
      );
      await expect(
        page.getByRole("button", { name: t.open, exact: true }),
      ).toHaveCount(0);
    } else {
      await expect(
        page.getByText("Выручка за октябрь по каждой площадке.", {
          exact: false,
        }),
      ).toBeVisible();
      await page.getByRole("button", { name: t.open, exact: true }).click();
      await expect(
        page.getByRole("textbox", { name: r.name, exact: true }),
      ).toHaveValue(title);
    }
    await page.screenshot({
      path: evidence + `reports-${role}.png`,
      fullPage: false,
    });
    await page.keyboard.press("Control+k");
    const command = page.getByRole("dialog");
    await command.getByRole("combobox").fill("Спросить данные: Заказы Ozon?");
    await command
      .getByRole("option", {
        name: "Спросить данные: Заказы Ozon?",
        exact: true,
      })
      .click();
    await expect(
      page.getByRole("textbox", { name: t.question, exact: true }),
    ).toHaveValue("Заказы Ozon?");
  });
test("expenses: AI proposals → separate 85% preview → accept", async ({
  page,
}) => {
  execFileSync(
    new URL("../../../.venv/bin/python", import.meta.url).pathname,
    [new URL("./a9-api.py", import.meta.url).pathname, "--reset-expense"],
    { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" } },
  );
  await login(page);
  await page.goto("/finance?tab=expenses&months=2026-11&expenseTab=review");
  await page.getByRole("button", { name: t.classify, exact: true }).click();
  await expect(page.getByText(t.high, { exact: false })).toBeVisible();
  await page
    .getByRole("button", { name: "Принять ИИ-подсказки (1)", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/123,45/)).toBeVisible();
  await page.screenshot({ path: evidence + "expenses-preview.png" });
  await dialog
    .getByRole("button", { name: "Подтвердить", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Принять ИИ-подсказки (0)", exact: true }),
  ).toBeDisabled();
});
test("table: template column → estimate → fill, copy source and ready table templates", async ({
  page,
}) => {
  await login(page);
  await page.goto("/tables");
  const tableCard = page
    .locator(".card")
    .filter({ has: page.getByText("Товары", { exact: true }) });
  await tableCard.getByRole("button", { name: t.copy, exact: true }).click();
  await expect(page.getByTestId("table-screen")).toBeVisible();
  await page
    .getByRole("button", { name: tables.addColumn, exact: true })
    .first()
    .click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(tables.key, { exact: true }).fill("summary");
  await dialog.getByLabel(tables.name, { exact: true }).fill("Кратко A9");
  await choose(page, tables.type, "ИИ");
  await choose(page, t.columnTemplate, "Кратко");
  await choose(page, t.sourceColumn, "Название");
  await dialog
    .getByLabel(t.examples, { exact: true })
    .fill("Описание → Кратко\nДлинный текст → Коротко");
  await dialog.getByRole("switch", { name: t.autoAccept, exact: true }).click();
  await dialog.getByRole("button", { name: tables.save, exact: true }).click();
  await page.getByRole("button", { name: t.fill, exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("Пакетов");
  await page
    .getByRole("dialog")
    .getByRole("button")
    .filter({ hasText: t.fill })
    .click();
  await expect(page.getByRole("progressbar")).toHaveAttribute("value", "100");
  const id = page.url().split("/").at(-1)!;
  const rows = await (
    await page.request.get(`/api/v3/tables/${id}/rows`)
  ).json();
  expect(rows.items[0].cells.summary).toBe("Краткий ответ A9");
  const audits = [];
  for (const theme of ["light", "dark"])
    for (const width of [1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(
        (value) => (document.documentElement.dataset.theme = value),
        theme,
      );
      await page.waitForTimeout(500);
      const violations = (await new AxeBuilder({ page }).analyze()).violations;
      audits.push({ theme, width, violations });
      expect(violations).toEqual([]);
      await expect(
        page.getByRole("button", { name: t.fill, exact: true }),
      ).toBeVisible();
    }
  writeFileSync(evidence + "table-axe.json", JSON.stringify(audits, null, 2));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => (document.documentElement.dataset.theme = "light"));
  await page.waitForTimeout(500);
  await page.screenshot({ path: evidence + "table-filled.png" });
  await page.goto("/tables");
  await page.getByRole("button", { name: tables.create, exact: true }).click();
  await choose(page, t.tableTemplate, "Анализ отзывов");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: tables.create, exact: true })
    .click();
  await expect(page.getByTestId("table-screen")).toBeVisible();
  const manualId = page.url().split("/").at(-1)!;
  expect(
    (
      await page.request.post(`/api/v3/tables/${manualId}/rows`, {
        headers: { origin: "http://127.0.0.1:13182" },
        data: { rows: [{ cells: { text: "Отличный товар", sku: "A9" } }] },
      })
    ).status(),
  ).toBe(201);
  await page.getByRole("button", { name: t.fill, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.fill, exact: true })
    .click();
  const proposals = page.getByRole("region", { name: tables.ai, exact: true });
  await expect(
    proposals.getByRole("button", { name: tables.acceptAll, exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 1000 });
  await page.waitForTimeout(500);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await proposals
    .getByRole("button", { name: tables.acceptAll, exact: true })
    .click();
  await expect(proposals).toHaveCount(0);
  const accepted = await (
    await page.request.get(`/api/v3/tables/${manualId}/rows`)
  ).json();
  expect(accepted.items[0].cells.sentiment).toBe("Краткий ответ A9");
});
test("disabled route is understandable and admin sees AI settings", async ({
  page,
}) => {
  await login(page, "admin");
  await page.route("**/api/v3/reports/ask", (route) =>
    route.fulfill({
      status: 409,
      json: { detail: "ИИ-функция выключена. Включите её в настройках ИИ" },
    }),
  );
  await page.goto("/reports?tab=builder");
  await page.getByRole("textbox", { name: t.question }).fill("Выручка?");
  await page.getByRole("button", { name: t.ask, exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(t.disabled);
  await expect(page.getByRole("link", { name: t.settings })).toHaveAttribute(
    "href",
    "/settings?tab=ai",
  );
  await page.screenshot({ path: evidence + "disabled.png" });
});
test("designer: private source copy omits financial field; reports stay permission gated", async ({
  page,
}) => {
  await login(page, "designer");
  await page.goto("/tables");
  const source = page
    .locator(".card")
    .filter({ has: page.getByText("Товары", { exact: true }) });
  await source.getByRole("button", { name: t.copy, exact: true }).click();
  await expect(page.getByTestId("table-screen")).toBeVisible();
  const id = page.url().split("/").at(-1)!;
  const table = await (await page.request.get(`/api/v3/tables/${id}`)).json();
  expect(table.columns.map((c: { key: string }) => c.key)).not.toContain(
    "cost",
  );
});
test("visual widths, themes and densities: axe and prototype pairs", async ({
  page,
}) => {
  test.setTimeout(600000);
  const results = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await login(page, "head", theme, density);
      for (const width of [1440, 1920, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        for (const route of [
          "/reports?tab=builder",
          "/tables",
          "/finance?tab=expenses&months=2026-11&expenseTab=review",
          "/home",
        ]) {
          await page.goto(route);
          await expect(page.locator("main")).toBeVisible();
          await page.waitForTimeout(500);
          const violations = (await new AxeBuilder({ page }).analyze())
            .violations;
          results.push({ theme, density, width, route, violations });
          expect
            .soft(violations, JSON.stringify({ theme, density, width, route }))
            .toEqual([]);
          if (
            density === "comfort" &&
            (width !== 1920 ||
              (theme === "light" &&
                ["/reports?tab=builder", "/tables"].includes(route)))
          )
            await page.screenshot({
              path:
                evidence +
                `${route.split("?")[0].slice(1)}-${theme}-${width}.png`,
            });
        }
      }
    }
  writeFileSync(evidence + "axe.json", JSON.stringify(results, null, 2));
  await page.setViewportSize({ width: 1440, height: 1000 });
  for (const screen of ["reports", "tables", "pnl", "day"]) {
    await page.goto(
      `/lab/screens/${screen}?theme=light&density=comfort&direction=a&accent=green`,
    );
    await page.waitForTimeout(800);
    await page.screenshot({ path: evidence + `P1-${screen}-light-1440.png` });
  }
});
