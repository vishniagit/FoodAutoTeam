import { test, expect, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { p } from "../src/sections/products/copy";
import { defaultView } from "../src/sections/products/model";
import type { components } from "../src/api/schema";

const origin = "http://127.0.0.1:13114";
const evidence = new URL(
  "../../../docs/platform/reports/P34fix-evidence/",
  import.meta.url,
).pathname;
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((s) => s.includes("="))
    .map((s) => [s.slice(0, s.indexOf("=")), s.slice(s.indexOf("=") + 1)]),
);
type Prefs = components["schemas"]["Prefs"];
async function settle(page: Page) {
  await expect(page.locator("main .skeleton")).toHaveCount(0);
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all(
      document.getAnimations().map((a) => a.finished.catch(() => {})),
    );
  });
  // ECharts' JS animation uses the same 180ms duration as P1.
  await page.waitForTimeout(250);
}

test("P1 and live: matched theme, density, product and viewport", async ({
  page,
  context,
}) => {
  mkdirSync(evidence, { recursive: true });
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const login = await context.request.post(`${origin}/api/auth/local/login`, {
    headers: { Origin: origin },
    data: { login: "stand-head", password: accounts.STAND_HEAD_PASSWORD },
  });
  expect(login.status()).toBe(200);
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const productId = "bb0b6bea-8d7d-496e-a4b5-bbb8b012068f";
  const results: unknown[] = [];
  try {
    const cases = [
      { screen: "day", theme: "light", density: "comfort", width: 1440 },
      { screen: "day", theme: "dark", density: "comfort", width: 1440 },
      { screen: "products", theme: "light", density: "comfort", width: 1440 },
      { screen: "products", theme: "light", density: "compact", width: 1440 },
      { screen: "product", theme: "light", density: "comfort", width: 1440 },
      {
        screen: "product-sales",
        theme: "light",
        density: "comfort",
        width: 1440,
      },
      ...["day", "products", "product", "product-sales"].map((screen) => ({
        screen,
        theme: "light",
        density: "comfort",
        width: 390,
      })),
      ...["day", "products"].map((screen) => ({
        screen,
        theme: "light",
        density: "comfort",
        width: 1920,
      })),
    ];
    for (const row of cases) {
      const prefs = {
        ...original,
        theme: row.theme,
        density: row.density,
        accent: "green",
        collapsed: false,
        open_tabs: [],
        products: { current: defaultView, views: [], layout: "table" },
      };
      expect(
        (
          await context.request.put(`${origin}/api/v3/me/prefs`, {
            headers: { Origin: origin },
            data: prefs,
          })
        ).status(),
      ).toBe(200);
      await page.setViewportSize({ width: row.width, height: 1000 });
      await page.goto("/lab");
      await page.evaluate(
        (value) =>
          localStorage.setItem(
            "slimteam:lab:preferences",
            JSON.stringify(value),
          ),
        { ...prefs, role: "head", direction: "a", chartPatterns: false },
      );
      const prototype = row.screen.startsWith("product-")
        ? "product"
        : row.screen;
      await page.goto(`/lab/screens/${prototype}`);
      await expect(page.locator(`[data-screen="${prototype}"]`)).toBeVisible();
      await settle(page);
      const name = `${row.screen}-${row.theme}-${row.density}-${row.width}`;
      await page.screenshot({
        path: `${evidence}/${name}-p1.png`,
        fullPage: true,
      });
      const route =
        row.screen === "day"
          ? "/home"
          : row.screen === "products"
            ? "/products"
            : `/products/${productId}`;
      await page.goto(route);
      await expect(
        page
          .locator(
            row.screen === "day"
              ? ".p3-day .day-hero"
              : row.screen === "products"
                ? '.p4-grid tbody tr[tabindex="0"]'
                : ".p4-detail .real-product-hero",
          )
          .first(),
      ).toBeVisible();
      if (row.screen === "product-sales")
        await page.getByRole("tab", { name: p.sales, exact: true }).click();
      await settle(page);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      );
      const overlays = await page.locator('[role="dialog"], .overlay').count();
      const repeatedHeader = await page
        .getByRole("heading", { name: p.title, exact: true, level: 1 })
        .count();
      results.push({
        ...row,
        overflow,
        overlays,
        product_headers: repeatedHeader,
      });
      expect(overflow).toBe(false);
      expect(overlays).toBe(0);
      if (row.screen === "products") {
        expect(repeatedHeader).toBe(1);
        expect(await page.locator(".p4-products .toolbar").count()).toBe(1);
        await expect(
          page.getByRole("combobox", { name: p.category, exact: true }),
        ).toHaveCount(0);
        if (row.width >= 1440) {
          const tops = await page
            .locator(".p4-products .toolbar > :not(.grow)")
            .evaluateAll((nodes) =>
              nodes.map((n) => n.getBoundingClientRect().top),
            );
          expect(Math.max(...tops) - Math.min(...tops)).toBeLessThanOrEqual(4);
        }
      }
      await page.screenshot({
        path: `${evidence}/${name}-live.png`,
        fullPage: true,
      });
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/products");
    await expect(page.locator(".p4-grid")).toBeVisible();
    await page.getByRole("button", { name: p.tiles, exact: true }).click();
    await expect(page.locator(".p4-tile").first()).toBeVisible();
    await settle(page);
    await page.screenshot({
      path: `${evidence}/tiles-live-1440.png`,
      fullPage: true,
    });
    await page.getByRole("tab", { name: p.matching, exact: true }).click();
    await expect(
      page.getByRole("heading", { name: new RegExp(p.missing) }),
    ).toBeVisible();
    await settle(page);
    await page.screenshot({
      path: `${evidence}/matching-live-1440.png`,
      fullPage: true,
    });
  } finally {
    writeFileSync(
      `${evidence}/visual-checks.json`,
      JSON.stringify(results, null, 2),
    );
    expect(
      (
        await context.request.put(`${origin}/api/v3/me/prefs`, {
          headers: { Origin: origin },
          data: original,
        })
      ).status(),
    ).toBe(200);
  }
});
