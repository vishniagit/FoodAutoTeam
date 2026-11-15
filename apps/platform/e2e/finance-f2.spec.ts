import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { f } from "../src/sections/finance/copy";
import { a } from "../src/sections/finance/advanced-copy";
import { f2 } from "../src/sections/finance/f2Copy";
const evidence = new URL(
  "../../../docs/platform/reports/F2-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const i = l.indexOf("=");
      return [l.slice(0, i), l.slice(i + 1)];
    }),
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page
    .locator('input[name="password"]')
    .evaluate(
      (el, p) => ((el as HTMLInputElement).value = p),
      accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
    );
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
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "127.0.0.2", "localhost"].includes(
      new URL(route.request().url()).hostname,
    )
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["manager", "designer"])
  test(`${role}: финансовые операции недоступны`, async ({ page, context }) => {
    await login(page, role);
    for (const path of [
      "/api/v3/finance/advanced/supplier-aging",
      "/api/v3/finance/advanced/plan-fact/2026-10?mode=quarter",
      "/api/v3/finance/payouts",
    ])
      expect((await context.request.get(path)).status()).toBe(403);
    expect(
      (
        await context.request.post("/api/v3/pnl/2026-10/reopen", {
          data: {
            version: 1,
            source_hash: "a".repeat(64),
            reason: "Проверка прав",
          },
        })
      ).status(),
    ).toBe(403);
    await page.goto("/finance?months=2026-10");
    await expect(page.getByTestId("finance")).toHaveCount(0);
  });
test("head: финансовые экраны, контекст, направления и доступность", async ({
  page,
}) => {
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  await login(page, "head");
  const axes: Record<string, unknown> = {};
  for (const tab of [
    "pnl",
    "expenses",
    "calendar",
    "reconciliation",
    "unit",
    "lots",
    "budget",
    "supplier",
    "marketplace",
    "close",
  ]) {
    await page.goto(`/finance?tab=${tab}&months=2026-10`);
    await expect(page.getByTestId("finance")).toBeVisible();
    await expect(page.locator(`#finance-tab-${tab}`)).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await expect(page.locator("#finance-panel")).not.toContainText("Загрузка…");
    await page.waitForTimeout(1200);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await page.screenshot({ path: `${evidence}/${tab}-1440-light.png` });
    if (tab === "calendar")
      await expect(page.getByText(f2.cashflow, { exact: true })).toBeVisible();
    if (tab === "reconciliation") {
      const detail = page
        .locator("details")
        .filter({ has: page.locator("summary", { hasText: a.receipt }) })
        .first();
      if (await detail.count()) {
        await detail.locator("summary").click();
        await expect(
          detail.getByLabel(a.decision, { exact: true }),
        ).toHaveValue("mismatch");
      }
    }
    if (["pnl", "calendar", "lots", "budget"].includes(tab)) {
      for (const theme of ["light", "dark"])
        for (const density of ["compact", "comfort", "spacious"]) {
          await page.evaluate(
            ({ theme, density }) => {
              document.documentElement.dataset.theme = theme;
              document.documentElement.dataset.density = density;
            },
            { theme, density },
          );
          await page.waitForTimeout(300); // Let theme/density transitions finish before measuring contrast.
          axes[`${tab}-${theme}-${density}`] = (
            await new AxeBuilder({ page })
              .include('[data-testid="finance"]')
              .analyze()
          ).violations;
        }
      await page.evaluate(() => {
        document.documentElement.dataset.theme = "light";
        document.documentElement.dataset.density = "comfort";
      });
    }
  }
  await page.goto("/finance?tab=expenses&months=2026-10");
  const directions = page.getByRole("combobox", {
    name: f.direction,
    exact: true,
  });
  await directions.first().click();
  await page.getByRole("option", { name: "Поступления", exact: true }).click();
  await expect(directions.first()).toContainText("Поступления");
  await page
    .getByRole("link", { name: s.sections.products, exact: true })
    .click();
  const returnedAt = Date.now();
  await page
    .getByRole("link", { name: s.sections.finance, exact: true })
    .click();
  await expect(page.locator("#finance-tab-expenses")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  writeFileSync(
    evidence + "navigation.json",
    JSON.stringify(
      {
        scenario: "products to cached finance journal",
        elapsed_ms: Date.now() - returnedAt,
      },
      null,
      2,
    ),
  );
  for (const width of [390, 1920]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const tab of ["pnl", "calendar", "lots"]) {
      await page.goto(`/finance?tab=${tab}&months=2026-10`);
      await expect(page.getByTestId("finance")).toBeVisible();
      await page.waitForTimeout(500);
      await page.screenshot({ path: `${evidence}/${tab}-${width}-light.png` });
      if (width === 1920 && tab === "pnl") {
        await page.evaluate(() => {
          document.documentElement.dataset.theme = "dark";
          document.documentElement.dataset.density = "spacious";
        });
        await page.screenshot({
          path: `${evidence}/pnl-1920-dark-spacious.png`,
        });
        await page.evaluate(() => {
          document.documentElement.dataset.theme = "light";
          document.documentElement.dataset.density = "comfort";
        });
      }
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      );
      expect(overflow).toBe(false);
    }
  }
  writeFileSync(evidence + "axe.json", JSON.stringify(axes, null, 2));
  expect(failures).toEqual([]);
  for (const violations of Object.values(axes)) expect(violations).toEqual([]);
});

test("head: сопоставление поступления на стенде с откатом проверочной транзакции", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const mode = await context.request.get("/api/__f2-validation");
  test.skip(
    !mode.ok() || (await mode.json()).payout_match !== "rollback",
    "Для сценария записи нужен изолированный API с rollback",
  );
  const before = await (
    await context.request.get("/api/v3/finance/advanced/payouts")
  ).json();
  const row = before.items.find(
    (r: { state: string; suggestions: unknown[] }) =>
      !["matched", "accepted"].includes(r.state) && r.suggestions.length > 0,
  );
  expect(row, "На стенде должно быть поступление для сверки").toBeTruthy();
  await page.goto("/finance?tab=reconciliation&months=2026-10");
  const card = page.locator(`[data-period="${row.key}"]`);
  const response = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/match"),
  );
  await card
    .getByRole("button", { name: f2.match, exact: true })
    .first()
    .click();
  const result = await response;
  expect(result.status()).toBe(200);
  const body = await result.json();
  expect(body.external_writes).toBe(0);
  expect(["matched", "mismatch", "partial"]).toContain(body.state);
  const after = await (
    await context.request.get("/api/v3/finance/advanced/payouts")
  ).json();
  expect(
    after.items.find((r: { key: string }) => r.key === row.key).received,
  ).toBe(row.received);
  writeFileSync(
    evidence + "match-scenario.json",
    JSON.stringify(
      {
        validation: "stand, outer transaction rollback",
        period: row.key,
        response: body,
        bank_data_preserved: true,
      },
      null,
      2,
    ),
  );
});
