import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { sectionTabs } from "../src/experience/section-routing";
import { screen, waitForScreen } from "./doc-shots";

const origin = process.env.DOC_ORIGIN!;
const desktop = { width: 1440, height: 900 };
const mobile = { width: 390, height: 844 };

async function signIn(context: BrowserContext, role = "head") {
  await context.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const allowed = url.origin === origin && (
      ["GET", "HEAD"].includes(request.method()) ||
      (request.method() === "PUT" && url.pathname === "/api/v3/me/prefs")
    );
    return allowed ? route.continue() : route.abort("blockedbyclient");
  });
  const response = await context.request.post(origin + "/api/auth/local/login", {
    maxRedirects: 0,
    headers: { Origin: origin },
    data: { login: "doc-" + role, password: "doc-local-fixture-only" },
  });
  expect(response.ok(), await response.text()).toBe(true);
}

async function openPage(page: Page, address: string) {
  const response = await page.goto(address, { waitUntil: "domcontentloaded" });
  expect(response?.ok()).toBe(true);
  await waitForScreen(page);
  const tour = page.locator(".p23-tour-progress").filter({ visible: true });
  if (await tour.count())
    await tour.getByRole("button", { name: "Пропустить" }).click();
  await expect(page).toHaveURL(origin + address);
}

test("NAV1: меню, назначение вкладок и нужные действия", async ({ browser }) => {
  test.skip(process.env.DOC_PROFILE !== "docs" || process.env.DOC_MODE !== "check");
  const phase = process.env.DOC_NAV1_PHASE;
  const evidence = process.env.DOC_NAV1_EVIDENCE;
  const routes = [
    ["home", "/home"],
    ["finance-report", "/finance?tab=calendar&group=legacy&months=2026-10"],
    ["finance-input", "/finance?tab=costs"],
    ["supply", "/supply?tab=marketplace&group=regions&provider=ozon"],
    ["products", "/products?tab=audit"],
    ["team", "/team?tab=people"],
    ["reports", "/reports?tab=builder"],
  ] as const;
  const head = await browser.newContext({ viewport: desktop });
  try {
    await signIn(head);
    const page = await head.newPage();
    for (const [id, path] of routes) {
      await openPage(page, path);
      if (phase !== "before") {
        const nav = page.locator(".sidebar nav");
        await expect(nav.getByRole("button", { name: "Работа", exact: true })).toBeVisible();
        await expect(nav.getByRole("button", { name: "Отчёты и аналитика" })).toBeVisible();
        if (id.startsWith("finance") || ["supply", "products", "team"].includes(id)) {
          const tabs = screen(page).locator(".purpose-tabs");
          await expect(tabs.locator('[data-purpose="input"]').getByText("Внести", { exact: true })).toBeVisible();
          await expect(tabs.locator('[data-purpose="report"]').getByText("Смотреть", { exact: true })).toBeVisible();
          await expect(tabs.getByRole("tab", { selected: true })).toHaveCount(1);
          const section = new URL(path, origin).pathname.slice(1) as keyof typeof sectionTabs;
          const values = await tabs.getByRole("tab").evaluateAll((buttons) =>
            buttons.map((button) => button.getAttribute("data-tab")).sort(),
          );
          expect(values).toEqual([...sectionTabs[section]].sort());
          const result = await new AxeBuilder({ page }).include(".purpose-tabs").withTags(["wcag2a", "wcag2aa"]).analyze();
          expect(result.violations).toEqual([]);
          if (id.startsWith("finance")) {
            await expect(tabs.locator('[data-purpose="input"]').getByRole("tab", { name: "Калькуляторы" })).toBeVisible();
          }
        }
        if (id === "reports") {
          await expect(screen(page).getByRole("tab", { name: "Собрать отчёт" })).toHaveAttribute("aria-selected", "true");
        }
        if (id === "home") {
          const inputs = screen(page).locator(".day-inputs");
          await expect(inputs.getByRole("heading", { name: "Нужно заполнить" })).toBeVisible();
          await expect(inputs.getByRole("link", { name: /параметров закупки/ })).toHaveAttribute("href", "/supply?tab=parameters");
        } else {
          await expect(screen(page).locator(".page-header").getByText(
            id === "finance-input" || id === "reports" ? "Заполнение" : "Отчёт · только просмотр",
            { exact: true },
          )).toBeVisible();
        }
      }
      if (evidence) {
        mkdirSync(evidence, { recursive: true });
        await page.screenshot({ path: join(evidence, id + ".png") });
      }
    }
    if (phase !== "before") {
      await openPage(page, "/home");
      const inputs = screen(page).locator(".day-inputs");
      await inputs.getByRole("link", { name: /параметров закупки/ }).click();
      await expect(page).toHaveURL(/\/supply\?tab=parameters$/);
      await expect(screen(page).getByRole("tab", { name: "Параметры закупок" })).toHaveAttribute("aria-selected", "true");
      await screen(page).getByRole("tab", { name: "Что заказать" }).click();
      await expect(page).toHaveURL(/tab=replenishment/);
      await screen(page).getByRole("link", { name: "Заказы поставщикам", exact: true }).click();
      await expect(page).toHaveURL(/tab=orders/);
      await page.goBack();
      await expect(screen(page).getByRole("tab", { name: "Что заказать" })).toHaveAttribute("aria-selected", "true");
      await openPage(page, "/team?tab=people");
      await screen(page).getByRole("tab", { name: "Процессы" }).click();
      await expect(page).toHaveURL(/\/team\?tab=processes$/);
      await expect(screen(page).getByText("Заполнение", { exact: true })).toBeVisible();
    }
  } finally {
    await head.close();
  }
  const manager = await browser.newContext({ viewport: mobile, colorScheme: "dark" });
  try {
    await signIn(manager, "manager");
    const page = await manager.newPage();
    await openPage(page, "/home");
    if (phase !== "before") {
      const inputs = screen(page).locator(".day-inputs");
      await expect(inputs.getByRole("link", { name: /без ответа/ })).toBeVisible();
      await expect(inputs.getByRole("link", { name: /без себестоимости|месяц пора закрыть/i })).toHaveCount(0);
    }
    await page.locator(".mobile-menu").click();
    const nav = page.getByRole("dialog").getByRole("navigation", { name: "Разделы платформы" });
    if (phase !== "before") {
      await expect(nav.getByText("Работа", { exact: true })).toBeVisible();
      await expect(nav.getByText("Отчёты и аналитика", { exact: true })).toBeVisible();
      await expect(nav.getByRole("button", { name: "Финансы", exact: true })).toHaveCount(0);
    }
    if (evidence) await page.screenshot({ path: join(evidence, "mobile-menu.png") });
    if (phase !== "before") {
      await nav.getByRole("button", { name: "Товары", exact: true }).click();
      await expect(screen(page).getByRole("tab", { name: "Аудит карточек" })).toBeVisible();
      await expect(screen(page).getByRole("tab", { name: "Документы" })).toHaveCount(0);
    }
  } finally {
    await manager.close();
  }
});
