import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/new-products/copy";
const base = `http://${process.env.P13A_BIND_HOST ?? "127.0.0.1"}:13114`;
const evidence = resolve("../../docs/platform/reports/P13a-evidence");
const fixture = process.env.P13A_FIXTURE === "true";
const secrets = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const n = l.indexOf("=");
      return [l.slice(0, n), l.slice(n + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role: string) {
  await context.route("**/*", (route) => {
    const u = new URL(route.request().url());
    return ["127.0.0.1", "127.0.0.2", "localhost"].includes(u.hostname)
      ? route.continue()
      : route.abort();
  });
  const r = await context.request.post(base + "/api/auth/local/login", {
    headers: { Origin: base },
    data: {
      login: "stand-" + role,
      password: fixture
        ? "fixture-only"
        : secrets["STAND_" + role.toUpperCase() + "_PASSWORD"],
    },
  });
  expect(r.status()).toBe(200);
}
async function opened(page: Page) {
  await page.goto("/new-products");
  await expect(page.locator("[data-p13a]")).toBeVisible();
  await expect(
    page.getByRole("tab", { name: t.funnel, exact: true }),
  ).toBeVisible();
}
test("stand: three roles, empty data, cached navigation and response budget", async ({
  browser,
}) => {
  test.skip(fixture);
  const timings: Record<string, unknown> = {};
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext({ reducedMotion: "reduce" });
    await login(context, role);
    const page = await context.newPage();
    const before = performance.now();
    const r = await context.request.get(base + "/api/v3/new-products");
    const ms = performance.now() - before;
    timings[role] = { response_ms: ms, status: r.status() };
    if (role === "head") {
      expect(r.status()).toBe(200);
      expect(ms).toBeLessThan(500);
      expect((await r.json()).total).toBe(0);
      await opened(page);
      await expect(page.getByText(t.empty, { exact: true })).toBeVisible();
      for (const tab of [t.research, t.samples, t.launch]) {
        await page.getByRole("tab", { name: tab, exact: true }).click();
        await expect(
          page.getByRole("tabpanel", { name: tab, exact: true }),
        ).toBeVisible();
      }
      await page.getByRole("tab", { name: t.funnel, exact: true }).click();
      await page
        .getByRole("link", { name: "Задачи", exact: true })
        .first()
        .click();
      const cached = await page.evaluate(async () => {
        const link = [
          ...document.querySelectorAll<HTMLAnchorElement>("a"),
        ].find((a) => a.pathname === "/new-products")!;
        const at = performance.now();
        link.click();
        await new Promise<void>((resolve) => {
          const check = () =>
            document.querySelector("[data-p13a]")
              ? resolve()
              : requestAnimationFrame(check);
          check();
        });
        return performance.now() - at;
      });
      timings.cached_transition_ms = cached;
      expect(cached).toBeLessThan(200);
    } else {
      expect(r.status()).toBe(403);
      await page.goto("/new-products");
      await expect(page.locator("[data-p13a]")).toHaveCount(0);
      await expect(
        page.getByRole("link", { name: t.title, exact: true }),
      ).toHaveCount(0);
    }
    await context.close();
  }
  writeFileSync(
    evidence + "/stand-timings.json",
    JSON.stringify(timings, null, 2),
  );
});
test("stand: themes, densities and viewport screenshots", async ({
  context,
  page,
}) => {
  test.skip(fixture);
  await login(context, "head");
  await opened(page);
  const violations: Record<string, unknown> = {};
  writeFileSync(
    evidence + (fixture ? "/axe-full-fixture.json" : "/axe-full-stand.json"),
    JSON.stringify(
      (await new AxeBuilder({ page }).analyze()).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
      null,
      2,
    ),
  );
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) => {
          Object.assign(document.documentElement.dataset, { theme, density });
        },
        { theme, density },
      );
      await page.waitForTimeout(250);
      violations[theme + "-" + density] = (
        await new AxeBuilder({ page }).include("[data-p13a]").analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
      expect(violations[theme + "-" + density]).toEqual([]);
    }
  for (const [width, theme, density] of [
    [1440, "light", "comfort"],
    [1920, "dark", "spacious"],
    [390, "light", "comfort"],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(
      ({ theme, density }) =>
        Object.assign(document.documentElement.dataset, { theme, density }),
      { theme, density },
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.waitForTimeout(500);
    await page.screenshot({
      animations: "disabled",
      path: `${evidence}/stand-${width}-${theme}-${density}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/lab/screens/products");
  await expect(
    page.getByRole("heading", { name: "Товары", exact: true }).first(),
  ).toBeVisible();
  await page.evaluate(() =>
    Object.assign(document.documentElement.dataset, {
      theme: "light",
      density: "comfort",
    }),
  );
  await page.waitForTimeout(500);
  await page.screenshot({
    path: evidence + "/P1-products-1440-light-comfort.png",
    animations: "disabled",
    fullPage: true,
  });
  writeFileSync(
    evidence + "/axe-stand.json",
    JSON.stringify(violations, null, 2),
  );
});
test("fixture: head moves idea, reads history and opens selected SKU factory", async ({
  context,
  page,
}) => {
  test.skip(!fixture);
  await login(context, "head");
  const created = await context.request.post(
    base + "/api/v3/new-products/ideas",
    {
      headers: { Origin: base },
      data: {
        title: "Паста с какао · проверка интерфейса",
        concept: "Проверить новую линейку завтраков",
        price: "200.01",
        cost: "50.02",
        request_id: crypto.randomUUID(),
      },
    },
  );
  expect(created.status()).toBe(201);
  await opened(page);
  await page
    .getByRole("button", { name: "Паста с какао · проверка интерфейса" })
    .first()
    .click();
  const inspector = page.getByRole("dialog");
  await expect(inspector).toBeVisible();
  await inspector
    .getByLabel(t.reason, { exact: true })
    .fill("Передаём на рассмотрение команды");
  await inspector
    .getByRole("button", { name: t.actions.submit, exact: true })
    .click();
  await expect(
    inspector.getByText(t.actions.submit, { exact: true }),
  ).toBeVisible();
  await expect(
    inspector.getByText("Передаём на рассмотрение команды", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: /Гранола с ягодами · запуск/ })
    .click();
  await expect(
    page
      .getByRole("dialog")
      .getByRole("button", { name: t.factory, exact: true }),
  ).toBeVisible();
  expect(
    (await new AxeBuilder({ page }).include('[role="dialog"]').analyze())
      .violations,
  ).toEqual([]);
  await page.screenshot({
    path: evidence + "/fixture-inspector-1440.png",
    animations: "disabled",
  });
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.factory, exact: true })
    .click();
  await expect(page).toHaveURL(/\/factory\?sku=p13-sku/);
  // The factory may report missing marketplace dictionaries; selected product stays in the URL.
  await page.goto("/new-products");
  await expect(page.locator("[data-p13a]")).toBeVisible();
  await page.getByRole("tab", { name: t.samples, exact: true }).click();
  await page
    .getByRole("button", { name: t.actions.shipped, exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByLabel(t.reason, { exact: true })
    .fill("Передано перевозчику");
  await page
    .getByRole("dialog")
    .getByLabel(t.tracking, { exact: true })
    .fill("Тестовый трек");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.save, exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(
    page.getByRole("cell", { name: t.statuses.shipped, exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: t.research, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.radar, exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: t.launch, exact: true }).click();
  await expect(
    page.getByRole("button", { name: t.factory, exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: t.funnel, exact: true }).click();
  await page.getByLabel(t.view, { exact: true }).click();
  await page.getByRole("option", { name: t.table, exact: true }).click();
  await expect(
    page.getByRole("table", { name: t.funnel, exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: evidence + "/fixture-table-1440-light-comfort.png",
    animations: "disabled",
  });
  await page.getByLabel(t.view, { exact: true }).click();
  await page.getByRole("option", { name: t.board, exact: true }).click();
  const violations: Record<string, unknown> = {};
  writeFileSync(
    evidence + (fixture ? "/axe-full-fixture.json" : "/axe-full-stand.json"),
    JSON.stringify(
      (await new AxeBuilder({ page }).analyze()).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
      null,
      2,
    ),
  );
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      await page.waitForTimeout(250);
      violations[theme + "-" + density] = (
        await new AxeBuilder({ page }).include("[data-p13a]").analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
      expect(violations[theme + "-" + density]).toEqual([]);
    }
  for (const [width, theme, density] of [
    [1440, "light", "comfort"],
    [1920, "dark", "spacious"],
    [390, "light", "comfort"],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(
      ({ theme, density }) =>
        Object.assign(document.documentElement.dataset, { theme, density }),
      { theme, density },
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.waitForTimeout(500);
    await page.screenshot({
      animations: "disabled",
      path: `${evidence}/fixture-${width}-${theme}-${density}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/lab/screens/products");
  await expect(
    page.getByRole("heading", { name: "Товары", exact: true }).first(),
  ).toBeVisible();
  await page.evaluate(() =>
    Object.assign(document.documentElement.dataset, {
      theme: "light",
      density: "comfort",
    }),
  );
  await page.waitForTimeout(500);
  await page.screenshot({
    path: evidence + "/P1-products-1440-light-comfort.png",
    animations: "disabled",
    fullPage: true,
  });
  writeFileSync(
    evidence + "/axe-fixture.json",
    JSON.stringify(violations, null, 2),
  );
});
