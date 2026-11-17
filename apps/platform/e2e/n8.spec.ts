import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { n8 as t } from "../src/sections/finance/n8-copy";
import { f } from "../src/sections/finance/copy";
import { monthlyArticles } from "../src/sections/finance/n8-model";
const shots = new URL(
  "../../../docs/platform/reports/N8-shots/",
  import.meta.url,
).pathname;
const baseline = process.env.N8_BASELINE === "true";
mkdirSync(shots, { recursive: true });
async function setup(page: Page, role = "head", theme = "light") {
  await page.context().route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (
      !["127.0.0.1", "127.0.0.2", "localhost"].includes(url.hostname) &&
      !["data:", "blob:"].includes(url.protocol)
    )
      return route.abort();
    if (url.pathname === "/api/v3/events")
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": fixture\n\n",
      });
    if (url.pathname === "/api/v3/me" && route.request().method() === "GET") {
      const response = await route.fetch();
      const me = await response.json();
      return route.fulfill({
        response,
        json: {
          ...me,
          prefs: {
            ...me.prefs,
            theme,
            direction: "b",
            accent: "graphite",
            reduced_motion: true,
            open_tabs: [],
            help_progress: {
              "shell-v1": "skipped",
              "home-v1": "skipped",
              "finance-v1": "skipped",
            },
          },
        },
      });
    }
    return route.continue();
  });
  await expect
    .poll(
      async () => {
        try {
          return (
            await page.request.post("/api/auth/local/login", {
              data: { login: "stand-" + role, password: "n8-fixture" },
            })
          ).status();
        } catch {
          return 0;
        }
      },
      { timeout: 15000 },
    )
    .toBe(200);
}
async function open(page: Page, tab: "expenses" | "pnl") {
  await page.goto(
    `/finance?tab=${tab}&month=2026-10${tab === "expenses" && !baseline ? "&new_articles=1" : ""}`,
  );
  if (tab === "expenses")
    await expect(
      page.getByRole("heading", {
        name: new RegExp(`^${f.expensesTabs.journal} ·`),
      }),
    ).toBeVisible();
  else
    await expect(
      page.getByRole("heading", { name: f.report, exact: true }),
    ).toBeVisible();
}
async function axe(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(results.violations).toEqual([]);
}
test("before screenshots", async ({ page }) => {
  test.skip(!baseline);
  await setup(page);
  for (const tab of ["expenses", "pnl"] as const) {
    await open(page, tab);
    if (tab === "pnl")
      await page
        .getByRole("heading", { name: f.report, exact: true })
        .scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${shots}before-${tab}-1440-light.png` });
  }
});
for (const width of [1440, 390])
  for (const theme of ["light", "dark"])
    test(`screens and axe ${width} ${theme}`, async ({ page }) => {
      test.skip(baseline);
      await page.setViewportSize({ width, height: 1000 });
      await setup(page, "finance", theme);
      for (const tab of ["expenses", "pnl"] as const) {
        await open(page, tab);
        if (tab === "pnl") {
          await expect(
            page.getByRole("button", { name: "Склад и хранение", exact: true }),
          ).toBeVisible();
          await expect(
            page
              .getByText(t.remainder, { exact: false })
              .filter({ visible: true }),
          ).toBeVisible();
          await page
            .getByRole("button", { name: "Склад и хранение", exact: true })
            .scrollIntoViewIfNeeded();
        } else
          await expect(
            page.locator(".n8-new-articles:visible"),
          ).toHaveAttribute("open", "");
        await axe(page);
        await page.screenshot({
          path: `${shots}after-${tab}-${width}-${theme}.png`,
        });
      }
    });
test("mapping preview, batch and task inspector", async ({ page }) => {
  test.skip(baseline);
  await setup(page);
  await open(page, "expenses");
  await page.getByRole("button", { name: t.task }).first().click();
  const task = page.getByRole("dialog");
  await expect(task.getByRole("link", { name: t.mapping })).toHaveAttribute(
    "href",
    "/finance?tab=expenses&new_articles=1",
  );
  await task.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page
    .getByRole("button", { name: t.accept, exact: true })
    .first()
    .click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("button", { name: t.preview, exact: true }).click();
  await expect(panel.getByRole("button", { name: t.saveRule })).toBeVisible();
  await axe(page);
  await page.screenshot({ path: `${shots}after-mapping-1440-light.png` });
  await panel.getByRole("button", { name: t.saveRule }).click();
  await expect(panel).not.toBeVisible();
  await page
    .locator(".n8-new-articles:visible")
    .getByRole("checkbox")
    .first()
    .click();
  await page.getByRole("button", { name: /Принять подсказки/ }).click();
  await panel.getByRole("button", { name: t.preview, exact: true }).click();
  await panel.getByRole("button", { name: t.saveRule }).click();
  await expect(panel).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: t.accept, exact: true }),
  ).toHaveCount(0);
});
test("catalog CRUD, month edit, real stale version and reload", async ({
  page,
}) => {
  test.skip(baseline);
  await setup(page, "finance");
  await open(page, "pnl");
  await page.getByRole("button", { name: t.catalog, exact: true }).click();
  const panel = page.getByRole("dialog");
  await panel.getByLabel(t.name).fill("Доставка образцов");
  await panel.getByRole("combobox", { name: t.parent }).click();
  await page
    .getByRole("option", {
      name: "Команда, офис и сервисы — общая сумма",
      exact: true,
    })
    .click();
  await panel.getByRole("button", { name: t.create, exact: true }).click();
  await expect(
    panel.getByText("Доставка образцов", { exact: true }),
  ).toBeVisible();
  await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("button", { name: t.editMonth }).click();
  await panel.getByRole("combobox", { name: t.article, exact: true }).click();
  await page.getByRole("option", { name: /Доставка образцов/ }).click();
  await panel.getByRole("button", { name: t.add, exact: true }).click();
  const added = panel.locator(".n8-month-item").last();
  await added.getByLabel(f.amount, { exact: true }).fill("250,50");
  await added.getByLabel(t.basis).fill("Накладная № 8 · тест");
  await added.getByRole("combobox", { name: t.effect }).click();
  await page.getByRole("option", { name: t.additional, exact: true }).click();
  await added.getByRole("checkbox", { name: t.verified }).click();
  await axe(page);
  await page.screenshot({ path: `${shots}after-month-editor-1440-light.png` });
  await panel.getByRole("button", { name: t.saveMonth }).click();
  await expect(panel).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: "Доставка образцов", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.editMonth }).click();
  await expect(panel.getByLabel(t.basis).first()).toBeVisible();
  // An independent writer changes the real SQLite month after this editor was opened.
  const data = await (
    await page.request.get("/api/v3/pnl?months=2026-10&fresh=true")
  ).json();
  const current = data.months[0];
  const items = monthlyArticles(current);
  const other = await page.request.put("/api/v3/pnl/2026-10/articles", {
    data: { version: current.version, source_hash: current.source_hash, items },
  });
  expect(other.ok()).toBe(true);
  await panel.getByRole("button", { name: t.saveMonth }).click();
  await expect(panel.getByText(t.conflict)).toBeVisible();
  await panel.getByRole("button", { name: t.reload }).click();
  await expect(panel.getByText(t.conflict)).not.toBeVisible();
  await panel.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("button", { name: t.catalog, exact: true }).click();
  const row = panel
    .locator(".n8-catalog-item")
    .filter({ hasText: "Доставка образцов" });
  await row.getByRole("button", { name: t.rename }).click();
  await panel
    .locator(".n8-catalog-item")
    .getByLabel(t.name)
    .fill("Образцы и доставка");
  await panel
    .locator(".n8-catalog-item")
    .getByRole("button", { name: f.save, exact: true })
    .click();
  await expect(
    panel.getByText("Образцы и доставка", { exact: true }),
  ).toBeVisible();
  await panel
    .locator(".n8-catalog-item")
    .filter({ hasText: "Образцы и доставка" })
    .getByRole("button", { name: t.hide, exact: true })
    .click();
  await expect(panel.getByText(/Образцы и доставка · Скрыта/)).toBeVisible();
});
test("readonly permission and closed month", async ({ page }) => {
  test.skip(baseline);
  await setup(page, "analyst");
  await open(page, "expenses");
  await expect(
    page.getByRole("button", { name: t.accept, exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: t.choose, exact: true }),
  ).toHaveCount(0);
  await open(page, "pnl");
  await expect(page.getByRole("button", { name: t.editMonth })).toHaveCount(0);
  await page.getByRole("button", { name: t.catalog, exact: true }).click();
  await expect(
    page
      .getByRole("dialog")
      .getByRole("button", { name: t.create, exact: true }),
  ).toHaveCount(0);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
  await page.context().route("**/api/v3/pnl?*", async (route) => {
    const response = await route.fetch(),
      data = await response.json();
    return route.fulfill({
      response,
      json: {
        ...data,
        months: data.months.map((month: Record<string, unknown>) => ({
          ...month,
          status: "closed",
          can_write: false,
        })),
      },
    });
  });
  await page.reload();
  await expect(page.getByText(t.closed, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: t.editMonth })).toHaveCount(0);
});
