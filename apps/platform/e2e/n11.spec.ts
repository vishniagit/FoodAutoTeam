import { test, expect, type Browser, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { n11 as t } from "../src/i18n/n11";
const evidence = "../../docs/platform/reports/N11-evidence";
const stand = process.env.N11_STAND === "true";
async function session(browser: Browser, role: string) {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  await context.route("**/*", (r) =>
    ["127.0.0.1", "localhost"].includes(new URL(r.request().url()).hostname) ||
    ["data:", "blob:"].includes(new URL(r.request().url()).protocol)
      ? r.continue()
      : r.abort(),
  );
  await context.route("**/api/v3/me", async (r) => {
    const response = await r.fetch();
    const value = await response.json();
    await r.fulfill({
      response,
      json: {
        ...value,
        prefs: {
          ...value.prefs,
          onboarding: { dismissed: true },
          help_progress: {
            "shell-v1": "skipped",
            "new-products-v1": "skipped",
            "editor-v1": "skipped",
          },
        },
      },
    });
  });
  let password = "fixture-only";
  if (stand) {
    const values = Object.fromEntries(
      readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
        .split("\n")
        .filter((l) => l.includes("="))
        .map((l) => {
          const i = l.indexOf("=");
          return [l.slice(0, i), l.slice(i + 1).replace(/^["']|["']$/g, "")];
        }),
    );
    password = values[`STAND_${role.toUpperCase()}_PASSWORD`];
  }
  expect(
    (
      await context.request.post(
        "http://127.0.0.1:13180/api/auth/local/login",
        {
          headers: { Origin: "http://127.0.0.1:13180" },
          data: { login: `stand-${role}`, password },
        },
      )
    ).status(),
  ).toBe(200);
  return { context, page: await context.newPage() };
}
async function packaging(page: Page, designer = false) {
  await page.goto(
    designer ? "/editor?tab=packaging" : "/new-products?tab=packaging",
  );
  await expect(page.locator("[data-p22-packaging]")).toBeVisible();
  await page
    .getByRole("combobox", { name: t.productChoice, exact: true })
    .click();
  await page
    .getByRole("option", { name: "NP-13 · Гранола с ягодами", exact: true })
    .click();
  await expect(page.locator("[data-n11-gallery]")).toBeVisible();
}
async function audit(page: Page, selector: string, label: string) {
  const violations: Record<string, unknown> = {};
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      violations[`${theme}-${density}`] = (
        await new AxeBuilder({ page }).include(selector).analyze()
      ).violations.map((v) => ({
        id: v.id,
        targets: v.nodes.map((n) => n.target),
      }));
    }
  writeFileSync(
    `${evidence}/axe-${label}.json`,
    JSON.stringify(violations, null, 2),
  );
  expect(Object.values(violations).flat()).toEqual([]);
  for (const width of [1440, 1920, 390])
    for (const theme of ["light", "dark"]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(
        (theme) =>
          Object.assign(document.documentElement.dataset, {
            theme,
            density: "comfort",
          }),
        theme,
      );
      await expect
        .poll(() =>
          page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        )
        .toBe(true);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: `${evidence}/after-${label}-${width}-${theme}.png`,
        fullPage: true,
        animations: "disabled",
      });
    }
  await page.setViewportSize({ width: 1440, height: 1000 });
}
test("roles and read-only stand", async ({ browser }) => {
  for (const role of ["head", "manager", "designer"]) {
    const { context, page } = await session(browser, role);
    expect(
      (await context.request.get("/api/v3/new-products/research")).status(),
    ).toBe(role === "head" ? 200 : 403);
    expect(
      (await context.request.get("/api/v3/packaging/ai/status")).status(),
    ).toBe(role === "manager" ? 403 : 200);
    if (stand && role === "head") {
      await page.goto("/new-products?tab=research");
      await expect(page.getByRole("heading", { name: t.niches })).toBeVisible();
      await audit(page, "[data-p22-research]", "stand-research");
      await page.getByRole("link", { name: "Мой день", exact: true }).click();
      const cached = await page.evaluate(async () => {
        const link = [
          ...document.querySelectorAll<HTMLAnchorElement>(
            'a[href="/new-products"]',
          ),
        ].find((e) => e.getClientRects().length);
        const start = performance.now();
        link!.click();
        for (let n = 0; n < 120; n++) {
          await new Promise(requestAnimationFrame);
          const visible = [
            ...document.querySelectorAll<HTMLElement>("[data-p13a]"),
          ].some((root) => root.getClientRects().length);
          if (visible) return performance.now() - start;
        }
        return performance.now() - start;
      });
      writeFileSync(
        `${evidence}/cache-timing.json`,
        JSON.stringify(
          { section: "/new-products", cached_ms: cached },
          null,
          2,
        ),
      );
      expect(cached).toBeLessThan(200);
      await page.goto("/new-products?tab=packaging");
      const stored = JSON.parse(
        readFileSync(`${evidence}/inventory.json`, "utf8"),
      );
      await page
        .getByLabel(t.productSearch, { exact: true })
        .fill(stored.packaging.sku.code);
      await page
        .getByRole("combobox", { name: t.productChoice, exact: true })
        .click();
      await page
        .getByRole("option", {
          name: stored.packaging.sku.code + " · " + stored.packaging.sku.name,
          exact: true,
        })
        .click();
      await expect(page.locator("[data-n11-gallery]")).toBeVisible();
      await expect(page.locator("[data-n11-gallery] .n11-preview")).toHaveCount(
        stored.packaging.selected_sku_variants,
      );
      await audit(page, "[data-p22-packaging]", "stand-packaging");
    }
    if (stand && role === "designer") {
      await page.goto("/editor?tab=packaging");
      await expect(
        page.getByRole("heading", { name: t.packagingEmpty }),
      ).toBeVisible();
    }
    await context.close();
  }
});
test("research: real handlers, cards, filter, competitor inspector, restored private AI result", async ({
  browser,
}) => {
  test.skip(stand);
  const { context, page } = await session(browser, "head");
  await page.goto("/new-products?tab=research");
  await expect(page.getByRole("heading", { name: t.niches })).toBeVisible();
  await expect(page.locator(".n11-competitor")).toContainText("329,00");
  await page.getByLabel(t.search, { exact: true }).fill("ничего");
  await expect(
    page.getByRole("heading", { name: t.filtersEmpty }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.reset, exact: true }).click();
  await page
    .getByRole("button", { name: "Ягодная мастерская", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText("Москва");
  await expect(
    page.getByRole("dialog").getByText("329,00", { exact: false }).first(),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page
    .locator(".n11-radar")
    .filter({ hasText: "Ореховая паста" })
    .getByRole("button", { name: t.ai, exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText("Ореховая паста");
  await expect(page.getByRole("dialog")).toContainText(
    "Проверить спрос на новую пасту",
  );
  await page.keyboard.press("Escape");
  await audit(page, "[data-p22-research]", "research");
  await context.close();
});
test("empty research and queue admission without execution", async ({
  browser,
}) => {
  test.skip(stand);
  const { context, page } = await session(browser, "empty");
  await page.goto("/new-products?tab=research");
  await expect(
    page.getByRole("heading", { name: t.empty, exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: `${evidence}/empty-research.png`,
    fullPage: true,
  });
  await context.close();
  const active = await session(browser, "head");
  await active.page.goto("/new-products?tab=research");
  await active.page
    .getByRole("button", { name: t.start, exact: true })
    .first()
    .click();
  await active.page
    .getByLabel("Что ищем", { exact: true })
    .fill("Гранола в стакане");
  await active.page
    .getByRole("button", { name: "Начать поиск", exact: true })
    .click();
  await expect(active.page.locator("[data-p22-research]")).toContainText(
    "В очереди",
  );
  await active.page
    .getByRole("button", { name: t.addSource, exact: true })
    .click();
  await active.page
    .getByRole("dialog")
    .getByLabel(t.sourceName, { exact: true })
    .fill("Гранола в стакане · источник команды");
  await active.page
    .getByRole("dialog")
    .getByLabel(t.sourceUrl, { exact: true })
    .fill("https://example.org/granola");
  await active.page
    .getByRole("dialog")
    .getByLabel(t.excerpt, { exact: true })
    .fill("Порционный завтрак с ягодами, сведения внесены сотрудником.");
  await active.page
    .getByRole("dialog")
    .getByRole("button", { name: t.addSource, exact: true })
    .click();
  await expect(
    active.page.getByRole("table", { name: t.evidence }),
  ).toContainText("Гранола в стакане");
  await active.context.close();
});
test("packaging: brief → queue, comparison, designer submission, head return and approval", async ({
  browser,
}) => {
  test.skip(stand);
  const admin = await session(browser, "admin");
  const fileState = await (
    await admin.context.request.get("/api/v3/files/product/n11-sku")
  ).json();
  const upload = await admin.context.request.post(
    "/api/v3/files/product/n11-sku",
    {
      data: {
        object_version: fileState.object_version,
        file_name: "Референс N11.png",
        mime_type: "image/png",
        content_base64: readFileSync("public/icon-192.png").toString("base64"),
      },
    },
  );
  expect([200, 201]).toContain(upload.status());
  await packaging(admin.page);
  await admin.page
    .getByRole("button", { name: t.required, exact: true })
    .last()
    .click();
  await expect(
    admin.page.getByRole("heading", { name: t.required, exact: true }),
  ).toBeVisible();
  await admin.page
    .getByLabel(t.referenceRights, { exact: true })
    .fill("Тестовое изображение команды");
  await admin.page
    .getByRole("button", { name: t.useReference, exact: true })
    .click();
  await expect(
    admin.page
      .getByRole("button", { name: "Референс N11.png", exact: true })
      .and(admin.page.locator('[aria-pressed="true"]')),
  ).toHaveAttribute("aria-pressed", "true");
  await admin.page
    .getByRole("button", { name: "Предпросмотр ТЗ", exact: true })
    .click();
  await expect(
    admin.page.getByRole("textbox", { name: "ТЗ упаковки", exact: true }),
  ).toBeVisible();
  await admin.page
    .getByRole("button", { name: "Создать ИИ-варианты", exact: true })
    .click();
  await expect(admin.page.locator("[data-p22-packaging]")).toContainText(
    "В очереди Codex",
  );
  for (let i = 0; i < 3; i++)
    await admin.page
      .getByRole("button", { name: t.addCompare, exact: true })
      .first()
      .click();
  await admin.page.getByRole("button", { name: new RegExp(t.compare) }).click();
  await expect(admin.page.getByRole("dialog").locator("figure")).toHaveCount(3);
  await admin.page.keyboard.press("Escape");
  await audit(admin.page, "[data-p22-packaging]", "packaging");
  await admin.context.close();
  const head = await session(browser, "head");
  await packaging(head.page);
  const designer = await session(browser, "designer");
  await packaging(designer.page, true);
  await designer.page
    .getByRole("button", { name: new RegExp(`^${t.open}:`) })
    .first()
    .click();
  await designer.page
    .getByRole("button", { name: t.submit, exact: true })
    .click();
  await expect(designer.page.getByRole("dialog")).toContainText(
    t.states.review,
  );
  await expect(
    designer.page.getByRole("button", { name: t.approve, exact: true }),
  ).toHaveCount(0);
  await designer.context.close();
  await head.page.reload();
  await head.page
    .getByRole("combobox", { name: t.productChoice, exact: true })
    .click();
  await head.page
    .getByRole("option", { name: "NP-13 · Гранола с ягодами", exact: true })
    .click();
  await head.page
    .getByRole("button", { name: new RegExp(`^${t.open}:`) })
    .first()
    .click();
  await head.page
    .getByLabel(t.comment, { exact: true })
    .fill("Увеличить название");
  await head.page.getByRole("button", { name: t.reject, exact: true }).click();
  await expect(head.page.getByRole("dialog")).toContainText(
    "Увеличить название",
  );
  await head.page.getByRole("button", { name: t.submit, exact: true }).click();
  await head.page.getByRole("button", { name: t.approve, exact: true }).click();
  await expect(head.page.getByRole("dialog")).toContainText(t.states.approved);
  const violations = (
    await new AxeBuilder({ page: head.page })
      .include('[role="dialog"]')
      .analyze()
  ).violations;
  expect(violations).toEqual([]);
  await head.context.close();
});
