import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { f1 as t, moscowToday } from "../src/sections/supply/f1-copy";

const work = "/tmp/codex-F1-work";
const evidence = resolve("../../docs/platform/reports/F1-evidence");
mkdirSync(evidence, { recursive: true });
const fixture = JSON.parse(readFileSync(`${work}/fixture.json`, "utf8"));
test.beforeEach(async ({ context }) => {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return url.hostname === "127.0.0.1" && url.pathname !== "/api/v3/events"
      ? route.continue()
      : route.abort();
  });
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: склад и права, светлая и тёмная темы`, async ({
    page,
    context,
  }) => {
    const login = await context.request.post("/api/auth/local/login", {
      headers: { Origin: "http://127.0.0.1:13154" },
      data: fixture.accounts[role],
    });
    expect(login.status()).toBe(200);
    const initialMe = await (await context.request.get("/api/v3/me")).json();
    await context.request.put("/api/v3/me/prefs", {
      headers: { Origin: "http://127.0.0.1:13154" },
      data: {
        ...initialMe.prefs,
        help_progress: { "shell-v1": "skipped", "supply-v1": "skipped" },
      },
    });
    await page.goto("/supply?tab=warehouse");
    await expect(page.locator(".p12-supply")).toBeVisible();
    await expect(page.locator("main .skeleton")).toHaveCount(0);
    if (role === "head")
      await expect(
        page.getByRole("heading", { name: t.mapping, exact: true }),
      ).toBeVisible();
    else
      await expect(
        page.getByRole("heading", { name: t.mapping, exact: true }),
      ).toHaveCount(0);
    const checks: unknown[] = [];
    for (const theme of ["light", "dark"] as const)
      for (const density of ["comfort", "compact", "spacious"] as const) {
        const me = await (await context.request.get("/api/v3/me")).json();
        const update = await context.request.put("/api/v3/me/prefs", {
          headers: { Origin: "http://127.0.0.1:13154" },
          data: { ...me.prefs, theme, density },
        });
        expect(update.ok()).toBe(true);
        await page.reload();
        await expect(page.locator(".p12-supply")).toBeVisible();
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        const axe = await new AxeBuilder({ page }).include("main").analyze();
        checks.push({ theme, density, violations: axe.violations });
        expect(axe.violations).toEqual([]);
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}/${role}-${theme}-1440.png`,
            fullPage: false,
          });
      }
    writeFileSync(`${evidence}/axe-${role}.json`, JSON.stringify(checks));
    if (role === "head") {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({
        path: `${evidence}/head-390.png`,
        fullPage: false,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      ).toBe(true);
      await page.setViewportSize({ width: 1920, height: 1080 });
      await page.screenshot({
        path: `${evidence}/head-1920.png`,
        fullPage: false,
      });
    }
  });
}

