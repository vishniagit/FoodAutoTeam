import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/autopilot/copy";
import { shell as shellCopy } from "../src/i18n/shell";
import { p3 } from "../src/i18n/p3";

const origin = `http://${process.env.P13C_BIND_HOST ?? "127.0.0.1"}:13118`;
const fixture = process.env.P13C_BROWSER_MODE === "fixture";
const evidence = resolve("../../docs/platform/reports/P13c-evidence");
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(
  context: BrowserContext,
  role: "head" | "manager" | "designer",
) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: {
        login: `stand-${role}`,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
}
async function ready(page: Page) {
  await expect(page.locator('[data-autopilot="rules"]')).toBeVisible();
  await expect(page.locator("[data-autopilot] .skeleton")).toHaveCount(0);
}
test.beforeEach(async ({ context }) => {
  mkdirSync(evidence, { recursive: true });
  await context.route("**/*", (route) =>
    ["127.0.0.1", "127.0.0.2", "localhost"].includes(
      new URL(route.request().url()).hostname,
    )
      ? route.continue()
      : route.abort(),
  );
});
test.afterEach(async ({ context }) => {
  await context.request.post(`${origin}/api/auth/logout`, {
    headers: { Origin: origin },
  });
});

test("head creates a rule, previews it, creates P7 drafts and sees human confirmation and dry run in the journal", async ({
  page,
  context,
}) => {
  test.skip(
    !fixture,
    "Positive data belongs to the isolated local fixture database",
  );
  await login(context, "head");
  await page.goto("/autopilot");
  await ready(page);
  await page.getByRole("button", { name: t.newRule, exact: true }).click();
  const editor = page.getByRole("dialog");
  await editor.getByLabel(t.threshold, { exact: true }).fill("26");
  await expect(
    editor.getByRole("button", { name: t.save, exact: true }),
  ).toBeDisabled();
  await editor.getByLabel(t.threshold, { exact: true }).fill("5");
  await editor
    .getByRole("checkbox", { name: "SKU · Product", exact: true })
    .check();
  await editor.getByRole("checkbox", { name: "WB · WB", exact: true }).check();
  await editor.getByRole("button", { name: t.save, exact: true }).click();
  await expect(editor).not.toBeVisible();
  await page.getByRole("button", { name: t.trial, exact: true }).click();
  const trial = page.getByRole("dialog");
  await expect(trial.getByText(t.eligible, { exact: true })).toBeVisible();
  await page.screenshot({
    path: `${evidence}/fixture-trial-light-comfort-1440.png`,
  });
  const created = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/drafts"),
  );
  await trial
    .getByRole("button", { name: t.createDrafts, exact: true })
    .click();
  const result = await (await created).json();
  expect(result.items).toHaveLength(1);
  const id = result.items[0].id;
  await expect(page.locator('[data-autopilot="queue"]')).toBeVisible();
  // The existing My Day card reads the same P7 drafts independently of snapshots.
  await page
    .getByRole("link", { name: shellCopy.sections.home, exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: p3.decisions, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Цена · Изменить цену: Product", { exact: false }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: shellCopy.sections.autopilot, exact: true })
    .click();
  await ready(page);
  await page.getByRole("tab", { name: t.queue, exact: true }).click();
  await page.getByRole("button", { name: t.open, exact: true }).click();
  const inspector = page.getByRole("dialog");
  await inspector.getByRole("button", { name: t.confirm, exact: true }).click();
  await expect(inspector.getByText(t.dryRun, { exact: true })).toBeVisible();
  await expect(
    inspector.getByText(t.events["mp_action.draft"], { exact: true }),
  ).toBeVisible();
  await expect(
    inspector.getByText(t.events["mp_action.confirmed"], { exact: true }),
  ).toBeVisible();
  expect(
    (await (await context.request.get(`${origin}/api/v3/actions/${id}`)).json())
      .response.external_requests,
  ).toBe(0);
  await page.screenshot({
    path: `${evidence}/fixture-journal-light-comfort-1440.png`,
  });
  await inspector.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("tab", { name: t.journal, exact: true }).click();
  await expect(
    page.getByRole("table", { name: t.journal, exact: true }),
  ).toBeVisible();
});

test("manager sees the queue and confirms and cancels through P7; designer has no section", async ({
  page,
  context,
  browser,
}) => {
  await login(context, "manager");
  await page.goto("/autopilot");
  await ready(page);
  await expect(
    page.getByRole("button", { name: t.newRule, exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: t.editRule, exact: true }),
  ).toHaveCount(0);
  await page.getByRole("tab", { name: t.queue, exact: true }).click();
  await expect(page.locator('[data-autopilot="queue"] .skeleton')).toHaveCount(
    0,
  );
  if (fixture) {
    const drafts = await context.request.post(`${origin}/api/v3/actions`, {
      headers: { Origin: origin },
      data: {
        items: ["signal-a", "signal-b", "signal-c"].map((subject) => ({
          provider: "wb",
          kind: "price",
          subject,
          payload: {
            external_sku: "42",
            price: "104",
            discount: 0,
            before: { price: "100", discount: 0 },
          },
        })),
      },
    });
    expect(drafts.status()).toBe(201);
    await page
      .locator('[data-autopilot="queue"]')
      .getByRole("button", { name: t.refresh, exact: true })
      .click();
    await page
      .getByRole("checkbox", { name: `${t.select}: signal-a`, exact: true })
      .check();
    await page
      .getByRole("checkbox", { name: `${t.select}: signal-b`, exact: true })
      .check();
    await page.getByRole("button", { name: t.confirm, exact: true }).click();
    await expect(
      page.getByRole("checkbox", {
        name: `${t.select}: signal-a`,
        exact: true,
      }),
    ).toHaveCount(0);
    await page
      .getByRole("checkbox", { name: `${t.select}: signal-c`, exact: true })
      .check();
    await page.getByRole("button", { name: t.cancel, exact: true }).click();
    await expect(
      page.getByRole("checkbox", {
        name: `${t.select}: signal-c`,
        exact: true,
      }),
    ).toHaveCount(0);
  }
  await page.screenshot({
    path: `${evidence}/${fixture ? "fixture" : "stand"}-manager-queue-1440.png`,
  });
  const denied = await browser.newContext();
  try {
    await login(denied, "designer");
    const designer = await denied.newPage();
    await designer.goto("/autopilot");
    await expect(
      designer.getByRole("link", {
        name: shellCopy.sections.autopilot,
        exact: true,
      }),
    ).toHaveCount(0);
    for (const path of ["rules", "decisions", "signals", "journal/missing"])
      expect(
        (
          await denied.request.get(`${origin}/api/v3/autopilot/${path}`)
        ).status(),
      ).toBe(403);
    await designer.screenshot({
      path: `${evidence}/${fixture ? "fixture" : "stand"}-designer-access-1440.png`,
    });
  } finally {
    await denied.close();
  }
});

test("head: stand reads, settings link, six accessible themes and densities, responsive layouts and cached navigation", async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  const firstLogin = performance.now();
  await login(context, "head");
  await page.goto("/autopilot");
  await ready(page);
  const firstLoginMs = performance.now() - firstLogin;
  expect(firstLoginMs).toBeLessThan(2000);
  const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const checks: unknown[] = [],
    prefix = fixture ? "fixture" : "stand";
  const timings: number[] = [];
  try {
    const started = performance.now();
    expect(
      (await context.request.get(`${origin}/api/v3/autopilot/rules`)).status(),
    ).toBe(200);
    const apiMs = performance.now() - started;
    expect(apiMs).toBeLessThan(500);
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        expect(
          (
            await context.request.put(`${origin}/api/v3/me/prefs`, {
              headers: { Origin: origin },
              data: { ...me.prefs, theme, density, open_tabs: [] },
            })
          ).status(),
        ).toBe(200);
        await page.setViewportSize({
          width: theme === "dark" && density === "spacious" ? 1920 : 1440,
          height: 1000,
        });
        await page.goto("/autopilot");
        await ready(page);
        const result = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        checks.push({ theme, density, violations: result.violations });
        expect(result.violations).toEqual([]);
        if (
          (theme === "light" && density === "comfort") ||
          (theme === "dark" && density === "spacious")
        )
          await page.screenshot({
            path: `${evidence}/${prefix}-rules-${theme}-${density}-${theme === "dark" ? 1920 : 1440}.png`,
          });
        for (const tab of ["queue", "journal"] as const) {
          await page.getByRole("tab", { name: t[tab], exact: true }).click();
          await expect(page.locator("[data-autopilot] .skeleton")).toHaveCount(
            0,
          );
          const audit = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          checks.push({ theme, density, tab, violations: audit.violations });
          expect(audit.violations).toEqual([]);
        }
      }
    for (let i = 0; i < 5; i++) {
      await page
        .getByRole("link", { name: shellCopy.sections.settings, exact: true })
        .click();
      await expect(page.locator("[data-p12-settings]")).toBeVisible();
      const start = performance.now();
      await page
        .getByRole("link", { name: shellCopy.sections.autopilot, exact: true })
        .click();
      await ready(page);
      timings.push(performance.now() - start);
    }
    expect([...timings].sort((a, b) => a - b)[2]).toBeLessThan(200);
    await page
      .getByRole("link", { name: shellCopy.sections.settings, exact: true })
      .click();
    await page.getByRole("tab", { name: "Автоматизация", exact: true }).click();
    await page
      .getByRole("button", { name: t.openAutopilot, exact: true })
      .click();
    await ready(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${evidence}/${prefix}-rules-390.png` });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.getByRole("tab", { name: t.queue, exact: true }).click();
    await expect(
      page.locator('[data-autopilot="queue"] .skeleton'),
    ).toHaveCount(0);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    expect(errors).toEqual([]);
    writeFileSync(
      `${evidence}/${prefix}-performance.json`,
      JSON.stringify(
        {
          apiMs,
          firstLoginMs,
          cachedNavigationMs: timings,
          pageErrors: errors,
        },
        null,
        2,
      ),
    );
    for (const [theme, density, width] of [
      ["light", "comfort", 1440],
      ["dark", "spacious", 1920],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(
        `/lab/screens/products?theme=${theme}&density=${density}&direction=a`,
      );
      await expect(page.getByRole("table")).toBeVisible();
      await page.screenshot({
        path: `${evidence}/P1-products-${theme}-${density}-${width}.png`,
      });
    }
  } finally {
    writeFileSync(
      `${evidence}/${prefix}-axe.json`,
      JSON.stringify(checks, null, 2),
    );
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: me.prefs,
    });
  }
});
