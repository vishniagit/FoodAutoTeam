import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/tables/copy";
import { p24 } from "../src/i18n/p24";
import { charts } from "../src/i18n/charts";
const base = process.env.P26_BASE_URL ?? "http://127.0.0.1:13142";
const evidence = resolve(
  process.env.P26_EVIDENCE_DIR ?? "../../docs/platform/reports/P26b-evidence",
);
test("P19 + P24 + P26: chart, row menu, grouped selection, cancel and delete", async ({
  page,
  context,
}) => {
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
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const login = await context.request.post(`${base}/api/auth/local/login`, {
    headers: { Origin: base },
    data: { login: "stand-head", password: accounts.STAND_HEAD_PASSWORD },
  });
  expect(login.status()).toBe(200);
  const create = await context.request.post(`${base}/api/v3/tables`, {
    headers: { Origin: base },
    data: {
      name: "P26b · Интеграция",
      acl: { read: ["head"], write: ["head"] },
    },
  });
  expect(create.status()).toBe(201);
  const { id } = await create.json();
  for (const column of [
    { key: "name", title: "Название", type: "text" },
    { key: "amount", title: "Количество", type: "number" },
    { key: "group", title: "Группа", type: "text" },
  ]) {
    const result = await context.request.post(
      `${base}/api/v3/tables/${id}/columns`,
      { headers: { Origin: base }, data: column },
    );
    expect(result.status()).toBe(201);
  }
  const add = await context.request.post(`${base}/api/v3/tables/${id}/rows`, {
    headers: { Origin: base },
    data: {
      rows: [
        { cells: { name: "Первая", amount: "10", group: "А" } },
        { cells: { name: "Вторая", amount: "20", group: "А" } },
        { cells: { name: "Третья", amount: "30", group: "Б" } },
      ],
    },
  });
  expect(add.status()).toBe(201);
  const original = (await add.json()).items;
  await page.goto(`/tables/${id}`);
  const canvas = page.locator(".p89-grid canvas").first();
  await expect(canvas).toBeVisible();
  await page.getByRole("tab", { name: charts.chartsTab, exact: true }).click();
  await expect(page.locator(".chart-figure")).toBeVisible();
  await expect
    .poll(async () => {
      const detail = await (
        await context.request.get(`${base}/api/v3/tables/${id}`)
      ).json();
      return detail.views.some(
        (view: { kind: string }) => view.kind === "chart",
      );
    })
    .toBe(true);
  await page.reload();
  await expect(page.locator(".chart-figure")).toBeVisible();
  await page.screenshot({ path: `${evidence}/chart-1440.png` });
  await page.getByRole("tab", { name: t.grid, exact: true }).click();
  // Group headers must not shift the identities used by context menus or selection.
  await page.locator(".p89-view-settings > summary").click();
  await page.getByRole("combobox", { name: t.group, exact: true }).click();
  await page.getByRole("option", { name: "Группа", exact: true }).click();
  await page.locator(".p89-view-settings > summary").click();
  await expect(page.getByTestId("table-viewport")).toHaveAttribute(
    "data-group-count",
    "2",
  );
  await canvas.click({
    button: "right",
    position: { x: 130, y: 100 },
    force: true,
  });
  await expect(page.getByRole("menu")).toContainText(p24.copyCode);
  await page.screenshot({ path: `${evidence}/row-menu-1440.png` });
  await page.getByRole("menuitem", { name: t.deleteRows, exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(p24.selected(1));
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const read = async () =>
    (
      await (
        await context.request.get(`${base}/api/v3/tables/${id}/rows`)
      ).json()
    ).items;
  expect((await read()).length).toBe(3);
  await page.getByRole("button", { name: p24.clear, exact: true }).click();
  // Two row markers below the group heading, without selecting the heading.
  await canvas.click({ position: { x: 20, y: 100 }, force: true });
  await canvas.click({
    position: { x: 20, y: 140 },
    modifiers: ["Control"],
    force: true,
  });
  const bulk = page.getByRole("complementary", { name: p24.selection });
  await expect(bulk).toContainText(p24.selected(2));
  await bulk.getByRole("button", { name: t.deleteRows, exact: true }).click();
  await page.screenshot({ path: `${evidence}/bulk-confirm-1440.png` });
  await page.keyboard.press("Escape");
  expect((await read()).length).toBe(3);
  await bulk.getByRole("button", { name: t.deleteRows, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: p24.confirm, exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(p24.result(2, 0));
  const remaining = await read();
  expect(remaining.map((row: { id: string }) => row.id)).toEqual([
    original[2].id,
  ]);
  await page.keyboard.press("Escape");
  await expect(bulk).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 1000 });
  await expect(canvas).toBeVisible();
  await expect(page.locator(".p26-row-cards")).toHaveCount(0);
  await expect(
    page.locator(".p1089-table-toolbar").getByRole("button"),
  ).toHaveCount(2);
  await page.getByRole("button", { name: t.actions, exact: true }).click();
  await page.getByRole("menuitem", { name: t.adapt, exact: true }).click();
  const sheet = page.getByRole("dialog");
  for (const label of [t.fit, t.contentWidth, t.columns, t.fullscreen])
    await expect(
      sheet.getByRole("button", { name: label, exact: true }),
    ).toBeVisible();
  await expect(
    sheet.getByRole("combobox", { name: t.view, exact: true }),
  ).toBeVisible();
  await expect(
    sheet.getByRole("combobox", { name: t.narrowView, exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: `${evidence}/mobile-tools-390.png` });
  await sheet
    .getByRole("combobox", { name: t.narrowView, exact: true })
    .click();
  await page.getByRole("option", { name: t.cards, exact: true }).click();
  await sheet.getByRole("button", { name: "Закрыть", exact: true }).click();
  await expect(page.locator(".p26-row-cards")).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  const violations: Record<string, unknown> = {};
  for (const theme of ["light", "dark"]) {
    await page.evaluate((theme) => {
      document.documentElement.dataset.theme = theme;
    }, theme);
    await page.evaluate(async () => {
      await new Promise<void>((resolve) =>
        requestAnimationFrame(() => resolve()),
      );
      await Promise.all(
        document
          .getAnimations()
          .filter((animation) =>
            Number.isFinite(animation.effect?.getComputedTiming().endTime ?? 0),
          )
          .map((animation) => animation.finished.catch(() => undefined)),
      );
    });
    violations[theme] = (
      await new AxeBuilder({ page })
        .include('[data-testid="table-screen"]')
        .analyze()
    ).violations;
  }
  writeFileSync(
    `${evidence}/axe-integration.json`,
    JSON.stringify(violations, null, 2),
  );
  expect(Object.values(violations).flat()).toEqual([]);
});
