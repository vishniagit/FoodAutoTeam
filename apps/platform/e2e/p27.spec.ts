import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { p27 as t } from "../src/i18n/p27";
import { p12 } from "../src/i18n/p12";
import { t as telegram } from "../src/sections/settings/p18-copy";

const origin = "http://127.0.0.1:13140";
const work = "/tmp/codex-P27-work";
const evidence = resolve("../../docs/platform/reports/P27-evidence");
mkdirSync(evidence, { recursive: true });
let fixture: { sku_id: string; supplier_id: string; accounts: Record<string, { login: string; password: string }> };
test.beforeAll(async () => {
  await expect.poll(() => existsSync(`${work}/fixture.json`), { timeout: 30_000 }).toBe(true);
  fixture = JSON.parse(readFileSync(`${work}/fixture.json`, "utf8"));
});
async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer",
) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    { headers: { Origin: origin }, data: fixture.accounts[role] },
  );
  expect(response.status()).toBe(200);
}
async function stable(page: Page) {
  await expect(page.locator("main h1")).toBeVisible();
  await expect(page.locator("main .skeleton")).toHaveCount(0);
}
async function settings(page: Page) {
  await page.goto("/settings/onec");
  await expect(
    page.getByRole("heading", { name: t.title, exact: true }),
  ).toBeVisible();
  await stable(page);
}
async function prefs(
  context: BrowserContext,
  theme: "light" | "dark",
  density: "comfort" | "compact" | "spacious",
) {
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const response = await context.request.put(`${origin}/api/v3/me/prefs`, {
    headers: { Origin: origin },
    data: { ...me.prefs, theme, density },
  });
  expect(response.status()).toBe(200);
}
function push(key: string) {
  // The key is passed to curl through stdin, never argv, disk, traces or output.
  const body = JSON.stringify({
    as_of: new Date().toISOString().slice(0, 10),
    rows: [
      { warehouse: "Проверка P27", code: "P27-ACCEPTANCE", quantity: 12 },
      {
        warehouse: "Проверка P27",
        code: "P27-UNMATCHED",
        name: "Несопоставленный артикул",
        quantity: 7,
      },
    ],
  });
  const result = execFileSync(
    "curl",
    ["--silent", "--show-error", "--config", "-"],
    {
      encoding: "utf8",
      input: `url = "http://127.0.0.1:13141/api/integrations/onec/stock"\nrequest = "POST"\nheader = "Content-Type: application/json"\nheader = "X-Integration-Key: ${key}"\ndata = ${JSON.stringify(body)}\nwrite-out = "\\n%{http_code}"\n`,
    },
  );
  const at = result.lastIndexOf("\n");
  return {
    status: Number(result.slice(at + 1)),
    data: JSON.parse(result.slice(0, at)),
  };
}
test.beforeEach(async ({ context }) => {
  rmSync(`${work}/clock-hours`, { force: true });
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return url.hostname !== "127.0.0.1" || url.pathname === "/api/v3/events"
      ? route.abort()
      : route.continue();
  });
});
test.afterEach(async ({ context }) => {
  rmSync(`${work}/clock-hours`, { force: true });
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});