test("5 реальных артикулов → снимок → план → заказ → приёмка → новый снимок", async ({
  page,
  context,
}) => {
  const headers = { Origin: "http://127.0.0.1:13154" };
  expect(
    (
      await context.request.post("/api/auth/local/login", {
        headers,
        data: fixture.accounts.head,
      })
    ).status(),
  ).toBe(200);
  const initialMe = await (await context.request.get("/api/v3/me")).json();
  await context.request.put("/api/v3/me/prefs", {
    headers,
    data: {
      ...initialMe.prefs,
      help_progress: { "shell-v1": "skipped", "supply-v1": "skipped" },
    },
  });
  const initial = await (
    await context.request.get("/api/v3/supply/warehouse/matching")
  ).json();
  expect(initial.items.filter((r: { sku: unknown }) => !r.sku)).toHaveLength(
    28,
  );
  await page.goto("/supply?tab=warehouse");
  await expect(page.getByRole("button", { name: t.propose })).toBeVisible();
  await page.getByRole("button", { name: t.propose }).click();
  await expect(page.getByRole("button", { name: t.save })).toBeDisabled();
  // These confirmations are QA data inside the private copy, not approval
  // of production SKU identity or conversion factors by the owner.
  const unmatched = initial.items.filter((r: { sku: unknown }) => !r.sku);
  const chosen = unmatched.slice(0, 5);
  for (const row of unmatched.slice(5)) {
    await page
      .getByRole("checkbox", {
        name: `${t.selectLink}: ${row.code}`,
        exact: true,
      })
      .uncheck();
  }
  await page
    .getByRole("spinbutton", {
      name: `${t.factor}: ${chosen[0].code}`,
      exact: true,
    })
    .fill("0.5");
  await page.getByRole("checkbox", { name: t.confirmation }).check();
  await page.getByRole("button", { name: t.save, exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: t.done }),
  ).toBeVisible();
  const issued = await context.request.post("/api/v3/settings/onec-stock/key", { headers });
  expect(issued.ok()).toBe(true);
  const { key } = await issued.json();
  const pushHeaders = { ...headers, "X-Integration-Key": key };
  const pushed = await context.request.post("/api/integrations/onec/stock", {
    headers: pushHeaders,
    data: { as_of: moscowToday(), rows: fixture.rows },
  });
  expect(pushed.status()).toBe(200);
  const mapped = await (
    await context.request.get("/api/v3/supply/warehouse/matching")
  ).json();
  expect(mapped.items.filter((r: { sku: unknown }) => !r.sku)).toHaveLength(23);
  const totals = new Map<string, number>();
  for (const row of mapped.items)
    if (row.sku)
      totals.set(
        row.sku.id,
        (totals.get(row.sku.id) ?? 0) + Number(row.total) * Number(row.factor),
      );
  for (const row of mapped.items)
    if (row.sku)
      expect(row.sku.stock).toBe(
        Math.max(0, Math.round(totals.get(row.sku.id)!)),
      );
  const recommendations = await (
    await context.request.get("/api/v3/supply/replenishment")
  ).json();
  const plan = recommendations.data.items.find(
    (r: { id: string }) => r.id === fixture.sku_id,
  );
  expect(plan.quantity).toBe(0);
  const shipment = await context.request.post(
    "/api/v3/supply/procurement/shipment-plans",
    {
      headers,
      data: {
        sku_id: fixture.sku_id,
        sku_version: 1,
        channel: "WB",
        account_label: "Тест F1 WB",
        origin_label: "Тест F1 склад",
        destination_label: "Тест F1 площадка",
        planned_on: moscowToday(),
        planned_units: 10,
        source_ref: "Тест F1",
        source_note: "Тест F1",
        idempotency_key: crypto.randomUUID(),
      },
    },
  );
  expect(shipment.status()).toBe(201);
  const withShipment = await (
    await context.request.get("/api/v3/supply/replenishment")
  ).json();
  expect(
    withShipment.data.items.find((r: { id: string }) => r.id === fixture.sku_id)
      .quantity,
  ).toBe(0);
  const order = await context.request.post(
    "/api/v3/supply/procurement/orders",
    {
      headers,
      data: {
        sku_id: fixture.sku_id,
        supplier_id: fixture.supplier_id,
        quantity: 12,
        unit_cost: "10",
        expected_on: moscowToday(),
        note: "Тест F1",
      },
    },
  );
  expect(order.status()).toBe(201);
  const orderData = await order.json();
  const approval = await context.request.patch(
    `/api/v3/supply/procurement/orders/${orderData.id}`,
    { headers, data: { version: 1, action: "approve", note: "Тест F1" } },
  );
  expect(approval.status()).toBe(200);
  const receipt = await context.request.post(
    `/api/v3/supply/procurement/orders/${orderData.id}/receipt`,
    {
      headers,
      data: {
        version: 2,
        received: 14,
        defective: 0,
        expires_on: "2027-06-01",
        lot: "Тест F1",
        close_order: true,
        note: "Тест F1 излишек",
      },
    },
  );
  expect(receipt.status()).toBe(201);
  const before = await (
    await context.request.get("/api/v3/supply/warehouse/movements")
  ).json();
  expect(before.items).toHaveLength(1);
  const next = fixture.rows.map((r: { code: string; quantity: string }) =>
    r.code === "F1-DEMO" ? { ...r, quantity: "54" } : r,
  );
  expect(
    (
      await context.request.post("/api/integrations/onec/stock", {
        headers: pushHeaders,
        data: { as_of: moscowToday(), rows: next },
      })
    ).status(),
  ).toBe(200);
  const after = await (
    await context.request.get("/api/v3/supply/warehouse/movements")
  ).json();
  expect(after.items).toHaveLength(1);
  await page.goto("/supply?tab=replenishment");
  await page.locator(".p12-supply .toolbar input").first().fill("F1-DEMO");
  await expect(page.getByText(t.details).first()).toBeVisible();
  await page.getByText(t.details).first().click();
  await page.locator(".f1-breakdown[open]").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: `${evidence}/plan-breakdown-1440.png`,
    fullPage: false,
  });
  writeFileSync(
    `${evidence}/scenario.json`,
    JSON.stringify({
      real_unmatched_before: 28,
      confirmed_in_private_copy: chosen.map((r: { code: string }) => r.code),
      real_unmatched_after: 23,
      quantity_with_own_stock: plan.quantity,
      converted_stocks_checked: totals.size,
      pending_before: before.items.length,
      pending_after: after.items.length,
      shipment_status: shipment.status(),
      order_status: order.status(),
      receipt_status: receipt.status(),
      external_calls: 0,
    }),
  );
});
