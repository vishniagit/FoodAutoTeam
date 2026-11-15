import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { p } from "../src/sections/products/copy";
import { defaultView } from "../src/sections/products/model";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = process.env.PLATFORM_BROWSER_ORIGIN ?? "http://127.0.0.1:13116";
const evidence =
  process.env.PLATFORM_EVIDENCE_DIR ??
  new URL("../../../docs/platform/reports/P4-evidence/", import.meta.url)
    .pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1)];
    }),
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page.locator('input[name="password"]').evaluate((e, password) => {
    (e as HTMLInputElement).value = password;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/auth/local/login") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: s.login, exact: true }).click();
  const status = (await response).status();
  await page
    .locator('input[name="password"]')
    .evaluate((e) => {
      (e as HTMLInputElement).value = "";
    })
    .catch(() => {});
  expect(status).toBe(200);
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
}
async function prefs(context: BrowserContext, value: Prefs) {
  expect(
    (
      await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: value,
      })
    ).status(),
  ).toBe(200);
}
async function registry(page: Page) {
  await page
    .getByRole("link", { name: s.sections.products, exact: true })
    .click();
  await expect(
    page.locator('.p4-grid tbody tr[tabindex="0"]').first(),
  ).toBeVisible();
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "manager", "designer"]) {
  test(`${role}: live registry, inspector and seven detail sections`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await login(page, role);
    const original = (
      await (await context.request.get(`${origin}/api/v3/me`)).json()
    ).prefs as Prefs;
    try {
      await prefs(context, {
        ...original,
        products: { layout: "table", current: defaultView, views: [] },
      });
      await page.reload();
      await registry(page);
      await page.screenshot({
        path: `${evidence}/${role}-registry-1440.png`,
        fullPage: true,
      });
      await page.locator(".p4-grid .product-cell").first().click();
      const inspector = page.getByRole("dialog");
      await expect(
        inspector.locator(".p4-detail .real-product-hero h2"),
      ).toBeVisible();
      for (const label of [
        p.content,
        p.sales,
        p.stocks,
        p.economics,
        p.quality,
        p.history,
        p.overview,
      ]) {
        await inspector.getByRole("tab", { name: label, exact: true }).click();
        if (label === p.economics && role !== "head")
          await expect(
            inspector.getByText(p.financeDenied, { exact: true }),
          ).toBeVisible();
      }
      await inspector
        .getByRole("button", { name: s.close, exact: true })
        .click();
      await page
        .locator(`.p4-grid button[aria-label^="${p.open}"]`)
        .first()
        .click();
      await expect(page).toHaveURL(/\/products\/.+/);
      await expect(
        page.locator("main .p4-detail .real-product-hero h2"),
      ).toBeVisible();
      await page.screenshot({
        path: `${evidence}/${role}-detail-1440.png`,
        fullPage: true,
      });
      if (role === "head")
        for (const [index, label] of [
          p.content,
          p.sales,
          p.stocks,
          p.economics,
          p.quality,
          p.history,
        ].entries()) {
          await page.getByRole("tab", { name: label, exact: true }).click();
          await expect(
            page.getByRole("status", { name: s.loading }),
          ).toHaveCount(0);
          await page.screenshot({
            path: `${evidence}/detail-tab-${index + 1}-1440.png`,
            fullPage: true,
          });
        }
      await page.getByRole("tab", { name: p.content, exact: true }).click();
      await expect(page.getByText(p.readOnly, { exact: true })).toBeVisible();
      await registry(page);
      await page.getByRole("button", { name: p.tiles, exact: true }).click();
      await expect(page.locator(".p4-tile").first()).toBeVisible();
      await expect
        .poll(
          async () =>
            (await (await context.request.get(`${origin}/api/v3/me`)).json())
              .prefs.products.layout,
        )
        .toBe("tiles");
      await page.reload();
      await expect(page.locator(".p4-tile").first()).toBeVisible();
      if (role === "head")
        await page.screenshot({
          path: `${evidence}/tiles-1440.png`,
          fullPage: true,
        });
      await page.getByRole("tab", { name: p.matching, exact: true }).click();
      await expect(
        page.getByRole("heading", { name: new RegExp(p.missing) }),
      ).toBeVisible();
      if (role === "head")
        await page.screenshot({
          path: `${evidence}/matching-1440.png`,
          fullPage: true,
        });
      expect(errors).toEqual([]);
    } finally {
      await prefs(context, original);
    }
  });
}
test("saved view, filters, selected XLSX export and bulk tasks", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const created: { id: string; version: number }[] = [];
  page.on("response", async (response) => {
    if (
      response.request().method() === "POST" &&
      response.url().endsWith("/api/v3/tasks") &&
      response.status() === 201
    )
      created.push(await response.json());
  });
  try {
    await prefs(context, {
      ...original,
      products: { layout: "table", current: defaultView, views: [] },
    });
    await page.reload();
    await registry(page);
    await page
      .getByRole("columnheader", { name: p.stock, exact: true })
      .getByRole("button")
      .click();
    await page
      .getByRole("columnheader", { name: p.stock, exact: true })
      .getByRole("button")
      .click();
    await page.getByRole("button", { name: p.columns, exact: true }).click();
    await page.getByRole("checkbox", { name: p.change, exact: true }).click();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: p.saveView, exact: true }).click();
    await page
      .getByRole("dialog", { name: p.view })
      .getByRole("button", { name: p.saveView, exact: true })
      .click();
    await page.getByLabel(p.viewName, { exact: true }).fill("P4 проверка");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: p.save, exact: true })
      .click();
    await expect
      .poll(
        async () =>
          (await (await context.request.get(`${origin}/api/v3/me`)).json())
            .prefs.products.views.length,
      )
      .toBe(1);
    await page.reload();
    await page.getByRole("button", { name: p.saveView, exact: true }).click();
    await expect(
      page.getByRole("combobox", { name: p.view, exact: true }),
    ).toContainText("P4 проверка");
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("columnheader", { name: p.stock, exact: true }),
    ).toHaveAttribute("aria-sort", "descending");
    await expect(
      page.getByRole("columnheader", { name: p.change, exact: true }),
    ).toHaveCount(0);
    await page.locator('.p4-grid tbody button[role="checkbox"]').nth(0).click();
    await page.locator('.p4-grid tbody button[role="checkbox"]').nth(1).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: p.export, exact: true }).click();
    expect((await download).suggestedFilename()).toBe("Товары.xlsx");
    await page.getByRole("button", { name: p.task, exact: true }).click();
    await page
      .getByLabel(p.taskTitle, { exact: true })
      .fill("P4: тестовая проверка товара");
    await page.getByLabel(p.due, { exact: true }).fill("01.12.2026");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: p.task, exact: true })
      .click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect.poll(() => created.length).toBe(2);
    await page
      .getByLabel(p.search, { exact: true })
      .fill("P4-нет-такого-товара");
    await expect(
      page.getByRole("heading", { name: p.empty, exact: true }),
    ).toBeVisible();
    const invalid = await context.request.get(
      `${origin}/api/v3/products?stock_level=invalid`,
    );
    expect(invalid.status()).toBe(422);
  } finally {
    for (const task of created)
      expect(
        (
          await context.request.patch(`${origin}/api/v3/tasks/${task.id}`, {
            headers: { Origin: origin },
            data: { version: task.version, status: "cancelled" },
          })
        ).status(),
      ).toBe(200);
    await prefs(context, original);
  }
});
test("axe light/dark × three densities; responsive screens and cached transition", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const results: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          products: { layout: "table", current: defaultView, views: [] },
        });
        await page.reload();
        await registry(page);
        const registryAxe = await new AxeBuilder({ page })
          .include("main")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        results.push({
          theme,
          density,
          screen: "registry",
          violations: registryAxe.violations,
        });
        expect(registryAxe.violations).toEqual([]);
        await page.screenshot({
          path: `${evidence}/registry-${theme}-${density}-1440.png`,
          fullPage: true,
        });
        await page.getByRole("button", { name: p.tiles, exact: true }).click();
        await expect(page.locator(".p4-tile").first()).toBeVisible();
        const tilesAxe = await new AxeBuilder({ page })
          .include("main")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        results.push({
          theme,
          density,
          screen: "tiles",
          violations: tilesAxe.violations,
        });
        expect(tilesAxe.violations).toEqual([]);
        await page.getByRole("button", { name: p.table, exact: true }).click();
        await page.getByRole("tab", { name: p.matching, exact: true }).click();
        await expect(
          page.getByRole("heading", { name: new RegExp(p.missing) }),
        ).toBeVisible();
        const matchingAxe = await new AxeBuilder({ page })
          .include("main")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        results.push({
          theme,
          density,
          screen: "matching",
          violations: matchingAxe.violations,
        });
        expect(matchingAxe.violations).toEqual([]);
        await page.getByRole("tab", { name: p.registry, exact: true }).click();
        await page
          .locator(`.p4-grid button[aria-label^="${p.open}"]`)
          .first()
          .click();
        await expect(
          page.locator(".p4-detail .real-product-hero h2"),
        ).toBeVisible();
        for (const tab of [
          p.overview,
          p.content,
          p.sales,
          p.stocks,
          p.economics,
          p.quality,
          p.history,
        ]) {
          await page.getByRole("tab", { name: tab, exact: true }).click();
          await expect(
            page.getByRole("status", { name: s.loading }),
          ).toHaveCount(0);
          const detailAxe = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          results.push({
            theme,
            density,
            screen: tab,
            violations: detailAxe.violations,
          });
          expect(detailAxe.violations).toEqual([]);
        }
      }
    await registry(page);
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({
        path: `${evidence}/registry-dark-${width}.png`,
        fullPage: true,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await page
        .locator(`.p4-grid button[aria-label^="${p.open}"]`)
        .first()
        .click();
      await expect(
        page.locator(".p4-detail .real-product-hero h2"),
      ).toBeVisible();
      await page.screenshot({
        path: `${evidence}/detail-dark-${width}.png`,
        fullPage: true,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await page.goto("/products");
      await expect(page.locator(".p4-grid")).toBeVisible();
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("link", { name: s.sections.tasks, exact: true })
      .click();
    const elapsed = await page.evaluate(async () => {
      const start = performance.now();
      return await new Promise<number>((resolve) => {
        const observer = new MutationObserver(() => {
          if (document.querySelector(".p4-grid tbody tr[tabindex]")) {
            observer.disconnect();
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.getElementById("content")!, {
          childList: true,
          subtree: true,
        });
        (
          document.querySelector('a[href="/products"]') as HTMLAnchorElement
        ).click();
      });
    });
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(results, null, 2));
    await prefs(context, original);
  }
});
test("1000 rows: bounded DOM and frame timings (synthetic performance dataset)", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  try {
    await prefs(context, {
      ...original,
      products: { layout: "table", current: defaultView, views: [] },
    });
    const live = await (
      await context.request.get(`${origin}/api/v3/products?limit=200`)
    ).json();
    const rows = Array.from({ length: 1000 }, (_, i) => ({
      ...live.items[i % live.items.length],
      id: `p4-perf-${i}`,
    }));
    await page.route("**/api/v3/products?*", (route) =>
      route.fulfill({
        json: { ...live, items: rows, total: 1000, next_cursor: null },
      }),
    );
    await page.reload();
    await registry(page);
    const result = await page.locator(".p4-grid").evaluate(async (grid) => {
      const times: number[] = [];
      let previous = performance.now();
      let maxRows = 0;
      for (let i = 0; i < 80; i++) {
        grid.scrollTop = (i * (grid.scrollHeight - grid.clientHeight)) / 79;
        await new Promise(requestAnimationFrame);
        const now = performance.now();
        times.push(now - previous);
        previous = now;
        maxRows = Math.max(
          maxRows,
          grid.querySelectorAll('tbody tr[tabindex="0"]').length,
        );
      }
      const sorted = times.slice(5).sort((a, b) => a - b);
      return {
        p95_frame_ms: sorted[Math.floor(sorted.length * 0.95)],
        max_frame_ms: Math.max(...sorted),
        max_dom_rows: maxRows,
        count: Number(grid.getAttribute("data-row-count")),
      };
    });
    writeFileSync(
      `${evidence}/virtualization.json`,
      JSON.stringify(result, null, 2),
    );
    expect(result.count).toBe(1000);
    expect(result.max_dom_rows).toBeLessThan(50);
    expect(result.p95_frame_ms).toBeLessThan(50);
  } finally {
    await prefs(context, original);
  }
});
