import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { expect, test, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const origin = "http://127.0.0.1:13174";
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
          open_tabs: [],
          products: {
            ...me.prefs.products,
            current: { name: "Все товары", filters: { status: "active" } },
          },
          help_progress: { "shell-v1": "skipped", "products-v1": "skipped" },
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
test("pause, quick dates, toast undo and status history use the real S7 API", async ({
  page,
  context,
}) => {
  await login(context);
  const before = await (
    await context.request.get(origin + "/api/v3/products/t1-sku")
  ).json();
  expect(Number(before.product.revenue.value)).toBe(1200);
  await page.goto("/products/t1-sku");
  await page.getByRole("button", { name: "Отключить…", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Отключить товар" });
  await expect(
    dialog.getByRole("combobox", { name: "Причина", exact: true }),
  ).toHaveText("Сезонность");
  await dialog.getByLabel("Комментарий", { exact: true }).fill("Проверка U7");
  await dialog
    .getByRole("button", { name: "Через месяц", exact: true })
    .click();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Вернуть", { exact: true })).not.toHaveValue(
    "",
  );
  await dialog
    .getByRole("button", { name: "Отключить 1 товаров", exact: true })
    .click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator(".sku-pause-banner")).toContainText("Проверка U7");
  const paused = await (
    await context.request.get(origin + "/api/v3/products/t1-sku")
  ).json();
  expect(paused.product.revenue).toEqual(before.product.revenue);
  await page.getByRole("button", { name: "Отменить", exact: true }).click();
  await expect(page.locator(".sku-pause-banner")).toHaveCount(0);
  await page.getByRole("tab", { name: "История", exact: true }).click();
  await expect(page.locator(".sku-history")).toContainText("Активен → Пауза");
  await expect(page.locator(".sku-history")).toContainText("Пауза → Активен");
  await expect(page.locator(".sku-history")).toContainText("Проверка U7");
  await expect(page.locator(".sku-history")).toContainText("local:t1-head");
  await page.locator(".sku-history").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: new URL(
      "../../../docs/platform/reports/U7-shots/after-status-history.png",
      import.meta.url,
    ).pathname,
  });
});
test("candidates, bulk archive and return explain the draft status", async ({
  page,
  context,
}) => {
  await login(context);
  await page.goto("/products");
  const candidates = page.locator(".sku-candidates details").first();
  await candidates.locator("summary").click();
  await candidates
    .getByRole("checkbox", { name: "Выбрать кандидата: Гранола ягодная" })
    .check();
  await candidates
    .getByRole("button", { name: "Отключить выбранные…" })
    .click();
  const dialog = page.getByRole("dialog", { name: "Отключить товар" });
  await expect(
    dialog.getByRole("combobox", { name: "Причина", exact: true }),
  ).toHaveText("Низкие продажи");
  await dialog.getByRole("combobox", { name: "Способ отключения" }).click();
  await page
    .getByRole("option", { name: "Вывести из ассортимента", exact: true })
    .click();
  await expect(
    dialog.getByRole("combobox", { name: "Причина", exact: true }),
  ).toHaveText("Выведен из ассортимента");
  await dialog.getByRole("button", { name: "Отключить 1 товаров" }).click();
  await expect(dialog).not.toBeVisible();
  await page.goto("/products?status=off");
  await expect(
    page.locator(".product-cell").filter({ hasText: "Гранола ягодная" }),
  ).toBeVisible();
  await page
    .getByRole("checkbox", { name: "Выбрать Гранола ягодная", exact: true })
    .check();
  await page
    .locator(".p24-bulk")
    .getByRole("button", { name: "Вернуть в работу", exact: true })
    .click();
  const restore = page.getByRole("dialog", { name: "Вернуть в работу" });
  await expect(restore).toContainText("Черновик");
  await restore
    .getByRole("button", { name: "Вернуть в работу", exact: true })
    .click();
  await expect(restore).not.toBeVisible();
  const history = await (
    await context.request.get(
      origin + "/api/v3/products/catalog/items/t1-idle/status-history",
    )
  ).json();
  expect(history.current.status).toBe("draft");
});
for (const role of ["head", "marketplace_manager"])
  for (const width of [1440, 390])
    for (const theme of ["light", "dark"]) {
      test(`${role} ${width} ${theme}: off filter, candidates, status and accessible dialogs`, async ({
        page,
        context,
      }) => {
        await login(context, role, theme);
        await page.setViewportSize({ width, height: 960 });
        await page.goto("/products?status=off");
        if (width === 390)
          await page.getByRole("button", { name: /^Фильтры \(/ }).click();
        await expect(
          page.getByRole("combobox", { name: "Статус", exact: true }),
        ).toHaveText("Отключённые (все)");
        if (width === 390)
          await page
            .getByRole("button", { name: "Показать результаты", exact: true })
            .click();
        await expect(
          page.locator(".product-cell").filter({ hasText: "Сезонный набор" }),
        ).toBeVisible();
        await expect(
          page
            .locator(".product-cell")
            .filter({ hasText: "Протеиновый батончик" }),
        ).toHaveCount(0);
        if (role === "head" && width === 390) {
          await page
            .getByRole("checkbox", {
              name: "Выбрать Сезонный набор",
              exact: true,
            })
            .check();
          const bulk = await page.locator(".p24-bulk").boundingBox();
          const tabs = await page.locator(".mobile-tabbar").boundingBox();
          expect(bulk!.y + bulk!.height).toBeLessThanOrEqual(tabs!.y);
          await expect(
            page
              .locator(".p24-bulk")
              .getByRole("button", { name: "Отключить…", exact: true }),
          ).toBeVisible();
          await page
            .locator(".p24-bulk")
            .getByRole("button", { name: "Снять выделение", exact: true })
            .click();
        }
        expect(
          (
            await new AxeBuilder({ page })
              .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
              .analyze()
          ).violations,
        ).toEqual([]);
        await page.goto("/products/t1-paused");
        await expect(page.locator(".sku-pause-banner")).toContainText(
          "Сезонность",
        );
        if (role === "head") {
          await page
            .getByRole("button", { name: "Продлить паузу", exact: true })
            .click();
          const dialog = page.getByRole("dialog", { name: "Отключить товар" });
          await expect(
            dialog.getByLabel("Комментарий", { exact: true }),
          ).toHaveValue("Вернуть к сезону");
          await expect(
            dialog.getByLabel("Вернуть", { exact: true }),
          ).not.toHaveValue("");
          if (width === 390)
            expect(
              await dialog.evaluate((el) =>
                Math.round(el.getBoundingClientRect().width),
              ),
            ).toBe(390);
          expect(
            (
              await new AxeBuilder({ page })
                .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
                .analyze()
            ).violations,
          ).toEqual([]);
          await page.keyboard.press("Escape");
          await expect(
            page.getByRole("button", { name: "Продлить паузу", exact: true }),
          ).toBeFocused();
        } else {
          await expect(
            page.getByRole("button", { name: "Вернуть в работу", exact: true }),
          ).toHaveCount(0);
          await expect(
            page.getByRole("button", { name: "Продлить паузу", exact: true }),
          ).toHaveCount(0);
          await page.goto("/products/t1-paused?tab=data");
          await expect(
            page.getByRole("button", { name: "Отключить…", exact: true }),
          ).toHaveCount(0);
        }
        await page.goto("/insights");
        await expect(page.locator(".sku-candidates")).toContainText(
          "Кандидаты на вывод",
        );
        await expect(page.locator(".sku-candidates")).toContainText(
          "Пора вернуть: 1",
        );
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
      });
    }
