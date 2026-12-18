import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { expect, test } from "@playwright/test";

const origin = process.env.MP2_BROWSER_ORIGIN;
test.skip(origin !== "http://127.0.0.1:13290", "Требуется изолированный стенд MP2");

test.beforeEach(async ({ context }) => {
  await context.route("**/*", (route) => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const login = await context.request.post(`${origin}/api/auth/local/login`, {
    headers: { Origin: origin! },
    data: { login: "mp2-head", password: fixturePassword() },
  });
  expect(login.ok()).toBe(true);
});

test("integrations and streams describe the limit, scope and owner action", async ({ page }, info) => {
  await page.goto(`${origin}/settings?tab=integrations`);
  const view = page.locator("main");
  const freshness = view.locator('[aria-label="Свежесть данных по площадкам"] table');
  const wait = freshness.getByText("Ждёт лимита площадки");
  await expect(wait).toHaveClass(/neutral/);
  await expect(freshness.getByText(/2 запроса в сутки/)).toBeVisible();
  await expect(view.getByText(/Проверьте обмен в 1С/)).toBeVisible();
  await freshness.locator("xpath=ancestor::section[1]").screenshot({ path: info.outputPath("integrations.png"), animations: "disabled" });
  await page.goto(`${origin}/settings?tab=synchronizations`);
  await expect(view.getByText(/подписку WB «Джем»/)).toBeVisible();
  await expect(view.getByText("Площадка не отдаёт эти данные через API").first()).toBeVisible();
  await view.getByText(/WB даёт базовому токену 2 запроса в сутки/).first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("synchronizations.png"), animations: "disabled" });
  const check = view.getByRole("button", { name: "Проверить загрузку" }).first();
  await check.click();
  await expect(page.getByRole("dialog", { name: "Проверить загрузку" })).toBeVisible();
});

test("sales and Pulse show incomplete days and daily WB funnel data", async ({ page }, info) => {
  const view = page.locator("main");
  for (const pathname of ["/sales?tab=overview&provider=wb", "/sales?tab=trends&provider=wb", "/home", "/products/mp2-product?tab=pulse"]) {
    await page.goto(`${origin}${pathname}`);
    await expect(view.getByText(/Данные дополняются/).first()).toBeVisible();
    if (pathname.includes("tab=overview"))
      await page.screenshot({ path: info.outputPath("sales.png"), animations: "disabled" });
  }
  const pulse = view.locator('[aria-label="Воронка WB по дням"] table');
  await expect(pulse).toBeVisible();
  await expect(view.getByText("Конверсия в корзину, %", { exact: true })).toBeVisible();
  await pulse.locator("xpath=ancestor::section[1]").screenshot({ path: info.outputPath("pulse.png"), animations: "disabled" });
  await page.goto(`${origin}/sales?tab=funnel&provider=wb`);
  const daily = page.getByRole("button", { name: "По дням", exact: true });
  await daily.click();
  await expect(view.getByText("Конверсия в заказ", { exact: true })).toBeVisible();
  const panel = daily.locator("xpath=ancestor::section[1]");
  await expect(panel.locator(".skeleton")).toHaveCount(0);
  await panel.screenshot({ path: info.outputPath("funnel.png"), animations: "disabled" });
});

test("payment operation labels are in Russian", async ({ page }) => {
  await page.goto(`${origin}/finance?tab=payouts&provider=ym`);
  await expect(page.getByText("Будет удержано из платежей покупателей", { exact: true })).toBeVisible();
});
