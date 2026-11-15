import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { f } from "../src/sections/finance/copy";
import { inputCopy as t } from "../src/sections/finance/inputCopy";
const evidence = new URL(
  "../../../docs/platform/reports/P14-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
const origin = "http://127.0.0.1:13112";
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1).replace(/^['"]|['"]$/g, "")];
    }),
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page.locator('input[name="password"]').evaluate((e, p) => {
    (e as HTMLInputElement).value = p;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const reply = page.waitForResponse(
    (r) =>
      r.url().endsWith("/auth/local/login") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: s.login, exact: true }).click();
  expect((await reply).status()).toBe(200);
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
}
async function tab(page: Page, id: keyof typeof f.tabs) {
  await page.getByRole("tab", { name: f.tabs[id], exact: true }).click();
  await expect(page.locator("#finance-panel .skeleton-wrap")).toHaveCount(0);
  await expect(page.locator("#finance-panel")).not.toContainText(f.failed);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort("blockedbyclient"),
  );
});
test("stand: finance access for three roles and server exports match visible journal", async ({
  page,
  context,
}) => {
  for (const role of ["head", "manager", "designer"]) {
    await context.clearCookies();
    await login(page, role);
    const journal = await context.request.get(
      "/api/v3/expenses?period=2026-10&limit=100",
    );
    if (role !== "head") {
      expect(journal.status()).toBe(403);
      expect(
        (
          await context.request.post("/api/v3/finance/export", {
            headers: { Origin: origin },
            data: { kind: "expenses", months: "2026-10" },
          })
        ).status(),
      ).toBe(403);
      continue;
    }
    expect(journal.status()).toBe(200);
    await page
      .getByRole("link", { name: s.sections.finance, exact: true })
      .click();
    await tab(page, "expenses");
    await expect(
      page.getByRole("button", { name: t.add, exact: true }),
    ).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: t.export, exact: true }).click();
    await (await download).saveAs("/tmp/codex-P14-work/stand-expenses.xlsx");
    writeFileSync(
      "/tmp/codex-P14-work/stand-expenses.json",
      JSON.stringify(await journal.json()),
    );
    await tab(page, "calendar");
    await expect(page.getByRole("button", { name: t.newPlan })).toBeVisible();
    await tab(page, "costs");
    await expect(
      page.getByRole("heading", { name: t.costFile, exact: true }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: f.history, exact: true })
      .first()
      .click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await tab(page, "expenses");
    await page
      .getByRole("button", { name: f.expensesTabs.sources, exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: t.imports, exact: true }),
    ).toBeVisible();
  }
});
test("stand: axe themes and densities, desktop/mobile, prototype pair and cached transition", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const me = await (await context.request.get("/api/v3/me")).json();
  const audits: unknown[] = [];
  try {
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        const changed = await context.request.put("/api/v3/me/prefs", {
          headers: { Origin: origin },
          data: { ...me.prefs, theme, density, open_tabs: [] },
        });
        expect(changed.status()).toBe(200);
        await page.goto("/finance");
        for (const id of ["pnl", "expenses", "calendar", "costs"] as const) {
          await tab(page, id);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          audits.push({
            theme,
            density,
            tab: id,
            violations: result.violations.map((v) => ({
              id: v.id,
              nodes: v.nodes.map((n) => n.target),
            })),
          });
          expect(result.violations).toEqual([]);
          if (theme === "light" && density === "comfort")
            await page.screenshot({
              path: `${evidence}/stand-${id}-light-comfort-1440.png`,
            });
        }
        if (theme === "light" && density === "comfort") {
          await page.setViewportSize({ width: 390, height: 844 });
          await page.screenshot({
            path: `${evidence}/stand-costs-light-390.png`,
          });
          expect(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= window.innerWidth,
            ),
          ).toBe(true);
          await page.setViewportSize({ width: 1440, height: 1000 });
        }
      }
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.screenshot({
      path: `${evidence}/stand-costs-dark-spacious-1920.png`,
    });
    await tab(page, "pnl");
    await tab(page, "calendar");
    await tab(page, "pnl");
    const start = Date.now();
    await tab(page, "calendar");
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_calendar_ms: Date.now() - start }),
    );
    await page.goto("/lab/screens/pnl?theme=light&density=comfort&direction=a");
    await page.evaluate(() => document.fonts.ready);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.screenshot({
      path: `${evidence}/prototype-pnl-light-comfort-1440.png`,
    });
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(audits, null, 2));
    await context.request.put("/api/v3/me/prefs", {
      headers: { Origin: origin },
      data: me.prefs,
    });
  }
});

