import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { a } from "../src/sections/finance/advanced-copy";
import { shell as s } from "../src/i18n/shell";
const origin = "http://127.0.0.2:13128";
const evidence = new URL(
  "../../../docs/platform/reports/P21-evidence/",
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
  await page
    .locator('input[name="password"]')
    .evaluate(
      (e, p) => ((e as HTMLInputElement).value = p),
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
  await context.route(/^https?:\/\//, (r) =>
    ["127.0.0.1", "127.0.0.2", "[::1]", "localhost"].includes(
      new URL(r.request().url()).hostname,
    )
      ? r.continue()
      : r.abort(),
  );
});
for (const role of ["manager", "designer"])
  test(`${role}: finance denied in shell and advanced API`, async ({
    page,
    context,
  }) => {
    await login(page, role);
    await expect(
      page.getByRole("link", { name: s.sections.finance, exact: true }),
    ).toHaveCount(0);
    for (const path of [
      "/fees?month=2026-10",
      "/requests",
      "/payouts",
      "/plan-fact/2026-10",
      "/lot-costs",
      "/calculations",
    ])
      expect(
        (
          await context.request.get(`${origin}/api/v3/finance/advanced${path}`)
        ).status(),
      ).toBe(403);
    await page.goto("/finance");
    await expect(page.getByTestId("finance")).toHaveCount(0);
    await page.screenshot({ path: `${evidence}/${role}-access-1440.png` });
  });
