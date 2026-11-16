import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
import { sectionTabs } from "../src/experience/section-routing";
import { charts } from "../src/i18n/charts";
const origin = process.env.V1_BASE_ORIGIN || "http://127.0.0.1:13178";

const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const at = line.indexOf("=");
      return [
        line.slice(0, at),
        line.slice(at + 1).replace(/^["']|["']$/g, ""),
      ];
    }),
);
// Keep credentials and sessions in memory; do not revoke another acceptance
// browser's session by creating a new account session for every test case.
const sessions = new Map<
  string,
  Awaited<ReturnType<BrowserContext["cookies"]>>
>();
async function login(page: Page, role: string, theme = "light") {
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/api/v3/me") {
      const response = await route.fetch();
      const me = await response.json();
      return route.fulfill({
        response,
        json: {
          ...me,
          prefs: {
            ...me.prefs,
            theme,
            help_progress: Object.fromEntries(
              [
                "shell",
                "home",
                "tasks",
                "reports",
                "tables",
                ...Object.keys(sectionTabs),
              ].map((section) => [`${section}-v1`, "skipped"]),
            ),
            open_tabs: [],
          },
        },
      });
    }
    return route.continue();
  });
  const saved = sessions.get(role);
  if (saved) {
    await page.context().addCookies(saved);
    return;
  }
  const response = await page.request.post("/api/auth/local/login", {
    headers: { Origin: origin },
    data: {
      login: `stand-${role}`,
      password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
    },
  });
  expect(response.status()).toBe(200);
  sessions.set(role, await page.context().cookies());
}

for (const role of ["head", "manager", "designer"])
  test(`${role}: legacy links redirect before object queries`, async ({
    page,
  }) => {
    await login(page, role);
    const me = await (await page.request.get("/api/v3/me")).json();
    await page.addInitScript(
      ({ tenant, id }) => {
        sessionStorage.setItem(
          `slimteam:p23:${tenant}:${id}:/team?tab=workload:tab`,
          JSON.stringify("knowledge"),
        );
      },
      { tenant: me.tenant_id, id: me.id },
    );
    const missing: string[] = [];
    const errors: string[] = [];
    page.on("response", (response) => {
      if (response.status() === 404)
        missing.push(new URL(response.url()).pathname);
    });
    page.on("pageerror", (error) => errors.push(error.message));
    for (const [from, expected] of [
      ["/products/content", "/products?tab=registry"],
      ["/products/quality", "/products?tab=matching"],
      ["/team/workload", "/team?tab=workload"],
    ]) {
      await page.goto(from);
      await expect(page).toHaveURL(`${origin}${expected}`);
      await expect(page.locator("main .p23-route:not([hidden])")).toBeVisible();
      if (from === "/team/workload")
        await expect(
          page.locator('.p23-route:not([hidden]) [data-p13b-team="workload"]'),
        ).toBeVisible();
      await page.waitForTimeout(500);
    }
    expect(missing).toEqual([]);
    expect(errors).toEqual([]);
  });

for (const [section, tabs] of Object.entries(sectionTabs))
  test(`${section}: an unknown tab opens the default`, async ({ page }) => {
    await login(page, "head");
    await page.goto(`/${section}?tab=removed`);
    await expect(page).toHaveURL(`${origin}/${section}?tab=${tabs[0]}`);
    await expect(page.locator("main .p23-route:not([hidden])")).toBeVisible();
  });

