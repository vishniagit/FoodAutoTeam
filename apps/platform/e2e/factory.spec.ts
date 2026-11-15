import { test, expect, type Page, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { e } from "../src/sections/editor/copy";
import { f } from "../src/sections/factory/copy";
import { shell as s } from "../src/i18n/shell";
import { copy2 } from "../src/i18n/iteration2";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = process.env.P1089FIX_ORIGIN ?? "http://127.0.0.1:13114";
const evidence = process.env.P1089FIX_EVIDENCE
  ? `${process.env.P1089FIX_EVIDENCE}/P10a/`
  : new URL("../../../docs/platform/reports/P10a-evidence/", import.meta.url)
      .pathname;
const work = process.env.P1089FIX_WORK
  ? `${process.env.P1089FIX_WORK}/`
  : "/tmp/codex-P10a-work/";
const products = JSON.parse(readFileSync(`${work}products.json`, "utf8")) as {
  id: string;
  code: string;
  name: string;
}[];
const product = products[0];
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
  await page
    .getByLabel(s.username, { exact: true })
    .fill(`${process.env.P1089FIX_LOGIN_PREFIX ?? "stand"}-${role}`);
  await page.locator('input[name="password"]').evaluate((el, value) => {
    (el as HTMLInputElement).value = value;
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
async function open(page: Page) {
  await page.goto(`/factory?sku=${product.id}`);
  await expect(page.locator(".factory-heading")).toBeVisible();
  await expect(page.getByRole("status", { name: s.loading })).toHaveCount(0);
}
async function step(page: Page, index: number) {
  await page.locator(".p10-factory .factory-steps button").nth(index).click();
  await expect(
    page.locator(".p10-factory .factory-steps li").nth(index),
  ).toHaveAttribute("aria-current", "step");
}
async function fillAttributes(page: Page) {
  await step(page, 1);
  for (const [provider, label] of [
    ["wb", "WB"],
    ["ozon", "Ozon"],
    ["ym", "Яндекс Маркет"],
  ]) {
    await page.getByRole("tab", { name: label, exact: true }).click();
    await expect(
      page.getByLabel("Состав (fixture) *", { exact: true }),
    ).toBeVisible();
    await page
      .getByLabel("Состав (fixture) *", { exact: true })
      .fill(product.name);
    if (provider === "wb")
      await page
        .getByLabel("Масса нетто (fixture) *", { exact: true })
        .fill("100");
    else {
      await page
        .getByRole("combobox", {
          name: "Вид продукта (fixture) *",
          exact: true,
        })
        .click();
      await page
        .getByRole("option", { name: "Продукты питания", exact: true })
        .click();
    }
  }
}
async function preferences(context: BrowserContext, prefs: Prefs) {
  expect(
    (
      await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: prefs,
      })
    ).status(),
  ).toBe(200);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, async (route) => {
    if (new URL(route.request().url()).hostname === "127.0.0.1")
      return route.continue();
    // Recorded image only: no CDN or marketplace network in browser checks.
    if (route.request().resourceType() === "image")
      return route.fulfill({
        path: new URL(
          "../src/lab/fixtures/real/photos/1205010201.webp",
          import.meta.url,
        ).pathname,
        contentType: "image/webp",
      });
    return route.abort();
  });
  // Register after the network fence: Playwright tries the last route first.
  // This negative UI case must never enqueue a real model run on the shared stand.
  await context.route("**/api/v3/factory/products/*/content", (route) =>
    route.fulfill({
      status: 409,
      json: { detail: "ИИ-функция выключена. Включите её в настройках ИИ" },
    }),
  );
});