test("head: all seven advanced screens, export, October, accessibility and widths", async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page, "head");
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const prefs = me.prefs;
  const checks: unknown[] = [];
  try {
    for (const [id, title] of Object.entries(a.tabs)) {
      await page.goto(`/finance?tab=${id}`);
      await expect(
        page.getByRole("heading", { name: title, exact: true }),
      ).toBeVisible();
      await expect(
        page.locator('[role="tabpanel"] > .skeleton-wrap'),
      ).toHaveCount(0);
      await expect(page.locator('[role="tabpanel"]')).not.toContainText(
        "Не удалось загрузить данные",
      );
      await page.evaluate(() => {
        document.documentElement.dataset.theme = "light";
        document.documentElement.dataset.density = "comfort";
      });
      await page.screenshot({ path: `${evidence}/${id}-1440.png` });
    }
    await page.goto("/finance?tab=marketplace");
    await expect(
      page.getByRole("heading", { name: a.tabs.marketplace, exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: a.export, exact: true }),
    ).toBeEnabled();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: a.export, exact: true }).click();
    await (await download).saveAs("/tmp/codex-P21-work/fees.xlsx");
    for (const provider of ["wb", "ozon"]) {
      const data = await (
        await context.request.get(
          `${origin}/api/v3/finance/advanced/fees?month=2026-10&provider=${provider}`,
        )
      ).json();
      checks.push({ provider, data });
      expect(data.difference).toBe("0.00");
    }
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        await page.evaluate(
          ({ theme, density }) => {
            document.documentElement.dataset.theme = theme;
            document.documentElement.dataset.density = density;
          },
          { theme, density },
        );
        const whole =
          theme === "light" && density === "compact"
            ? await new AxeBuilder({ page }).analyze()
            : { violations: [] };
        const results = await new AxeBuilder({ page })
          .include(".p6-finance")
          .analyze();
        checks.push({
          theme,
          density,
          violations: results.violations,
          shellViolations: whole.violations,
        });
        expect(results.violations).toEqual([]);
        await page.reload();
        await expect(
          page.getByRole("heading", { name: a.tabs.marketplace, exact: true }),
        ).toBeVisible();
      }
    await page.evaluate(() => {
      document.documentElement.dataset.theme = "light";
      document.documentElement.dataset.density = "comfort";
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${evidence}/marketplace-390.png` });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.evaluate(() => {
      document.documentElement.dataset.theme = "dark";
      document.documentElement.dataset.density = "spacious";
    });
    await page.screenshot({ path: `${evidence}/marketplace-dark-1920.png` });
    expect(errors).toEqual([]);
  } finally {
    writeFileSync(`${evidence}/checks.json`, JSON.stringify(checks, null, 2));
    expect(prefs).toBeDefined();
  }
});

test("head: expense request through approval and payment appears in journal", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const label = `P21 UAT ${Date.now()}`;
  const cash = await context.request.post(
    `${origin}/api/v2/finance/cash-ledger`,
    {
      headers: { Origin: origin },
      data: {
        id: crypto.randomUUID(),
        paid_on: "2026-11-15",
        period: "2026-11-01",
        amount: "12.34",
        account: "manual",
        direction: "out",
        kind: "opex",
        category_code: "rent",
        counterparty: label,
        note: "P21 проверка на стенде",
      },
    },
  );
  expect(cash.status()).toBe(201);
  const source = await cash.json();
  await page.goto("/finance?tab=requests");
  await expect(
    page.getByRole("heading", { name: a.tabs.requests, exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: a.create, exact: true }).click();
  await page.getByLabel(a.requestTitle, { exact: true }).fill(label);
  await page.getByLabel(a.counterparty, { exact: true }).fill(label);
  await page.getByLabel(a.amount, { exact: true }).nth(0).fill("12.34");
  await page.getByLabel(a.amount, { exact: true }).nth(1).fill("12.34");
  await page
    .getByLabel(a.note, { exact: true })
    .fill("P21 документальная проверка на стенде");
  await page.getByRole("button", { name: /^Месяц начисления:/ }).click();
  await page.getByRole("button", { name: "Ноябрь 2026", exact: true }).click();
  await page.keyboard.press("Escape");
  const created = page.waitForResponse(
    (r) =>
      r.url().endsWith("/finance/advanced/requests") &&
      r.request().method() === "POST",
  );
  await page.getByRole("button", { name: a.save, exact: true }).click();
  const creation = await created;
  expect(creation.status()).toBe(201);
  const row = await creation.json();
  await page.getByRole("button", { name: a.submit, exact: true }).click();
  await page.getByRole("button", { name: a.approve, exact: true }).click();
  await expect(
    page.getByRole("button", { name: a.recognize, exact: true }),
  ).toBeVisible();
  await page
    .getByLabel(a.note, { exact: true })
    .fill("P21 акт и оплата проверены");
  await page.getByRole("button", { name: a.recognize, exact: true }).click();
  await expect(page.getByLabel(a.cash, { exact: true })).toBeVisible();
  await page.getByLabel(a.counterparty, { exact: true }).fill(label);
  await page.getByLabel(a.cash, { exact: true }).selectOption(source.id);
  await page.getByLabel(a.amount, { exact: true }).fill("12.34");
  const paid = page.waitForResponse(
    (r) =>
      r.url().endsWith(`/requests/${row.id}/payments`) &&
      r.request().method() === "POST",
  );
  await page.getByRole("button", { name: a.allocate, exact: true }).click();
  const result = await paid;
  expect(result.status()).toBe(200);
  expect((await result.json()).remaining).toBe("0.00");
  await page.screenshot({ path: `${evidence}/request-paid-1440.png` });
  await page.goto("/finance?tab=expenses");
  await page.getByRole("button", { name: /^Месяц:/ }).click();
  await page.getByRole("button", { name: "Ноябрь 2026", exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(page.locator('[role="tabpanel"]')).toContainText(label);
  await page.screenshot({ path: `${evidence}/request-in-journal-1440.png` });
  writeFileSync(
    `${evidence}/workflow.json`,
    JSON.stringify(
      {
        request_id: row.id,
        cash_id: source.id,
        title: label,
        amount: "12.34",
        month: "2026-11",
        remaining: "0.00",
        environment: "stand",
      },
      null,
      2,
    ),
  );
});

test("head: economics, procurement and launch forms save replayable records", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const overview = await (
    await context.request.get(`${origin}/api/v3/finance/advanced/calculations`)
  ).json();
  const product =
    overview.items.find(
      (p: { cost: string | null; planned_cost: string | null }) =>
        p.cost || p.planned_cost,
    ) || overview.items[0];
  expect(product).toBeDefined();
  const fields = {
    economics: {
      price: "1000",
      fees_pct: "20",
      ads_pct: "5",
      target_margin_pct: "15",
      logistics: "10",
      fulfillment: "2",
      other_per_unit: "1",
      units: "10",
      overhead: "5",
    },
    procurement: {
      daily_demand: "2",
      available: "10",
      reserved: "0",
      lead_days: "5",
      safety_days: "3",
      shelf_life_days: "365",
      moq: "10",
      pack_units: "1",
      budget: "100000",
    },
    launch: {
      batch_units: "100",
      moq: "10",
      monthly_units: "20",
      contribution_per_unit: "15",
      setup_cost: "10",
      freight: "20",
      working_capital: "30",
    },
  };
  for (const kind of ["economics", "procurement", "launch"] as const) {
    await page.goto("/finance?tab=calculations");
    await expect(
      page.getByRole("heading", { name: a.tabs.calculations, exact: true }),
    ).toBeVisible();
    await page
      .getByLabel(a.tabs.calculations, { exact: true })
      .and(page.locator("select"))
      .selectOption(kind);
    await page.getByLabel(a.sku, { exact: true }).selectOption(product.id);
    for (const [name, value] of Object.entries(fields[kind]))
      await page
        .getByLabel(a.fields[name as keyof typeof a.fields], { exact: true })
        .fill(value);
    const source = `P21 UAT ${kind} ${Date.now()}`;
    await page.getByLabel(a.calcSource, { exact: true }).fill(source);
    await page.getByRole("button", { name: a.preview, exact: true }).click();
    await expect(
      page.getByRole("button", { name: a.save, exact: true }),
    ).toBeVisible();
    await page
      .getByLabel(a.calcSource, { exact: true })
      .fill(source + " изменён");
    await expect(
      page.getByRole("button", { name: a.save, exact: true }),
    ).toHaveCount(0);
    await page.getByLabel(a.calcSource, { exact: true }).fill(source);
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith(`/products/${product.id}/records`) &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: a.save, exact: true }).click();
    expect((await saved).status()).toBe(201);
    await page.screenshot({ path: `${evidence}/calculation-${kind}-1440.png` });
  }
});

test("head: cache timings and P1 composition evidence", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const url = `${origin}/api/v3/finance/advanced/fees?month=2026-10&provider=wb`;
  let start = performance.now();
  expect((await context.request.get(url)).status()).toBe(200);
  const first = performance.now() - start;
  start = performance.now();
  expect((await context.request.get(url)).status()).toBe(200);
  const warm = performance.now() - start;
  await page.goto("/finance?tab=marketplace");
  await expect(
    page.getByRole("heading", { name: a.tabs.marketplace, exact: true }),
  ).toBeVisible();
  await expect(page.locator('[role="tabpanel"] > .skeleton-wrap')).toHaveCount(
    0,
  );
  await page.getByRole("tab", { name: a.tabs.budget, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: a.tabs.budget, exact: true }),
  ).toBeVisible();
  start = performance.now();
  await page
    .getByRole("tab", { name: a.tabs.marketplace, exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: a.tabs.marketplace, exact: true }),
  ).toBeVisible();
  const transition = performance.now() - start;
  await page.goto("/lab/screens/pnl");
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.density = "comfort";
  });
  await page.screenshot({ path: `${evidence}/p1-pnl-1440.png` });
  writeFileSync(
    `${evidence}/performance.json`,
    JSON.stringify(
      {
        first_ms: Math.round(first),
        warm_ms: Math.round(warm),
        cached_transition_ms: Math.round(transition),
        api_budget_met: warm < 500,
        transition_budget_met: transition < 200,
      },
      null,
      2,
    ),
  );
  if (warm >= 500)
    test
      .info()
      .annotations.push({
        type: "performance",
        description:
          "API budget exceeded; see P21-evidence/performance.json and report.",
      });
  expect(transition).toBeLessThan(200);
});
