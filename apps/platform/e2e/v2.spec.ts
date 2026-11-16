import { expect, test, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";

const origin = "http://127.0.0.1:13184";
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1).replace(/^["']|["']$/g, "")];
    }),
);
const sessions = new Map<
  string,
  Awaited<ReturnType<BrowserContext["cookies"]>>
>();
async function login(
  page: Page,
  role = "head",
  theme = "light",
  density = "comfort",
) {
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/api/v3/me" && route.request().method() === "GET") {
      const response = await route.fetch(),
        me = await response.json();
      return route.fulfill({
        response,
        json: {
          ...me,
          prefs: {
            ...me.prefs,
            theme,
            density,
            open_tabs: [],
            sales: { period: "2026-10", provider: "all", compare: "none" },
            onboarding: { dismissed: true },
            help_progress: Object.fromEntries(
              [
                "shell",
                "home",
                "sales",
                "finance",
                "products",
                "tables",
                "reports",
                "supply",
                "new-products",
                "feedback",
                "insights",
              ].map((s) => [s + "-v1", "skipped"]),
            ),
          },
        },
      });
    }
    // Exercise fresh defaults without modifying anyone's saved chart settings.
    if (
      /\/api\/v3\/charts\/preferences\//.test(url.pathname) &&
      route.request().method() === "GET"
    )
      return route.fulfill({ json: null });
    return route.continue();
  });
  const cookies = sessions.get(role);
  if (cookies) return page.context().addCookies(cookies);
  const response = await page.request.post("/api/auth/local/login", {
    headers: { origin },
    data: {
      login: `stand-${role}`,
      password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
    },
  });
  expect(response.status()).toBe(200);
  sessions.set(role, await page.context().cookies());
}
async function visit(page: Page, route: string) {
  await page.goto(route);
  await expect(page.locator("main")).toBeVisible();
  await page
    .locator('main .skeleton,main .p-skeleton,main [aria-busy="true"]')
    .first()
    .waitFor({ state: "hidden", timeout: 20000 })
    .catch(() => {});
  await page.waitForTimeout(600);
}

for (const role of ["head", "manager", "designer"])
  test(`${role}: charts respect roles on the stand`, async ({ page }) => {
    await login(page, role);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    for (const route of [
      "/home",
      "/sales?period=2026-10",
      "/finance?month=2026-10",
      "/supply?tab=stock",
      "/products",
      "/insights",
      "/reports",
      "/tables",
      "/new-products",
    ]) {
      await visit(page, route);
      expect(await page.locator("main").innerText()).not.toContain(
        "Internal Server Error",
      );
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      ).toBe(true);
    }
    expect(errors).toEqual([]);
  });

for (const width of [1440, 1920, 390])
  test(`${width}: responsive plot, weekly defaults, waterfall and accessible readout`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 960 });
    await login(page);
    await visit(page, "/home");
    const trend = page.locator('[data-chart-id="home.trend"]');
    await expect(trend.locator(".chart svg")).toBeVisible();
    await expect(trend.locator(".chart-legend")).toHaveCount(0);
    await expect(trend.locator(".chart-readout")).toHaveClass(/sr-only/);
    // Open settings on all widths; mobile exposes grain and view through the menu.
    await trend.locator("summary").click();
    await trend
      .getByRole("button", { name: "Настройки графика", exact: true })
      .click();
    await expect(
      page.getByRole("combobox", { name: "Шаг", exact: true }),
    ).toHaveValue("week");
    await page.getByRole("button", { name: "Закрыть настройки" }).click();
    const waterfall = page.locator('[data-chart-id="home.pnl"]');
    await expect(waterfall.locator(".chart svg")).toBeVisible();
    await expect(waterfall.locator(".chart-legend")).toHaveCount(0);
    const labels = await waterfall.locator("svg text").allTextContents();
    for (const amount of ["9,51", "-2,79", "-4,56", "-1,12", "1,03"])
      expect(labels).toContain(amount);
    for (const plot of await page.locator("figure .chart").all()) {
      const box = await plot.boundingBox();
      expect(box!.height).toBeGreaterThanOrEqual(
        box!.width >= 900 ? 320 : box!.width >= 480 ? 260 : 220,
      );
    }
    if (width === 390) await expect(trend.locator(".chart-views")).toBeHidden();
    const task = page.locator(".p3-day .p31-task").first();
    if (await task.count()) {
      const due = await task.locator(".p31-due").boundingBox();
      const avatar = await task.locator(".p31-avatar").boundingBox();
      if (due && avatar) {
        expect(due.x + due.width).toBeLessThanOrEqual(avatar.x);
        expect(
          Math.abs(due.y + due.height / 2 - avatar.y - avatar.height / 2),
        ).toBeLessThan(3);
      }
    }
    await visit(page, "/sales?period=2026-10");
    if (width === 390)
      await page.getByRole("button", { name: /^Фильтры/ }).click();
    await expect(
      page.getByRole("combobox", { name: "Сравнение", exact: true }).first(),
    ).toHaveText("Без сравнения");
    await expect(
      page.locator('[data-chart-id="sales.daily"] .chart-previous-legend'),
    ).toHaveCount(0);
  });