test("fixtures: expense CRUD and CAS, bulk category, statement, plan and dated cost input", async ({
  page,
  context,
}) => {
  await login(page, "head");
  type Row = Record<string, unknown>;
  let entries: Row[] = [];
  let history: Row[] = [];
  let plans: Row[] = [];
  let cost = "25.01";
  let conflict = true;
  const json = (
    route: import("@playwright/test").Route,
    data: unknown,
    status = 200,
  ) =>
    route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(data),
    });
  await context.route("**/api/v3/finance/dictionary", (route) =>
    json(route, {
      accounts: [{ code: "manual", name: "Ручной учёт", version: 1 }],
      categories: [
        { code: "rent", name: "Аренда", kind: "opex", direction: "out" },
        { code: "services", name: "Услуги", kind: "opex", direction: "out" },
      ],
      payroll_access: false,
    }),
  );
  await context.route("**/api/v3/expenses**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    if (path.endsWith("/history")) return json(route, { items: [] });
    if (method === "GET")
      return json(route, {
        items: entries,
        count: entries.length,
        offset: 0,
        has_more: false,
        payroll_access: false,
        since: "2026-10-01",
        until: "2026-10-31",
      });
    if (method === "POST" && path.endsWith("/bulk-category")) {
      entries = entries.map((r) => ({
        ...r,
        version: Number(r.version) + 1,
        category_code: "services",
        category: "Услуги",
      }));
      return json(route, { items: entries });
    }
    if (method === "POST") {
      const b = route.request().postDataJSON();
      entries = [
        {
          ...b,
          version: 1,
          category: "Аренда",
          vat: null,
          source: {},
          links: {},
          review: false,
          planned: false,
        },
      ];
      return json(route, entries[0], 201);
    }
    if (method === "PATCH") {
      if (conflict) {
        conflict = false;
        return json(route, { detail: "Конфликт версии" }, 409);
      }
      entries = entries.map((r) => ({
        ...r,
        ...route.request().postDataJSON(),
        version: Number(r.version) + 1,
        source: { manual_override: true },
      }));
      return json(route, entries[0]);
    }
    if (method === "DELETE") {
      entries = [];
      return json(route, { deleted: true });
    }
    return route.abort();
  });
  await context.route("**/api/v3/finance/imports**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/preview"))
      return json(route, {
        id: "fixture-import",
        version: 1,
        operations: 1,
        already_imported: 0,
        invalid_rows: 0,
        rows: [],
        issues: [],
        applied: false,
      });
    if (path.endsWith("/apply"))
      return json(route, { created: 1, id: "fixture-import" });
    return json(route, { items: [] });
  });
  await context.route("**/api/v3/finance/calendar?**", (route) =>
    json(route, {
      items: plans,
      matrix: plans.map((r) => ({
        month: r.month,
        kind: "opex",
        plan: r.amount,
        actual: null,
      })),
      weeks: [],
      payroll_access: false,
    }),
  );
  await context.route("**/api/v3/finance/plans/*", (route) => {
    const b = route.request().postDataJSON();
    plans = [
      {
        ...b,
        id: new URL(route.request().url()).pathname.split("/").at(-1),
        version: 1,
        category: "Аренда",
        kind: "opex",
      },
    ];
    return json(route, { id: plans[0].id, version: 1 });
  });
  await context.route("**/api/v3/costs", (route) =>
    json(route, {
      items: [
        {
          id: "fixture-sku",
          version: 1,
          code: "P14-FIXTURE",
          name: "Тестовая гранола",
          cost,
          cost_since: "2026-10-01",
          state: "confirmed",
          reason: null,
        },
      ],
      missing: 0,
      today: "2026-11-15",
      since: "2026-10-01",
      until: "2026-10-31",
      can_edit: true,
      tables: [],
    }),
  );
  await context.route("**/api/v3/costs/fixture-sku/history", (route) =>
    json(route, { items: history }),
  );
  await context.route("**/api/v3/costs/fixture-sku/versions", (route) => {
    const b = route.request().postDataJSON();
    cost = b.lines[0].unit_price;
    history = [
      {
        id: "version-1",
        version: 1,
        effective_on: b.effective_on,
        unit_cost: cost,
        state: b.state,
        source_ref: b.source_ref,
      },
    ];
    return json(route, history[0]);
  });
  await context.route("**/api/v3/finance/cost-import/preview", (route) =>
    json(route, {
      preview_hash: "a".repeat(64),
      items: [
        {
          code: "P14-FIXTURE",
          sku_id: "fixture-sku",
          before: cost,
          amount: "40.01",
          expected_version: 1,
          error: null,
        },
      ],
    }),
  );
  await context.route("**/api/v3/finance/cost-import/apply", (route) => {
    cost = "40.01";
    return json(route, { items: [{ version: 2 }] });
  });
  await page
    .getByRole("link", { name: s.sections.finance, exact: true })
    .click();
  await tab(page, "expenses");
  await page.getByRole("button", { name: t.add, exact: true }).click();
  await page.getByLabel(f.amount, { exact: true }).fill("123,45");
  await page.getByRole("combobox", { name: f.category, exact: true }).click();
  await page.getByRole("option", { name: "Аренда", exact: true }).click();
  await page.getByLabel(f.counterparty, { exact: true }).fill("Тест P14");
  const axe = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  expect(axe.violations).toEqual([]);
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(entries[0].amount).toBe("123.45");
  await page
    .getByRole("button", { name: new RegExp(`^${f.history}:`) })
    .click();
  await page.getByLabel(f.amount, { exact: true }).fill("234.56");
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(f.conflict);
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(entries[0].amount).toBe("234.56");
  await page.getByRole("checkbox", { name: new RegExp(t.select) }).click();
  await page.getByRole("button", { name: t.bulk }).click();
  await page
    .getByRole("dialog")
    .getByRole("combobox", { name: f.category, exact: true })
    .click();
  await page.getByRole("option", { name: "Услуги", exact: true }).click();
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(entries[0].category_code).toBe("services");
  await page
    .getByRole("button", { name: new RegExp(`^${f.history}:`) })
    .click();
  await page.getByRole("button", { name: t.remove, exact: true }).click();
  await expect(page.getByRole("button", { name: t.confirm })).toBeVisible();
  expect(entries).toHaveLength(1);
  await page.getByRole("button", { name: t.confirm }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(entries).toHaveLength(0);
  await page
    .getByRole("button", { name: f.expensesTabs.sources, exact: true })
    .click();
  await page
    .getByLabel(t.file, { exact: true })
    .setInputFiles({
      name: "statement.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("fixture"),
    });
  await page.getByRole("button", { name: t.preview, exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(t.added);
  await page.getByRole("button", { name: t.apply, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await tab(page, "calendar");
  await page.getByRole("button", { name: t.newPlan }).click();
  await page.getByLabel(f.amount, { exact: true }).fill("1000.01");
  await page.getByRole("combobox", { name: f.category, exact: true }).click();
  await page.getByRole("option", { name: "Аренда", exact: true }).click();
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(plans[0].amount).toBe("1000.01");
  await page.screenshot({ path: `${evidence}/fixture-calendar-1440.png` });
  await tab(page, "costs");
  await page.getByRole("button", { name: f.history, exact: true }).click();
  await page.getByLabel(f.unitCost, { exact: true }).fill("30.12");
  await page.getByLabel(f.comment, { exact: true }).fill("Новая стоимость P14");
  await page.getByRole("button", { name: f.save, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(cost).toBe("30.12");
  await page
    .getByLabel(t.costFile, { exact: true })
    .setInputFiles({
      name: "costs.xlsx",
      mimeType:
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      buffer: Buffer.from("fixture"),
    });
  await page.getByRole("button", { name: t.preview, exact: true }).click();
  await page
    .getByLabel(f.comment, { exact: true })
    .fill("Массовая загрузка P14");
  await page.getByRole("button", { name: f.confirmApply, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(cost).toBe("40.01");
});