test("F6b: chart views, comparison and keyboard drill keep their context", async ({
  page,
}) => {
  await login(page, "head");
  await page.goto("/sales?compare=none");
  const chart = page.locator('[data-chart-id="sales.daily"]');
  await expect(chart.locator(".chart svg")).toBeVisible();
  await expect(chart.locator(".chart-previous-legend")).toHaveCount(0);
  await page
    .getByRole("combobox", { name: "Сравнение", exact: true })
    .first()
    .click();
  await page
    .getByRole("option", { name: "Прошлый период", exact: true })
    .click();
  await expect(chart.locator(".chart-previous-legend")).toHaveCount(1);
  for (const view of [
    "area",
    "stacked",
    "percent",
    "bar",
    "table",
    "line",
  ] as const) {
    await chart
      .getByRole("button", { name: charts.views[view], exact: true })
      .click();
    if (view === "table") await expect(chart.locator("tbody")).toBeVisible();
    else await expect(chart.locator(".chart svg")).toBeVisible();
  }
  await expect(chart.locator(".chart-total")).toContainText("₽");
  await chart.locator('.chart[role="img"]').press("Enter");
  await expect(page).toHaveURL(/\/products\?/);
  expect(new URL(page.url()).searchParams.get("period")).toBeTruthy();
});

for (const section of ["home", "supply"])
  for (const theme of ["light", "dark"])
    for (const width of [1440, 390])
      test(`${section} ${theme} ${width}: chart layout, tooltip and accessibility`, async ({
        page,
      }) => {
        await page.setViewportSize({ width, height: 900 });
        await login(page, section === "supply" ? "manager" : "head", theme);
        await page.goto(
          section === "supply" ? "/supply?tab=stock" : `/${section}`,
        );
        const plot = page
          .locator(".p23-route:not([hidden]) .chart svg")
          .first();
        await expect(plot).toBeVisible();
        await page.waitForTimeout(500);
        const geometry = await plot.evaluate((svg) => {
          const box = svg.getBoundingClientRect();
          const labels = [...svg.querySelectorAll("text")].filter(
            (t) => t.textContent?.trim() && t.getAttribute("opacity") !== "0",
          );
          const collisions: string[] = [],
            clipped: string[] = [];
          for (const [i, text] of labels.entries()) {
            const a = text.getBoundingClientRect();
            if (a.left < box.left - 2 || a.right > box.right + 2)
              clipped.push(text.textContent ?? "");
            for (const other of labels.slice(i + 1)) {
              const b = other.getBoundingClientRect();
              if (
                Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 &&
                Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 2
              )
                collisions.push(`${text.textContent} / ${other.textContent}`);
            }
          }
          return { collisions, clipped, height: box.height };
        });
        expect(geometry.collisions).toEqual([]);
        expect(geometry.clipped).toEqual([]);
        if (section === "supply") {
          const stock = await (
            await page.request.get("/api/v3/supply/stock?provider=all")
          ).json();
          const products = stock.data.items ?? stock.data.products;
          // V2 folds a large additive category tail into Other.
          expect(geometry.height).toBeGreaterThan(
            Math.min(products.length, 6) * 24,
          );
          const chart = page.locator(".p23-route:not([hidden]) .chart").first();
          const category = plot
            .locator("text")
            .filter({ hasText: /…|\.\.\./ })
            .nth(1);
          await category.hover();
          const tooltip = chart.locator(":scope > div").last();
          await expect(tooltip).toBeVisible();
          const fullText = await tooltip.textContent();
          expect(
            products.some((product: { name: string }) =>
              fullText?.includes(product.name),
            ),
          ).toBe(true);
          await page.mouse.move(0, 0);
          await expect(tooltip).toBeHidden();
        }
        const evidence =
          process.env.V1_EVIDENCE ||
          new URL(
            "../../../docs/platform/reports/V1-evidence/",
            import.meta.url,
          ).pathname;
        await page.screenshot({
          path: `${evidence}/after-${section}-${theme}-${width}.png`,
          fullPage: true,
        });
        for (const density of ["comfort", "compact", "spacious"]) {
          await page.evaluate(
            (density) => (document.documentElement.dataset.density = density),
            density,
          );
          const accessibility = await new AxeBuilder({ page })
            .include("main")
            .analyze();
          expect(accessibility.violations).toEqual([]);
        }
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
      });
