import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";

const origin = process.env.M19_ORIGIN ?? "http://127.0.0.1:13208";
const ads = "/sales?tab=ads";
const screenshot = (name: string) => resolve(process.env.M19_SHOTS ?? "/tmp/codex-M19-work/shots", name);

async function visit(context: BrowserContext, page: Page, role: string, path: string) {
  await context.route("**/*", route => route.request().url().startsWith(origin + "/") ? route.continue() : route.abort());
  const auth = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "m19-" + role, password: fixturePassword() },
  });
  expect(auth.ok()).toBeTruthy();
  await page.route("**/api/v3/me", async route => {
    if (route.request().method() !== "GET") return route.fallback();
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, prefs: {
      ...body.prefs, reduced_motion: true, help_progress: { "shell-v1": "skipped", "sales-v1": "skipped", "home-v1": "skipped" },
    } } });
  });
  await page.goto(path);
}

test("блогер, товары размещения, четыре ссылки и запись перехода", async ({ context, page }) => {
  const fixture = randomUUID().slice(0, 4);
  const creator = `Маркетинг M19 · ${fixture}`;
  const placement = `Два товара M19 · ${fixture}`;
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin });
  await visit(context, page, "head", ads + "&marketing=creators");
  await page.getByRole("button", { name: "Новый блогер" }).click();
  await page.getByRole("textbox", { name: "Название", exact: true }).fill(creator);
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  await expect(page.getByText(creator, { exact: true })).toBeVisible();
  await page.screenshot({ path: screenshot("02-блогеры.png"), fullPage: true });
  await page.getByRole("tab", { name: "Размещения", exact: true }).click();
  await page.getByRole("button", { name: "Новое размещение" }).click();
  await page.getByRole("textbox", { name: "Название", exact: true }).fill(placement);
  await page.getByRole("combobox", { name: "Блогер", exact: true }).click();
  await page.getByRole("option", { name: creator }).click();
  for (const name of ["Без продаж", "Товар sku"]) {
    await page.getByRole("combobox", { name: "Товар", exact: true }).click();
    await page.getByRole("option", { name, exact: true }).click();
    await page.getByRole("button", { name: "Добавить товар" }).click();
  }
  const saved = page.waitForResponse(r =>
    r.request().method() === "POST" && r.url().endsWith("/v3/marketing/placements"));
  await page.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await saved).status()).toBe(201);
  await expect(page.getByText(placement, { exact: true })).toBeVisible({ timeout: 20_000 });
  await page.screenshot({ path: screenshot("03-размещения.png"), fullPage: true });
  await page.getByRole("button", { name: `Ссылки: ${placement}` }).click();
  const copies = page.getByRole("cell").getByRole("button", { name: "Скопировать", exact: true });
  await expect(copies).toHaveCount(4);
  await copies.first().click();
  await expect(page.getByText("Ссылка скопирована", { exact: true })).toBeVisible();
  const url = await page.evaluate(() => navigator.clipboard.readText());
  expect(new URL(url).origin).toBe(origin);
  expect(new URL(url).pathname).toMatch(/^\/go\/[A-Z2-9]{8}$/);
  const click = await context.request.get(url, { maxRedirects: 0, headers: { "User-Agent": "Mozilla/5.0 Chrome" } });
  expect(click.status()).toBe(302);
  expect(click.headers().location).toMatch(/https:\/\/www\.(wildberries|ozon)\.ru\//);
  await expect.poll(async () => {
    const links = await context.request.get(origin + "/api/v3/marketing/links");
    return (await links.json()).find((row: { url: string }) => row.url === url)?.clicks_7;
  }).toBe(1);
  const code = new URL(url).pathname.split("/").at(-1)!;
  await page.getByRole("cell").getByRole("button", { name: code, exact: true }).click();
  await expect(page.getByRole("img", { name: /^Клики по дням/ })).toBeVisible({ timeout: 20_000 });
  await page.screenshot({ path: screenshot("04-ссылки.png"), fullPage: true });
});

test("подтверждение расхода и импорт с предпросмотром", async ({ context, page }) => {
  await visit(context, page, "head", ads + "&marketing=expenses");
  await page.getByRole("button", { name: "Привязать", exact: true }).click();
  const confirm = page.getByRole("dialog");
  await expect(confirm.getByLabel("Сумма привязки")).toHaveValue("1200.00");
  await confirm.getByRole("button", { name: "Привязать", exact: true }).click();
  await expect(page.getByRole("button", { name: /Выход в кулинарном канале/ })).toBeVisible();
  await page.screenshot({ path: screenshot("05-расходы.png"), fullPage: true });
  await page.getByRole("button", { name: "Импорт из журнала", exact: true }).click();
  await expect(page.getByRole("dialog").getByText(/Рецепты на неделю/)).toBeVisible();
  await page.getByRole("button", { name: "Импортировать", exact: true }).click();
  await page.getByRole("tab", { name: "Размещения", exact: true }).click();
  await expect(page.getByText("Укажите дату выхода и товары")).toBeVisible();
});

test("календарь, перенос плана и список на телефоне", async ({ context, page }) => {
  await visit(context, page, "head", ads + "&marketing=calendar");
  const entry = page.getByRole("button", { name: /Выход в кулинарном канале/ });
  await expect(entry).toBeVisible();
  await page.screenshot({ path: screenshot("01-календарь.png"), fullPage: true });
  const cells = page.locator("[data-marketing-day]");
  const old = await entry.locator("..").getAttribute("data-marketing-day");
  const destination = cells.filter({ has: page.locator("time") }).and(page.locator(`[data-marketing-day]:not([data-marketing-day="${old}"])`));
  const target = destination.nth(15);
  await entry.dragTo(target);
  await expect(target.getByRole("button", { name: /Выход в кулинарном канале/ })).toBeVisible();
  await page.getByRole("tab", { name: "Кампании площадок" }).click();
  await expect(page.getByRole("tab", { name: "Кампании площадок" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: "Календарь", exact: true }).click();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.screenshot({ path: screenshot("08-календарь-1920.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".m19-calendar-list")).toBeVisible();
  await expect(page.locator(".m19-calendar-grid")).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: screenshot("06-календарь-телефон.png"), fullPage: true });
});

test("Мой день и суммы закрыты для менеджера", async ({ context, page }) => {
  await visit(context, page, "manager", "/home");
  await expect(page.getByRole("heading", { name: "Реклама на этой неделе" })).toBeVisible();
  await page.screenshot({ path: screenshot("07-мой-день.png"), fullPage: true });
  await page.goto(ads + "&marketing=calendar");
  await expect(page.getByText("Нет доступа к суммам").first()).toBeVisible();
  await page.getByRole("tab", { name: "Размещения", exact: true }).click();
  await expect(page.getByRole("button", { name: "Новое размещение" })).toHaveCount(0);
});
