import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

const origin = process.env.A16_ORIGIN ?? "http://127.0.0.1:13204";
const shots = resolve("../../docs/platform/reports/A16-shots");

async function signIn(context: BrowserContext, role = "head", theme = "light") {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  const auth = await context.request.post(origin + "/api/auth/local/login", {
    headers: { Origin: origin },
    data: { login: "a16-" + role, password: fixturePassword() },
  });
  expect(auth.ok()).toBeTruthy();
  const me = await (await context.request.get(origin + "/api/v3/me")).json();
  const prefs = await context.request.put(origin + "/api/v3/me/prefs", {
    headers: { Origin: origin },
    data: {
      ...me.prefs,
      theme,
      reduced_motion: true,
      open_tabs: [],
      pinned_blocks: [],
      onboarding: { ...me.prefs.onboarding, dismissed: true },
      help_progress: {
        "shell-v1": "skipped",
        "home-v1": "skipped",
        "reports-v1": "skipped",
      },
    },
  });
  expect(prefs.ok()).toBeTruthy();
}

async function shot(page: Page, filename: string) {
  mkdirSync(shots, { recursive: true });
  await page.screenshot({
    path: resolve(shots, filename),
    animations: "disabled",
  });
}

async function cleanAxe(page: Page) {
  const check = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    check.violations.map((rule) => ({
      id: rule.id,
      nodes: rule.nodes.map((node) => node.target),
    })),
  ).toEqual([]);
}

test("WB daily overview, replenishment filter and existing shipment preview", async ({
  context,
  page,
}) => {
  await signIn(context);
  await page.goto("/reports");
  await page.getByRole("tab", { name: "Площадки", exact: true }).click();
  await expect(
    page.getByText("данные за 17.11.2026", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByText("Вклад драйверов в изменение выручки"),
  ).toBeVisible();
  await shot(page, "wb-dashboard-1440.png");
  await page.getByRole("button", { name: "Как считается" }).click();
  await expect(page.getByText("Методика отчёта")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "Пополнение", exact: true }).click();
  await page.getByRole("combobox", { name: "Риск", exact: true }).click();
  await page.getByRole("option", { name: "Срочно", exact: true }).click();
  await expect(
    page
      .getByRole("table", { name: "Пополнение" })
      .getByText("Срочно", { exact: true })
      .first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Создать поставку", exact: true })
    .first()
    .click();
  const dialog = page.getByRole("dialog", { name: "Предпросмотр поставки" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("spinbutton")).not.toHaveValue("");
  await dialog
    .getByRole("textbox", { name: "Склад отправления" })
    .fill("Склад");
  await dialog
    .getByRole("textbox", { name: "Склад площадки" })
    .fill("Склад WB");
  await dialog.getByRole("button", { name: "Проверить план поставки" }).click();
  await expect(
    dialog.getByRole("button", { name: "Создать план" }),
  ).toBeVisible();
  await expect(dialog.getByText("Склад WB")).toBeVisible();
  await shot(page, "wb-shipment-preview-1440.png");
});

test("Ozon scenarios, reconciliation workbook and starter dashboard", async ({
  context,
  page,
}) => {
  await signIn(context);
  await page.goto("/reports?tab=marketplaces&provider=ozon&view=scenarios");
  await expect(page.getByText("Итоговый потенциал выручки")).toBeVisible();
  await shot(page, "ozon-scenarios-1440.png");
  await page.getByRole("tab", { name: "Сверка с таблицей" }).click();
  await expect(
    page.getByRole("table", { name: "Совпадения по колонкам" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Отсутствующие строки" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("table", { name: "Расхождения", exact: true })
      .getByText(/₽/)
      .first(),
  ).toBeVisible();
  await shot(page, "ozon-reconciliation-1440.png");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /XLSX/i }).first().click();
  expect((await download).suggestedFilename()).toContain("ozon-reconciliation");
  await page.getByRole("tab", { name: "Дашборды", exact: true }).click();
  const starter = page.locator(".card").filter({
    has: page.getByRole("heading", {
      name: "Ozon — ежедневная сводка",
      exact: true,
    }),
  });
  await starter.getByRole("button", { name: "Создать дашборд" }).click();
  await expect(
    page.getByText("Ежедневные показатели", { exact: true }),
  ).toBeVisible();
  await shot(page, "ozon-starter-dashboard-1440.png");
});

test("manager can read phone cards with keyboard and dark theme", async ({
  context,
  page,
}) => {
  await signIn(context, "marketplace_manager", "dark");
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto("/reports?tab=marketplaces&provider=ozon&view=forecast");
  await expect(
    page.getByRole("list", { name: "Прогноз", exact: true }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await cleanAxe(page);
  await shot(page, "ozon-forecast-390-dark.png");
});

test("desktop report has no WCAG A/AA findings", async ({ context, page }) => {
  await signIn(context);
  await page.goto("/reports?tab=marketplaces&provider=wb&view=drivers");
  await expect(
    page.getByRole("table", { name: "Драйверы", exact: true }),
  ).toBeVisible();
  await cleanAxe(page);
  await shot(page, "wb-drivers-1440.png");
});

test("snapshot date and urgent block pin preserve a cross-marketplace view", async ({
  context,
  page,
}) => {
  await signIn(context);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto("/reports?tab=marketplaces&provider=wb&view=dashboard");
  await expect(page.getByText(/данные за 17.11.2026/)).toBeVisible();
  await page.getByRole("combobox", { name: "Дата снимка" }).click();
  await page.getByRole("option", { name: "16.11.2026", exact: true }).click();
  await expect(page.getByText(/данные за 16.11.2026/)).toBeVisible();
  await shot(page, "wb-historical-1920.png");
  await page
    .getByRole("button", {
      name: "Действия блока: Срочно пополнить",
      exact: true,
    })
    .click();
  await page.getByText("Закрепить на «Моём дне»", { exact: true }).click();
  await expect
    .poll(async () => {
      const data = await (
        await context.request.get(origin + "/api/v3/me")
      ).json();
      return data.prefs.pinned_blocks.some(
        (pin: { block_id: string }) =>
          pin.block_id === "reports.marketplaces.urgent-replenishment",
      );
    })
    .toBe(true);
  await page.goto("/");
  const pin = page
    .locator(
      '[data-pinned-block="reports.marketplaces.urgent-replenishment"]:visible',
    )
    .first();
  await pin.scrollIntoViewIfNeeded();
  await expect(pin.getByText("Открыть пополнение")).toBeVisible();
  await expect(pin.getByText("Срочно пополнить").first()).toBeVisible();
  await shot(page, "urgent-pinned-1920.png");
});
