import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { ff as t } from "../src/sections/supply/fulfillment-copy";

const fixture = JSON.parse(
  readFileSync("/tmp/codex-F1b-work/fixture.json", "utf8"),
);
const evidence = resolve("../../docs/platform/reports/F1b-evidence");
const headers = { Origin: "http://127.0.0.1:13160" };
test.beforeEach(async ({ context }) => {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return url.hostname === "127.0.0.1" && url.pathname !== "/api/v3/events"
      ? route.continue()
      : route.abort();
  });
});

for (const role of ["head", "manager", "designer"] as const) {
  test(`${role}: доступ, размеры и axe`, async ({ page, context }) => {
    expect(
      (
        await context.request.post("/api/auth/local/login", {
          headers,
          data: fixture.accounts[role],
        })
      ).ok(),
    ).toBe(true);
    const me = await (await context.request.get("/api/v3/me")).json();
    await context.request.put("/api/v3/me/prefs", {
      headers,
      data: {
        ...me.prefs,
        help_progress: { "shell-v1": "skipped", "supply-v1": "skipped" },
      },
    });
    await page.goto("/supply?tab=fulfillment");
    await expect(page.locator(".p12-supply")).toBeVisible();
    if (role !== "head") {
      await expect(page.getByRole("heading", { name: t.title })).toHaveCount(0);
      expect(
        (await context.request.get("/api/v3/supply/fulfillment")).status(),
      ).toBe(403);
    }
    const checks: unknown[] = [];
    for (const theme of ["light", "dark"] as const)
      for (const density of ["comfort", "compact", "spacious"] as const) {
        const current = await (await context.request.get("/api/v3/me")).json();
        await context.request.put("/api/v3/me/prefs", {
          headers,
          data: { ...current.prefs, theme, density },
        });
        await page.reload();
        if (role === "head")
          await expect(
            page.locator("[data-ff-code='1201003134']"),
          ).toBeVisible();
        else {
          await expect(page.locator(".p12-supply")).toBeVisible();
          await expect(page.locator("main .skeleton")).toHaveCount(0);
        }
        const axe = await new AxeBuilder({ page }).include("main").analyze();
        checks.push({ theme, density, violations: axe.violations });
        expect(axe.violations).toEqual([]);
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}/${role === "head" ? "registry" : role}-${theme}-1440.png`,
          });
      }
    writeFileSync(`${evidence}/axe-${role}.json`, JSON.stringify(checks));
    if (role !== "head") return;
    const current = await (await context.request.get("/api/v3/me")).json();
    await context.request.put("/api/v3/me/prefs", {
      headers,
      data: { ...current.prefs, theme: "light", density: "comfort" },
    });
    await page.reload();
    await expect(page.locator("[data-ff-code='1201003134']")).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${evidence}/registry-390.png` });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    ).toBe(true);
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.screenshot({ path: `${evidence}/registry-1920.png` });
    await page.evaluate(() => performance.mark("ff-cache-start"));
    await page.getByRole("tab", { name: t.kits, exact: true }).click();
    await expect(page.locator("[data-ff-code='1206010228']")).toBeVisible();
    const cached = await page.evaluate(
      () =>
        performance.now() -
        performance.getEntriesByName("ff-cache-start")[0].startTime,
    );
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify({ cached_tab_ms: cached, budget_ms: 200 }),
    );
    expect(cached).toBeLessThan(200);
  });
}

test("3 подтверждения → исправление состава → отклонение → история", async ({
  page,
  context,
}) => {
  expect(
    (
      await context.request.post("/api/auth/local/login", {
        headers,
        data: fixture.accounts.head,
      })
    ).ok(),
  ).toBe(true);
  await page.goto("/supply?tab=warehouse");
  await page.getByRole("link", { name: t.open, exact: true }).click();
  await expect(page.getByRole("heading", { name: t.title })).toBeVisible();
  await page.getByRole("combobox", { name: t.status, exact: true }).click();
  await page
    .getByRole("option", { name: t.statuses.pending, exact: true })
    .click();
  await expect(page.locator(".ff-decision")).toHaveCount(3);
  await page.getByRole("combobox", { name: t.confidence, exact: true }).click();
  await page
    .getByRole("option", { name: t.confidences.medium, exact: true })
    .click();
  await expect(page.locator(".ff-decision")).toHaveCount(2);
  await page.getByRole("combobox", { name: t.status, exact: true }).click();
  await page.getByRole("option", { name: t.allStatuses, exact: true }).click();
  await page.getByRole("combobox", { name: t.confidence, exact: true }).click();
  await page
    .getByRole("option", { name: t.allConfidences, exact: true })
    .click();
  const codes = ["1201003134", "1204013103", "1204013104"];
  for (const code of codes)
    await page
      .getByRole("checkbox", { name: `${t.select}: ${code}`, exact: true })
      .click();
  await page.getByRole("button", { name: `${t.selected} (3)` }).click();
  for (const code of codes)
    await expect(
      page
        .locator(`[data-ff-code='${code}']`)
        .getByText(t.statuses.confirmed_human, { exact: true }),
    ).toBeVisible();
  await page.getByRole("tab", { name: t.kits, exact: true }).click();
  const kit = page.locator("[data-ff-code='1206010228']");
  await kit.getByRole("button", { name: t.edit, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const editorAxe = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .analyze();
  expect(editorAxe.violations).toEqual([]);
  await page.screenshot({ path: `${evidence}/editor-1440.png` });
  await dialog
    .getByRole("spinbutton", { name: `${t.count} 1`, exact: true })
    .fill("5");
  await dialog.getByRole("button", { name: t.save }).click();
  await expect(dialog).toHaveCount(0);
  await expect(
    kit.getByText(t.statuses.confirmed_human, { exact: true }),
  ).toBeVisible();
  await kit.getByRole("button", { name: t.history, exact: true }).click();
  await expect(
    page
      .getByRole("dialog")
      .getByRole("cell", { name: /^Claude по поручению владельца/ }),
  ).toBeVisible();
  const historyAxe = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .analyze();
  expect(historyAxe.violations).toEqual([]);
  writeFileSync(
    `${evidence}/axe-dialogs.json`,
    JSON.stringify({
      editor: editorAxe.violations,
      history: historyAxe.violations,
    }),
  );
  await page.screenshot({ path: `${evidence}/history-1440.png` });
  await page.keyboard.press("Escape");
  const rejected = page.locator("[data-ff-code='1201010218']");
  await rejected.getByRole("button", { name: t.reject, exact: true }).click();
  await expect(
    rejected.getByText(t.statuses.rejected, { exact: true }),
  ).toBeVisible();
  const response = await (
    await context.request.get("/api/v3/supply/fulfillment")
  ).json();
  const updated = response.items.find(
    (r: { code: string }) => r.code === "1206010228",
  );
  expect(updated.can_assemble).toBe(Math.floor(11646 / 5));
  writeFileSync(
    `${evidence}/scenario.json`,
    JSON.stringify(
      {
        confirmed: codes,
        edited: updated,
        rejected: "1201010218",
        history_visible: true,
      },
      null,
      2,
    ),
  );
  await page.screenshot({ path: `${evidence}/kits-1440.png` });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: `${evidence}/kits-390.png` });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  ).toBe(true);
});
