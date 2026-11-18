import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { guides } from "../src/help/content";
import { p23 as t } from "../src/i18n/p23";
const base = process.env.P23B_BASE_URL ?? "http://127.0.0.1:13144";
const evidence = process.env.P23B_EVIDENCE_DIR ?? "/tmp/codex-P23b-work/p23b";
mkdirSync(evidence, { recursive: true });
async function setup(context: BrowserContext) {
  let password = "fixture-only";
  if (process.env.P23B_STAND === "true") {
    const line = readFileSync(
      "/home/vishnia/Foodautoteam-stand/accounts.env",
      "utf8",
    )
      .split("\n")
      .find((line) => line.startsWith("STAND_HEAD_PASSWORD="));
    if (!line) throw new Error("Stand head credential missing");
    password = line.slice(line.indexOf("=") + 1).replace(/^["']|["']$/g, "");
  }
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return ["127.0.0.1", "localhost"].includes(url.hostname) ||
      ["data:", "blob:"].includes(url.protocol)
      ? route.continue()
      : route.abort();
  });
  expect(
    (
      await context.request.post(base + "/api/auth/local/login", {
        headers: { Origin: base },
        data: { login: "stand-head", password },
      })
    ).status(),
  ).toBe(200);
  const me = await (await context.request.get(base + "/api/v3/me")).json();
  expect(
    (
      await context.request.put(base + "/api/v3/me/prefs", {
        headers: { Origin: base },
        data: {
          ...me.prefs,
          theme: "light",
          density: "comfort",
          charts: {},
          screen_layouts: {},
          open_tabs: [],
          help_progress: Object.fromEntries(
            ["shell", ...guides.map((g) => g.id)].map((id) => [
              id + "-v1",
              "skipped",
            ]),
          ),
        },
      })
    ).status(),
  ).toBe(200);
}
async function clickPoint(page: Page, id: string) {
  const chart = page.locator(`[data-chart-id="${id}"] .chart`);
  await expect(chart.locator("svg")).toBeVisible();
  const candidates = chart.locator("path[fill]");
  await expect.poll(async () => candidates.count()).toBeGreaterThan(0);
  for (const element of await candidates.all()) {
    const box = await element.boundingBox();
    const fill = await element.getAttribute("fill");
    if (
      box &&
      box.width >= 3 &&
      box.width <= 25 &&
      box.height >= 3 &&
      box.height <= 25 &&
      fill &&
      !["none", "transparent"].includes(fill)
    ) {
      await element.click({ force: true });
      return;
    }
  }
  throw new Error("No visible chart point");
}
test("chart point: home → sales with exact day → scoped registry → Back", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/home");
  await clickPoint(page, "home.trend");
  await expect(page).toHaveURL(/\/sales\?/);
  const sales = new URL(page.url());
  expect(sales.searchParams.get("period")).toMatch(
    /^\d{4}-\d{2}-\d{2}:\d{4}-\d{2}-\d{2}$/,
  );
  const [since, until] = sales.searchParams.get("period")!.split(":");
  expect(since).toBe(until);
  await page.screenshot({ path: `${evidence}/chart-point-sales-1440.png` });
  const plot = page.locator('[data-chart-id="sales.daily"] .chart');
  await expect(plot).toBeVisible();
  await plot.focus();
  await plot.press("Enter");
  await expect(page).toHaveURL(/\/products\?/);
  const registry = new URL(page.url());
  expect(registry.searchParams.get("period")).toBe(
    sales.searchParams.get("period"),
  );
  expect(["wb", "ozon", "ym"]).toContain(registry.searchParams.get("provider"));
  await page.getByRole("button", { name: t.back, exact: true }).click();
  await expect(page).toHaveURL(sales.href);
  writeFileSync(
    `${evidence}/chart-drill.json`,
    JSON.stringify(
      {
        sales: sales.pathname + sales.search,
        registry: registry.pathname + registry.search,
      },
      null,
      2,
    ),
  );
});
test("segments: category, SKU top-N and finance source keep their identity", async ({
  page,
  context,
}) => {
  await setup(context);
  const setChart = async (id: string, data: Record<string, unknown>) =>
    expect(
      (
        await context.request.put(base + `/api/v3/charts/preferences/${id}`, {
          headers: { Origin: base },
          data,
        })
      ).status(),
    ).toBe(200);
  await setChart("sales.daily", {
    view: "table",
    metric: "units",
    breakdown: "products",
    top: 3,
  });
  await page.goto("/sales?period=2026-10-01:2026-10-31&provider=wb");
  const chart = page.locator('[data-chart-id="sales.daily"]');
  await chart.locator("tbody button").first().click();
  await expect(page).toHaveURL(/\/products\/[^?]+\?/);
  expect(new URL(page.url()).searchParams.get("tab")).toBe("sales");
  expect(new URL(page.url()).searchParams.get("provider")).toBe("wb");
  await page.getByRole("button", { name: t.back, exact: true }).click();
  await setChart("sales.daily", {
    view: "table",
    metric: "units",
    breakdown: "categories",
  });
  await page.reload();
  await chart.locator("tbody button").first().click();
  expect(new URL(page.url()).searchParams.get("category")).toBeTruthy();
  await page.goto("/finance?month=2026-10");
  await page
    .locator('[data-chart-id="finance.pnl"] select[aria-label="Вид графика"]')
    .selectOption("table");
  await page
    .locator('[data-chart-id="finance.pnl"] tbody button')
    .first()
    .click();
  await expect(page).toHaveURL(/tab=source/);
  expect(new URL(page.url()).searchParams.get("group")).toBe("revenue");
  await expect(
    page.locator(".p23-route:not([hidden]) .p6-finance"),
  ).toContainText("Выручка");
  await page.screenshot({ path: `${evidence}/chart-finance-source-1440.png` });
});
test("layout panel has one title and help does not reveal a floating skip link", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/home");
  await page.getByRole("button", { name: t.configure, exact: true }).click();
  // H17: the per-block toolbar exists only in customize mode, inside the block frame.
  const toolbar = page.locator('[data-block="summary"] .p23-block-toolbar');
  await expect(toolbar).toBeVisible();
  expect((await toolbar.innerText()).match(/Показатели/g)).toHaveLength(1);
  for (const [width, theme] of [
    [1440, "light"],
    [1920, "dark"],
    [390, "light"],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(
      ({ theme, width }) => {
        document.documentElement.dataset.theme = theme;
        document.documentElement.dataset.density =
          width === 1920 ? "spacious" : "comfort";
      },
      { theme, width },
    );
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      )
      .toBe(true);
    await page.screenshot({ path: `${evidence}/layout-${width}-${theme}.png` });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "light";
  });
  await page
    .getByRole("button", { name: `${t.sectionHelp}: Мой день`, exact: true })
    .click();
  await expect(page.locator(".p23-help-panel")).toBeVisible();
  const link = page.locator(".skip-link");
  expect(await link.innerText()).toBe(t.skipToContent);
  expect((await link.boundingBox())!.y).toBeLessThan(0);
  await page.screenshot({ path: `${evidence}/help-layout-1440.png` });
});