test("head: key → local curl → plan deduction → staleness → revoke", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const parameters = await context.request.post(
    `${origin}/api/v3/supply/procurement/parameters/batch`,
    {
      headers: { Origin: origin },
      data: {
        items: [
          {
            sku_id: fixture.sku_id,
            version: 0,
            supplier_id: fixture.supplier_id,
            unit_price: "10",
            production_days: 10,
            delivery_days: 4,
            moq: 1,
            pack_units: 1,
            shelf_life_days: 180,
            safety_days: 7,
            source_ref: "Фикстура P27",
            effective_on: new Date().toISOString().slice(0, 10),
          },
        ],
      },
    },
  );
  expect(parameters.status()).toBe(200);
  const before = (
    await (
      await context.request.get(`${origin}/api/v3/supply/replenishment`)
    ).json()
  ).data.items.find((r: { id: string }) => r.id === fixture.sku_id);
  const firstScreenStarted = performance.now();
  await settings(page);
  const firstScreenMs = performance.now() - firstScreenStarted;
  const issued = page.waitForResponse(
    (response) =>
      response.url().endsWith("/v3/settings/onec-stock/key") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: t.issue, exact: true }).click();
  const key = (await (await issued).json()).key as string;
  await expect(page.locator('[data-private="integration-key"]')).toBeVisible();
  await page.getByRole("button", { name: t.copy, exact: true }).click();
  await expect(page.getByText(t.copied, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: t.close, exact: true }).click();
  expect(push(key).status).toBe(200);
  await page.getByRole("button", { name: t.refresh, exact: true }).click();
  await expect(
    page.getByText(t.sources.integration, { exact: true }).first(),
  ).toBeVisible();
  const status = await (
    await context.request.get(`${origin}/api/v3/settings/onec-stock`)
  ).json();
  expect([status.rows, status.matched, status.unmatched]).toEqual([2, 1, 1]);
  expect(JSON.stringify(status)).not.toContain(key);
  await page.screenshot({ path: `${evidence}/onec-1440-light.png` });
  await page.goto("/supply?tab=warehouse");
  await expect(
    page.getByRole("button", { name: t.match, exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.match, exact: true }).click();
  await expect(page.getByRole("link", { name: t.taskLink })).toBeVisible();
  await page.screenshot({ path: `${evidence}/warehouse-1440-light.png` });
  const after = (
    await (
      await context.request.get(`${origin}/api/v3/supply/replenishment`)
    ).json()
  ).data.items.find((r: { id: string }) => r.id === fixture.sku_id);
  expect(after.pipeline.own.physical).toBe(12);
  expect(after.pipeline.own_used).toBe(12);
  expect(after.quantity).toBe(before.quantity - 12);
  await page.goto("/supply?tab=replenishment");
  await expect(page.getByText(`${t.used}:`, { exact: false })).toBeVisible();
  await page.screenshot({ path: `${evidence}/plan-fresh-1440-light.png` });
  writeFileSync(`${work}/clock-hours`, "72");
  await page.getByRole("button", { name: p12.refresh, exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: t.stalePlan }),
  ).toBeVisible();
  const stale = (
    await (
      await context.request.get(`${origin}/api/v3/supply/replenishment`)
    ).json()
  ).data.items.find((r: { id: string }) => r.id === fixture.sku_id);
  expect(stale.quantity).toBeNull();
  expect(stale.stock_fresh).toBe(false);
  await page.screenshot({ path: `${evidence}/plan-stale-1440-light.png` });
  await page.getByRole("link", { name: t.update, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.title, exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.revoke, exact: true }).click();
  await page.getByRole("button", { name: t.confirm, exact: true }).click();
  await expect(page.getByText(t.noKey, { exact: true })).toBeVisible();
  expect(push(key).status).toBe(401);
  expect(readFileSync(`${work}/api.log`, "utf8")).not.toContain(key);
  writeFileSync(
    `${evidence}/acceptance.json`,
    JSON.stringify(
      {
        local_curl: true,
        issued_key_hidden: true,
        rows: 2,
        matched: 1,
        unmatched: 1,
        before_quantity: before.quantity,
        after_quantity: after.quantity,
        own_used: 12,
        stale_quantity: null,
        revoked_status: 401,
        first_screen_ms: firstScreenMs,
      },
      null,
      2,
    ),
  );
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: settings and warehouse rights`, async ({ page, context }) => {
    await login(context, role);
    await settings(page);
    await expect(
      page.getByRole("button", { name: /Выпустить (новый )?ключ/ }),
    ).toHaveCount(role === "head" ? 1 : 0);
    await expect(
      page.getByRole("button", { name: t.save, exact: true }),
    ).toHaveCount(role === "head" ? 1 : 0);
    if (role !== "head") {
      const denied = await context.request.post(
        `${origin}/api/v3/settings/onec-stock/key`,
        { headers: { Origin: origin } },
      );
      expect(denied.status()).toBe(403);
    }
    await page.goto("/supply?tab=warehouse");
    await expect(
      page.getByRole("tab", { name: t.warehouse, exact: true }),
    ).toHaveAttribute("aria-selected", "true");
    await expect(page.getByLabel(telegram.file, { exact: true })).toHaveCount(
      role === "head" ? 1 : 0,
    );
    await page.goto("/settings/notifications");
    await expect(
      page.getByRole("heading", { name: telegram.telegram, exact: true }),
    ).toHaveCount(role === "head" ? 1 : 0);
  });
}

test("head: freshness CAS form, Telegram presets, preview, pending code revocation", async ({
  page,
  context,
}) => {
  await login(context, "head");
  await settings(page);
  await page.getByLabel(t.warning, { exact: true }).fill("12");
  await page.getByLabel(t.task, { exact: true }).fill("36");
  await page.getByRole("combobox", { name: t.recipient }).click();
  await page.getByRole("option", { name: t.roles.head, exact: true }).click();
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith("/onec-stock/freshness") &&
      response.request().method() === "PUT",
  );
  await page.getByRole("button", { name: t.save, exact: true }).click();
  expect((await saved).status()).toBe(200);
  await page.goto("/settings/notifications");
  await expect(
    page.getByRole("heading", { name: telegram.telegram }),
  ).toBeVisible();
  const reportCard = page.locator("section.p18-card").filter({ has: page.getByRole("heading", { name: telegram.telegram, exact: true }) });
  await page.getByRole("button", { name: telegram.link, exact: true }).click();
  await expect(page.locator('[data-private="telegram-command"]')).toBeVisible();
  await page
    .getByRole("button", { name: t.commandCancel, exact: true })
    .click();
  await expect(page.locator('[data-private="telegram-command"]')).toHaveCount(
    0,
  );
  await page.getByRole("combobox", { name: telegram.preset }).click();
  await page.getByRole("option").first().click();
  await page.getByRole("group", { name: telegram.recipients, exact: true }).getByRole("checkbox").first().check();
  await page.getByLabel(telegram.runTime, { exact: true }).fill("09:30");
  await reportCard.getByRole("combobox", { name: telegram.timezone, exact: true }).click();
  await page.getByRole("option", { name: "Asia/Yekaterinburg", exact: true }).click();
  const enabled = page.getByRole("switch", { name: telegram.sendEnabled, exact: true });
  if (await enabled.getAttribute("aria-checked") === "true") await enabled.click();
  const previewed = page.waitForResponse(response => response.url().endsWith("/telegram/preview"));
  await page
    .getByRole("button", { name: telegram.preview, exact: true })
    .click();
  await expect(page.locator("output.p18-text")).toBeVisible();
  expect((await (await previewed).json()).external_messages_sent).toBe(0);
  const reportSaved = page.waitForResponse(response => response.url().endsWith("/settings/telegram") && response.request().method() === "PUT");
  await reportCard.getByRole("button", { name: telegram.save, exact: true }).click();
  expect((await reportSaved).status()).toBe(200);
  const savedOptions = (await (await context.request.get(`${origin}/api/v3/settings/telegram`)).json()).settings;
  expect(savedOptions.enabled).toBe(false);
  expect(savedOptions.run_time).toBe("09:30");
  expect(savedOptions.timezone).toBe("Asia/Yekaterinburg");
  expect(savedOptions.targets).toHaveLength(1);
  await expect(page.getByText(t.deliveries.unknown, { exact: true })).toBeVisible();
  await expect(page.getByText(t.unknownDelivery, { exact: true })).toBeVisible();
  await page.screenshot({ path: `${evidence}/telegram-1440-light.png` });
});

test("axe themes × densities, responsive screens and cached navigation", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const audits: {
    theme: string;
    density: string;
    route: string;
    violations: number;
  }[] = [];
  for (const theme of ["light", "dark"] as const)
    for (const density of ["comfort", "compact", "spacious"] as const) {
      await prefs(context, theme, density);
      for (const route of [
        "/settings/onec",
        "/supply?tab=warehouse",
        "/supply?tab=replenishment",
        "/settings/notifications",
      ]) {
        await page.goto(route);
        await stable(page);
        const result = await new AxeBuilder({ page }).include("main").analyze();
        audits.push({
          theme,
          density,
          route,
          violations: result.violations.length,
        });
        expect(
          result.violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map((n) => n.target),
          })),
        ).toEqual([]);
      }
    }
  await prefs(context, "light", "comfort");
  for (const width of [1920, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const [name, route] of [
      ["onec", "/settings/onec"],
      ["warehouse", "/supply?tab=warehouse"],
      ["plan", "/supply?tab=replenishment"],
      ["telegram", "/settings/notifications"],
    ]) {
      await page.goto(route);
      await stable(page);
      await page.screenshot({ path: `${evidence}/${name}-${width}-light.png` });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true);
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await settings(page);
  await page
    .getByRole("tab", { name: p12.settingsTabs.integrations, exact: true })
    .click();
  await page.getByRole("tab", { name: t.title, exact: true }).click();
  const elapsed = await page.evaluate(async (label) => {
    const tabs = [
      ...document.querySelectorAll<HTMLButtonElement>('[role="tab"]'),
    ];
    tabs.find((tab) => tab.textContent === label)?.click();
    await new Promise((resolve) => requestAnimationFrame(resolve));
    const start = performance.now();
    tabs.find((tab) => tab.textContent === "1С: остатки склада")?.click();
    await new Promise((resolve) => requestAnimationFrame(resolve));
    return performance.now() - start;
  }, p12.settingsTabs.integrations);
  writeFileSync(
    `${evidence}/accessibility.json`,
    JSON.stringify({ audits, cached_transition_ms: elapsed }, null, 2),
  );
  expect(elapsed).toBeLessThan(200);
});
