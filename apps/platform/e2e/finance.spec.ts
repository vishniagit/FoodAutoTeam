import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { f } from "../src/sections/finance/copy";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = "http://127.0.0.1:13118";
const evidence = new URL(
  "../../../docs/platform/reports/P6-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((v) => v.includes("="))
    .map((v) => {
      const i = v.indexOf("=");
      return [v.slice(0, i), v.slice(i + 1)];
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
  expect((await response).status()).toBe(200);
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
async function finance(page: Page) {
  await page
    .getByRole("link", { name: s.sections.finance, exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: f.report, exact: true }),
  ).toBeVisible();
  await expect(page.locator(".p6-finance .chart svg")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}
async function tab(page: Page, id: keyof typeof f.tabs) {
  await page.getByRole("tab", { name: f.tabs[id], exact: true }).click();
  await expect(page.locator('[role="tabpanel"] .skeleton-wrap')).toHaveCount(0);
  await expect(page.locator('[role="tabpanel"]')).not.toContainText(f.failed);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (r) =>
    new URL(r.request().url()).hostname === "127.0.0.1"
      ? r.continue()
      : r.abort(),
  );
});
for (const role of ["manager", "designer"])
  test(`${role}: screen and API obey current finance and payroll rights`, async ({
    page,
    context,
  }) => {
    await login(page, role);
    const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
    const allowed = me.permissions.includes("finance.read");
    await expect(
      page.getByRole("link", { name: s.sections.finance, exact: true }),
    ).toHaveCount(allowed ? 1 : 0);
    const response = await context.request.get(
      `${origin}/api/v3/pnl?months=2026-10`,
    );
    expect(response.status()).toBe(allowed ? 200 : 403);
    await page.goto("/finance");
    if (allowed) {
      await expect(
        page.getByRole("heading", { name: f.report, exact: true }),
      ).toBeVisible();
      const data = await response.json();
      for (const row of data.months[0].rows)
        await expect(page.locator("main")).toContainText(row.label);
    } else {
      await expect(page.getByTestId("finance")).toHaveCount(0);
      await expect(page.locator("main")).toContainText(s.forbidden);
    }
    await page.screenshot({
      path: `${evidence}/${role}-access-1440.png`,
      fullPage: false,
    });
  });
test("head: live seven screens, exact October totals, sources and an unconfirmed 98-SKU checklist", async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  let tableId = "";
  try {
    await prefs(context, {
      ...original,
      theme: "light",
      density: "comfort",
      open_tabs: [],
    });
    await page.reload();
    await finance(page);
    await expect(
      page.locator('[data-total="2026-10:net_revenue"]'),
    ).toContainText(/9\s?505\s?855,01/);
    await expect(
      page.locator('[data-total="2026-10:before_tax"]'),
    ).toContainText(/1\s?143\s?283,67/);
    await expect(
      page.locator('[data-total="2026-10:before_tax"]'),
    ).toContainText(f.preliminary);
    await page.screenshot({
      path: `${evidence}/live-pnl-light-comfort-1440.png`,
      fullPage: false,
    });
    await page
      .getByRole("combobox", { name: f.comparison, exact: true })
      .click();
    await page.getByRole("option", { name: f.months[2], exact: true }).click();
    await expect(page.locator('input[type="month"]')).toHaveCount(3);
    await expect(
      page.getByRole("heading", { name: f.report, exact: true }),
    ).toBeVisible();
    await page
      .getByRole("combobox", { name: f.comparison, exact: true })
      .click();
    await page.getByRole("option", { name: f.months[1], exact: true }).click();
    await tab(page, "close");
    await expect(page.locator(".p6-checklist > li")).toHaveCount(9);
    await expect(
      page.getByRole("button", { name: f.close, exact: true }),
    ).toBeDisabled();
    await page.screenshot({
      path: `${evidence}/closing-1440.png`,
      fullPage: false,
    });
    for (const id of [
      "expenses",
      "structure",
      "unit",
      "payouts",
      "costs",
    ] as const) {
      await tab(page, id);
      await page.screenshot({
        path: `${evidence}/${id}-1440.png`,
        fullPage: false,
      });
    }
    await expect(page.getByText(f.tableMissing, { exact: true })).toBeVisible();
    const content = readFileSync(
      "/home/vishnia/Foodautoteam-wt/fixtures/PnL_SlimTeam_cheklist 3.xlsx",
    );
    const preview = await context.request.post(
      `${origin}/api/v3/tables/import?filename=checklist.xlsx&sheet=${encodeURIComponent("Себестоимость SKU")}`,
      {
        headers: { Origin: origin, "Content-Type": "application/octet-stream" },
        data: content,
      },
    );
    expect(preview.status()).toBe(200);
    const parsed = await preview.json();
    expect(parsed.row_count).toBe(98);
    const imported = await context.request.post(
      `${origin}/api/v3/tables/import/apply`,
      {
        headers: { Origin: origin },
        data: {
          preview: parsed.preview,
          preview_hash: parsed.preview_hash,
          name: "P6 · проверка исходного чек-листа",
        },
      },
    );
    expect(imported.status()).toBe(201);
    tableId = (await imported.json()).id;
    await page.getByRole("button", { name: f.refresh, exact: true }).click();
    await page.getByRole("combobox", { name: f.table, exact: true }).click();
    await page
      .getByRole("option", {
        name: "P6 · проверка исходного чек-листа",
        exact: true,
      })
      .click();
    for (const role of [
      "sku",
      "purchase",
      "delivery",
      "packaging",
      "confirmed",
    ] as const) {
      await page
        .getByRole("combobox", { name: f.roles[role], exact: true })
        .click();
      const column = parsed.preview.columns.find(
        (c: { key: string }) => c.key === role,
      );
      await page
        .getByRole("option", { name: column.title, exact: true })
        .click();
    }
    await page.getByRole("button", { name: f.bind, exact: true }).click();
    await expect(
      page.getByRole("button", { name: f.previewCosts, exact: true }),
    ).toBeEnabled();
    await page.getByLabel(f.effective, { exact: true }).fill("2026-10-01");
    await page
      .getByRole("button", { name: f.previewCosts, exact: true })
      .click();
    await expect(
      page.getByRole("table", { name: f.proposals, exact: true }),
    ).toBeVisible();
    await expect(
      page
        .getByRole("table", { name: f.proposals, exact: true })
        .locator("tbody tr"),
    ).toHaveCount(98);
    await expect(
      page.getByRole("button", { name: `${f.applyCosts} · 0`, exact: true }),
    ).toBeDisabled();
    await page.screenshot({
      path: `${evidence}/cost-table-preview-1440.png`,
      fullPage: false,
    });
    await tab(page, "expenses");
    await page
      .getByRole("button", { name: f.expensesTabs.rules, exact: true })
      .click();
    await expect(page.getByText(f.ruleAccess, { exact: true })).toBeVisible();
    await page
      .getByRole("button", { name: f.expensesTabs.sources, exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: f.sheets, exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: `${evidence}/sources-1440.png`,
      fullPage: false,
    });
    expect(errors).toEqual([]);
  } finally {
    if (tableId) {
      const current = await (
        await context.request.get(`${origin}/api/v3/tables/${tableId}`)
      ).json();
      expect(
        (
          await context.request.delete(`${origin}/api/v3/tables/${tableId}`, {
            headers: { Origin: origin },
            data: { version: current.version },
          })
        ).status(),
      ).toBe(200);
    }
    await prefs(context, original);
  }
});
test("head: manual cell requires comment, preserves exact amount and exposes history; restore original decision", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const initial = await (
    await context.request.get(`${origin}/api/v3/pnl?months=2026-10&fresh=true`)
  ).json();
  const row = initial.months[0].rows.find(
    (r: { code: string }) => r.code === "interest",
  );
  let changed = false;
  try {
    await finance(page);
    await page
      .getByRole("button", {
        name: new RegExp(`^${f.edit}: ${row.label} · октябрь`),
      })
      .click();
    const editor = page.getByRole("form", { name: f.manual, exact: true });
    await editor.getByLabel(f.comment, { exact: true }).fill("");
    await expect(
      editor.getByRole("button", { name: f.save, exact: true }),
    ).toBeDisabled();
    await editor.getByLabel(f.amount, { exact: true }).fill("12,34");
    await editor
      .getByLabel(f.comment, { exact: true })
      .fill("P6: проверка ручного ввода на копии базы");
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith("/manual/interest") && r.request().method() === "PUT",
    );
    await editor.getByRole("button", { name: f.save, exact: true }).click();
    const response = await saved;
    expect(response.status()).toBe(200);
    changed = true;
    expect(
      (await response.json()).rows.find(
        (r: { code: string }) => r.code === "interest",
      ).amount,
    ).toBe("12.34");
    await expect(editor).toHaveCount(0);
    await page.getByRole("button", { name: row.label, exact: true }).click();
    await expect(page.getByRole("dialog")).toContainText(
      "P6: проверка ручного ввода",
    );
    await page.screenshot({
      path: `${evidence}/manual-history-1440.png`,
      fullPage: false,
    });
  } finally {
    if (changed) {
      const current = (
        await (
          await context.request.get(
            `${origin}/api/v3/pnl?months=2026-10&fresh=true`,
          )
        ).json()
      ).months[0];
      const restored = await context.request.put(
        `${origin}/api/v3/pnl/2026-10/manual/interest`,
        {
          headers: { Origin: origin },
          data: {
            ...row.manual,
            version: current.version,
            source_hash: current.source_hash,
            code: "interest",
          },
        },
      );
      expect(restored.status()).toBe(200);
      expect(
        (await restored.json()).rows.find(
          (r: { code: string }) => r.code === "interest",
        ).amount,
      ).toBe(row.amount);
    }
  }
});
test("axe: light/dark × three densities × seven tabs, responsive widths, P1 pairs and cached navigation", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const checks: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, { ...original, theme, density, open_tabs: [] });
        await page.reload();
        await finance(page);
        for (const id of Object.keys(f.tabs) as (keyof typeof f.tabs)[]) {
          await tab(page, id);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({
            theme,
            density,
            tab: id,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
        await tab(page, "pnl");
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}/live-pnl-${theme}-${density}-1440.png`,
            fullPage: false,
          });
      }
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      for (const id of ["pnl", "unit", "costs"] as const) {
        await tab(page, id);
        await page.screenshot({
          path: `${evidence}/live-${id}-dark-spacious-${width}.png`,
          fullPage: false,
        });
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await tab(page, "pnl");
    await page
      .getByRole("link", { name: s.sections.settings, exact: true })
      .click();
    const elapsed = await page.evaluate(async () => {
      const start = performance.now();
      return new Promise<number>((resolve) => {
        const observer = new MutationObserver(() => {
          if (document.querySelector('[data-total="2026-10:before_tax"]')) {
            observer.disconnect();
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.getElementById("content")!, {
          subtree: true,
          childList: true,
        });
        (
          document.querySelector('a[href="/finance"]') as HTMLAnchorElement
        ).click();
      });
    });
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
    for (const [theme, density, width] of [
      ["light", "comfort", 1440],
      ["dark", "spacious", 1920],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(
        `/lab/screens/pnl?theme=${theme}&density=${density}&direction=a`,
      );
      await expect(
        page.getByRole("heading", { name: f.report, exact: true }),
      ).toBeVisible();
      await page.screenshot({
        path: `${evidence}/prototype-pnl-${theme}-${density}-${width}.png`,
        fullPage: false,
      });
    }
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(checks, null, 2));
    await prefs(context, original);
  }
});