for (const role of ["head", "manager", "designer"])
  test(`${role}: live wizard, validation, drafts and confirmation rights`, async ({
    page,
    context,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await login(page, role);
    await open(page);
    if (role === "head") {
      await step(page, 1);
      const category = await page
        .getByLabel(f.categoryId, { exact: true })
        .inputValue();
      await page.getByLabel(f.categoryId, { exact: true }).fill("missing");
      await expect(page.getByText(f.missing, { exact: true })).toBeVisible();
      await page.getByLabel(f.categoryId, { exact: true }).fill(category);
    }
    await fillAttributes(page);
    await page.getByRole("tab", { name: "WB", exact: true }).click();
    await page
      .getByLabel(f.titleField, { exact: true })
      .fill("Моё название P10a");
    // A disabled route is surfaced with its API reason; shared AI policy is unchanged.
    await page.getByRole("button", { name: f.ai, exact: true }).click();
    await expect(page.getByRole("alert")).toContainText("ИИ-функция выключена");
    await step(page, 2);
    const photos = page.locator(".p10-photos li");
    if ((await photos.count()) > 1) {
      const first = await photos.first().locator("img").getAttribute("src");
      await page
        .getByRole("button", { name: `${f.later} 1`, exact: true })
        .click();
      expect(await photos.nth(1).locator("img").getAttribute("src")).toBe(
        first,
      );
    }
    await page.getByRole("link", { name: f.editor, exact: true }).click();
    await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
    await page.getByRole("link", { name: e.back, exact: true }).click();
    await expect(page.locator(".factory-heading")).toBeVisible();
    await step(page, 1);
    await expect(page.getByLabel(f.titleField, { exact: true })).toHaveValue(
      "Моё название P10a",
    );
    await step(page, 2);
    await step(page, 3);
    await page.getByRole("button", { name: f.validate, exact: true }).click();
    await expect(
      page.locator(".validation-list .badge").filter({ hasText: f.valid }),
    ).toHaveCount(3);
    await page.getByRole("checkbox", { name: f.reviewed, exact: true }).click();
    await step(page, 4);
    await expect(page.locator(".p10-diff-row").first()).toContainText(
      "Моё название P10a",
    );
    const prepared = page.waitForResponse(
      (res) =>
        res.url().endsWith("/v3/actions") && res.request().method() === "POST",
    );
    await page.getByRole("button", { name: f.prepare, exact: true }).click();
    const created = (await (await prepared).json()).items as { id: string }[];
    await expect(page.getByText(f.prepared, { exact: true })).toBeVisible();
    const actions = (
      await (await context.request.get(`${origin}/api/v3/factory/queue`)).json()
    ).items as { action_id: string | null; status: string }[];
    const own = actions.find((a) => a.action_id && a.status === "draft");
    expect(own).toBeDefined();
    if (role !== "designer") {
      const confirmed = page.waitForResponse((res) =>
        /\/actions\/batches\/[^/]+\/confirm$/.test(res.url()),
      );
      await page
        .getByRole("button", { name: f.confirmBatch, exact: true })
        .click();
      expect((await confirmed).status()).toBe(200);
    }
    if (role === "designer") {
      await expect(
        page.getByRole("button", { name: f.confirmBatch, exact: true }),
      ).toBeDisabled();
      const action = await (
        await context.request.get(`${origin}/api/v3/actions/${own!.action_id}`)
      ).json();
      expect(
        (
          await context.request.post(
            `${origin}/api/v3/actions/${own!.action_id}/confirm`,
            { headers: { Origin: origin }, data: { version: action.version } },
          )
        ).status(),
      ).toBe(403);
    } else
      await expect(
        page.getByRole("button", { name: f.confirmBatch, exact: true }),
      ).toBeDisabled();
    // Cancel only the actions created during this scenario, to leave no queue for other packages.
    const ownResponse = await context.request.get(
      `${origin}/api/v3/actions?subject=${product.id}&limit=100`,
    );
    const rows = (await ownResponse.json()).items as {
      id: string;
      status: string;
      version: number;
      created_by: string;
      payload: { factory?: unknown };
    }[];
    const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
    for (const a of rows.filter(
      (a) =>
        created.some((item) => item.id === a.id) &&
        a.created_by === me.id &&
        a.payload.factory &&
        ["draft", "confirmed"].includes(a.status),
    ))
      expect(
        (
          await context.request.post(
            `${origin}/api/v3/actions/${a.id}/cancel`,
            { headers: { Origin: origin }, data: { version: a.version } },
          )
        ).status(),
      ).toBe(200);
    expect(errors).toEqual([]);
  });

test("P1 pairs, axe light/dark × densities, widths and cached transition", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const audits: unknown[] = [];
  const entryStart = Date.now();
  await open(page);
  const firstEntry = Date.now() - entryStart;
  expect(firstEntry).toBeLessThan(2000);
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await preferences(context, { ...original, theme, density });
        await open(page);
        await fillAttributes(page);
        await page.getByRole("tab", { name: "WB", exact: true }).click();
        await step(page, 2);
        await step(page, 3);
        await page
          .getByRole("button", { name: f.validate, exact: true })
          .click();
        await expect(
          page.locator(".validation-list .badge").filter({ hasText: f.valid }),
        ).toHaveCount(3);
        await page
          .getByRole("checkbox", { name: f.reviewed, exact: true })
          .click();
        for (let i = 0; i < 5; i++) {
          await step(page, i);
          await expect(
            page.getByRole("status", { name: s.loading }),
          ).toHaveCount(0);
          const audit = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          audits.push({
            theme,
            density,
            step: i + 1,
            violations: audit.violations.map((v) => ({
              id: v.id,
              impact: v.impact,
              targets: v.nodes.map((n) => n.target),
            })),
          });
          writeFileSync(`${evidence}axe.json`, JSON.stringify(audits, null, 2));
          expect(audit.violations).toEqual([]);
          if (density === "comfort")
            await page.screenshot({
              path: `${evidence}live-${theme}-step-${i + 1}-1440.png`,
              fullPage: false,
            });
        }
        await page.getByRole("tab", { name: f.queue, exact: true }).click();
        await expect(
          page.getByRole("button", { name: f.open, exact: true }).first(),
        ).toBeVisible();
        const queueAudit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({
          theme,
          density,
          view: "queue",
          violations: queueAudit.violations,
        });
        expect(queueAudit.violations).toEqual([]);
        await page.getByRole("tab", { name: f.wizard, exact: true }).click();
        await step(page, 1);
        await step(page, 2);
        await page.getByRole("link", { name: f.editor, exact: true }).click();
        await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
        const editorAudit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({
          theme,
          density,
          view: "editor",
          violations: editorAudit.violations,
        });
        expect(editorAudit.violations).toEqual([]);
        writeFileSync(`${evidence}axe.json`, JSON.stringify(audits, null, 2));
      }
    await preferences(context, {
      ...original,
      theme: "light",
      density: "comfort",
    });
    await open(page);
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.screenshot({
        path: `${evidence}live-selection-${width}.png`,
        fullPage: false,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true);
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByRole("tab", { name: f.queue, exact: true }).click();
    await page.screenshot({
      path: `${evidence}live-queue-1440.png`,
      fullPage: false,
    });
    await page
      .getByRole("link", { name: s.sections.products, exact: true })
      .click();
    await page.getByRole("link", { name: f.title, exact: true }).click();
    await expect(page.locator(".p10-factory")).toBeVisible();
    await page
      .getByRole("link", { name: s.sections.products, exact: true })
      .click();
    const elapsed = await page
      .getByRole("link", { name: f.title, exact: true })
      .evaluate(async (link) => {
        const start = performance.now();
        (link as HTMLAnchorElement).click();
        await new Promise<void>((resolve) => {
          const check = () =>
            document.querySelector(".p10-factory")
              ? resolve()
              : requestAnimationFrame(check);
          check();
        });
        return performance.now() - start;
      });
    writeFileSync(
      `${evidence}performance.json`,
      JSON.stringify(
        { first_factory_entry_ms: firstEntry, cached_transition_ms: elapsed },
        null,
        2,
      ),
    );
    expect(elapsed).toBeLessThan(200);
    const prototype = await context.newPage();
    await prototype.goto("/lab/screens/factory?theme=light&density=comfort");
    await expect(prototype.locator(".factory-heading")).toBeVisible();
    for (let i = 0; i < 5; i++) {
      if (i > 0)
        await prototype.locator(".factory-steps button").nth(i).click();
      if (i === 1) {
        await prototype.getByLabel(copy2.s066, { exact: true }).fill("100");
        await prototype
          .getByLabel(copy2.s068, { exact: true })
          .fill("Овсяные хлопья, миндаль");
      }
      if (i === 3)
        await prototype
          .getByRole("checkbox", { name: copy2.s079, exact: true })
          .click();
      await prototype.screenshot({
        path: `${evidence}p1-light-step-${i + 1}-1440.png`,
        fullPage: false,
      });
    }
    await prototype.close();
  } finally {
    await preferences(context, original);
  }
});