for (const theme of ["light", "dark"])
  for (const density of ["compact", "comfort", "spacious"])
    test(`axe ${theme} ${density}: home, sales and finance`, async ({
      page,
    }) => {
      await login(page, "head", theme, density);
      for (const route of [
        "/home",
        "/sales?period=2026-10",
        "/finance?month=2026-10",
      ]) {
        await visit(page, route);
        const result = await new AxeBuilder({ page }).analyze();
        expect(
          result.violations.map((v) => ({
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
        ).toEqual([]);
      }
    });

test("October: KPI, waterfall, exact readout and chart table agree with the stand", async ({
  page,
}) => {
  await login(page);
  await visit(page, "/home");
  const waterfall = page.locator('[data-chart-id="home.pnl"]');
  await expect(waterfall.locator(".chart svg")).toBeVisible();
  await expect(waterfall.locator(".chart-readout")).toContainText(
    "9 505 855,01",
  );
  await expect(waterfall.locator(".chart-total")).toContainText("1 032 952,67");
  await waterfall.locator(".chart").press("ArrowLeft");
  await expect(waterfall.locator(".chart-readout")).toContainText(
    "1 032 952,67",
  );
  const kpi = page.locator(".p3-day .kpi").filter({ hasText: "1 032 952,67" });
  await expect(kpi).toHaveCount(1);
  await waterfall.locator("summary").click();
  await waterfall
    .getByRole("combobox", { name: "Вид графика", exact: true })
    .selectOption("table");
  await expect(waterfall.locator("tbody")).toContainText("9 505 855,01");
  await expect(waterfall.locator("tbody")).toContainText("1 032 952,67");
});

test("a cached transition back to sales takes less than 200 ms", async ({
  page,
}) => {
  await login(page);
  await visit(page, "/sales?period=2026-10");
  await expect(
    page.locator('[data-chart-id="sales.daily"] .chart svg'),
  ).toBeVisible();
  await page.locator('nav a[href^="/home"]').first().click();
  await expect(page.locator(".p23-route:not([hidden]) .p3-day")).toBeVisible();
  const elapsed = await page.evaluate(
    () =>
      new Promise<number>((resolve, reject) => {
        const link = document.querySelector<HTMLAnchorElement>(
          'nav a[href^="/sales"]',
        );
        if (!link) return reject(new Error("Sales navigation missing"));
        const start = performance.now();
        link.click();
        const frame = () => {
          const screen = document.querySelector(
            ".p23-route:not([hidden]) .p5-sales",
          );
          if (screen?.getBoundingClientRect().height)
            return resolve(performance.now() - start);
          if (performance.now() - start > 5000)
            return reject(new Error("Cached route did not open"));
          requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
      }),
  );
  test.info().annotations.push({
    type: "cached-transition-ms",
    description: String(Math.round(elapsed)),
  });
  expect(elapsed).toBeLessThan(200);
});