test("action preview: before/after, final dry-run status and accessible dialog", async ({
  page,
  context,
}) => {
  await login(page, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const audits: unknown[] = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await preferences(context, { ...original, theme, density });
        await open(page);
        await page.getByRole("tab", { name: f.queue, exact: true }).click();
        await page
          .locator(".live-list li")
          .filter({ hasText: f.statuses.dry_run_ok })
          .getByRole("button", { name: f.open, exact: true })
          .first()
          .click();
        const dialog = page.getByRole("dialog");
        await expect(
          dialog.getByRole("heading", { name: f.before, exact: true }),
        ).toBeVisible();
        await expect(
          dialog.getByRole("heading", { name: f.after, exact: true }),
        ).toBeVisible();
        await expect(
          dialog.getByText(f.statuses.dry_run_ok, { exact: true }),
        ).toBeVisible();
        await expect(
          dialog.getByRole("button", { name: f.confirm, exact: true }),
        ).toHaveCount(0);
        const audit = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({ theme, density, violations: audit.violations });
        expect(audit.violations).toEqual([]);
        if (theme === "light" && density === "comfort")
          await page.screenshot({
            path: `${evidence}live-action-preview-1440.png`,
            fullPage: false,
          });
        await dialog.press("Escape");
        await expect(dialog).toHaveCount(0);
      }
    writeFileSync(
      `${evidence}action-axe.json`,
      JSON.stringify(audits, null, 2),
    );
  } finally {
    await preferences(context, original);
  }
});
