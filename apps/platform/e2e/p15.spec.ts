import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { c } from "../src/sections/products/catalog-copy";
import { p } from "../src/sections/products/copy";
const fixture = process.env.P15_BROWSER_MODE === "fixture";
const evidence = resolve("../../docs/platform/reports/P15-evidence");
const origin = "http://127.0.0.1:13114";
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role: string) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      timeout: 10_000,
      headers: { Origin: origin },
      data: {
        login: `stand-${role}`,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
}
async function api(context: BrowserContext, path: string) {
  const response = await context.request.get(`${origin}/api${path}`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}
async function tab(page: Page, name: string) {
  const target = page.getByRole("tab", { name, exact: true });
  await target.click();
  await expect(target).toHaveAttribute("data-state", "active");
}
test.beforeEach(async ({ context }) => {
  mkdirSync(evidence, { recursive: true });
  await context.route("**/*", (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
test.afterEach(async ({ context, page }, info) => {
  if (info.status !== info.expectedStatus && !page.isClosed()) {
    console.log({p15Failure: {url: page.url(), headings: await page.locator("main h2").allTextContents(), activeTabs: await page.locator('[role="tab"][data-state="active"]').allTextContents()}});
  }
  await context.request.post(`${origin}/api/auth/logout`, {
    timeout: 5_000,
    headers: { Origin: origin },
  });
});

test("head edits nutrition, sees factory facts, manages documents, imports and downloads XLSX", async ({
  page,
  context,
}) => {
  test.skip(!fixture, "All business writes use the isolated fixture database");
  await login(context, "head");
  await page.goto("/products/sku");
  await tab(page, c.data);
  const spec = page.locator("section.card").filter({
    has: page.getByRole("heading", { name: c.nutrition, exact: true }),
  });
  await spec.getByLabel(c.fields.energy_kcal, { exact: true }).fill("127.25");
  await spec.getByLabel(c.fields.ingredients, { exact: true }).fill("Яблоки");
  await spec
    .getByLabel(c.fields.source_note, { exact: true })
    .fill("Упаковка производителя");
  const saving = page.waitForResponse(
    (r) => r.url().endsWith("/spec") && r.request().method() === "PUT",
  );
  await spec.getByRole("button", { name: c.save, exact: true }).click();
  expect((await saving).ok()).toBeTruthy();
  const source = await api(context, "/v3/factory/products/sku");
  expect(source.source_facts["Энергетическая ценность, ккал/100 г"]).toBe(
    "127.25",
  );
  await page.screenshot({
    path: `${evidence}/fixture-data-light-comfort-1440.png`,
  });
  await tab(page, p.quality);
  await page.getByRole("button", { name: c.addDocument, exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(c.number, { exact: true }).fill("P15-BROWSER");
  await dialog.getByLabel(c.issued, { exact: true }).fill("01.11.2026");
  await dialog.getByLabel(c.expires, { exact: true }).fill("20.11.2026");
  await dialog
    .getByLabel(c.file, { exact: true })
    .setInputFiles(process.env.P15_QUALITY_PDF!);
  await dialog.getByRole("button", { name: c.save, exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByText("P15-BROWSER", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: c.scan, exact: true }).click();
  await expect
    .poll(async () =>
      (await api(context, "/v3/products/catalog/expiry")).documents.some(
        (d: { number: string; task_id: string | null }) =>
          d.number === "P15-BROWSER" && !!d.task_id,
      ),
    )
    .toBeTruthy();
  await page.screenshot({
    path: `${evidence}/fixture-documents-light-comfort-1440.png`,
  });
  await page.goto("/products");
  await tab(page, c.imports);
  const templateResponse = await context.request.get(
    `${origin}/api/v3/products/catalog/import/template`,
  );
  const template = await templateResponse.json();
  await page.getByLabel(c.workbook, { exact: true }).setInputFiles({
    name: "matrix.xlsx",
    mimeType:
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: Buffer.from(template.content_base64, "base64"),
  });
  await page.getByRole("button", { name: c.inspect, exact: true }).click();
  await expect(
    page.getByRole("button", { name: c.preview, exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: c.preview, exact: true }).click();
  await expect(
    page.getByText("EXAMPLE-001 · Пример яблочного продукта", { exact: true }),
  ).toBeVisible();
  await page
    .getByLabel(c.reason, { exact: true })
    .first()
    .fill("Проверена тестовая матрица");
  const applying = page.waitForResponse((r) =>
    r.url().endsWith("/import/apply"),
  );
  await page.getByRole("button", { name: c.apply, exact: true }).click();
  expect((await applying).ok()).toBeTruthy();
  await expect(page.getByText(/Новый: 1/).first()).toBeVisible();
  await page.screenshot({
    path: `${evidence}/fixture-import-light-comfort-1440.png`,
  });
  await page.getByRole("button", { name: c.preview, exact: true }).click();
  await page
    .getByRole("combobox", { name: `${c.mode} 2`, exact: true })
    .click();
  await page.getByRole("option", { name: c.newSku, exact: true }).click();
  const partial = page.waitForResponse((r) =>
    r.url().endsWith("/import/apply"),
  );
  await page.getByRole("button", { name: c.apply, exact: true }).click();
  expect((await (await partial).json()).failed).toBe(1);
  await expect(
    page.getByText(c.partial, { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: c.apply, exact: true }),
  ).toBeDisabled();
  await tab(page, p.registry);
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: c.extended, exact: true }).click();
  const downloaded = await downloading;
  await downloaded.saveAs(`${process.env.P15_OUTPUT_DIR}/catalog.xlsx`);
  const data = await api(context, "/v3/products/catalog/items/sku/data");
  const conflict = await context.request.patch(
    `${origin}/api/v3/products/catalog/items/sku/data`,
    { headers: { Origin: origin }, data: { ...data.core, version: 9999 } },
  );
  expect(conflict.status()).toBe(409);
});

test("head maps and unmaps offers, creates SKU and reads history", async ({
  page,
  context,
}) => {
  test.skip(!fixture, "Business writes stay local");
  await login(context, "head");
  await page.goto("/products");
  await tab(page, p.matching);
  const card = page.locator("section.card").filter({
    has: page.getByRole("heading", { name: c.offers, exact: true }),
  });
  const row = card.locator("tbody tr").filter({ hasText: "WB" }).first();
  await row.getByRole("button", { name: c.unlink, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: c.unlink, exact: true })
    .click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await row.getByRole("button", { name: c.link, exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(c.searchSku, { exact: true }).fill("Товар sku");
  await dialog.getByRole("combobox", { name: c.target, exact: true }).click();
  await page
    .getByRole("option", { name: "sku · Товар sku", exact: true })
    .click();
  await dialog.getByRole("button", { name: c.save, exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await row.getByRole("button", { name: c.history, exact: true }).click();
  await expect(page.getByRole("dialog").getByText(/Отвязать/)).toBeVisible();
  await page.screenshot({
    path: `${evidence}/fixture-mapping-light-comfort-1440.png`,
  });
  await page.keyboard.press("Escape");
  await row.getByRole("button", { name: c.unlink, exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: c.unlink, exact: true })
    .click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await row.getByRole("button", { name: c.create, exact: true }).click();
  const create = page.getByRole("dialog");
  await create.getByLabel(p.code, { exact: true }).fill("P15-BROWSER-SKU");
  await create
    .getByLabel(p.title, { exact: true })
    .fill("Товар из предложения");
  await create.getByLabel(p.category, { exact: true }).fill("Продукты");
  await create.getByLabel(p.price, { exact: true }).fill("123.45");
  await create.getByLabel(p.cost, { exact: true }).fill("21.50");
  await create.getByRole("button", { name: c.save, exact: true }).click();
  await expect(create).not.toBeVisible();
  await expect(
    card.getByText("Товар из предложения", { exact: true }),
  ).toBeVisible();
  await card.getByRole("checkbox").nth(0).check();
  await card.getByRole("checkbox").nth(1).check();
  await card.getByRole("button", { name: new RegExp(c.bulk) }).click();
  const bulk = page.getByRole("dialog");
  await bulk.getByRole("button", { name: c.save, exact: true }).click();
  await expect(bulk).not.toBeVisible();
});

for (const role of ["head", "manager", "designer"])
  test(`stand roles: ${role} sees exactly permitted catalog controls`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    await page.goto("/products");
    await tab(page, p.matching);
    await expect(
      page.getByRole("heading", { name: c.offers, exact: true }),
    ).toBeVisible();
    if (role !== "head") {
      await expect(
        page.getByRole("button", { name: c.bulk, exact: false }),
      ).toHaveCount(0);
      await expect(
        page.getByRole("tab", { name: c.documents, exact: true }),
      ).toHaveCount(0);
      const response = await context.request.post(
        `${origin}/api/v3/products/catalog/expiry/scan`,
        { headers: { Origin: origin }, data: { policy_version: 0 } },
      );
      expect(response.status()).toBe(403);
    }
    await tab(page, c.imports);
    await expect(
      page.getByRole("heading", { name: c.defects, exact: true }),
    ).toBeVisible();
    if (role !== "head")
      await expect(
        page.getByRole("button", { name: c.template, exact: true }),
      ).toHaveCount(0);
  });

test("catalog screens axe light/dark × three densities and responsive evidence", async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  await login(context, "head");
  const original = (await api(context, "/v3/me")).prefs;
  const results: unknown[] = [];
  try {
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        await context.request.put(`${origin}/api/v3/me/prefs`, {
          headers: { Origin: origin },
          data: { ...original, theme, density },
        });
        await page.goto("/products");
        for (const screen of [p.matching, c.documents, c.imports]) {
          await tab(page, screen);
          await expect(page.locator("main .skeleton")).toHaveCount(0);
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          results.push({
            theme,
            density,
            screen,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
        if (fixture) {
          await page.goto("/products/sku");
          const loaded = page.waitForResponse(response => response.url().endsWith("/v3/products/catalog/items/sku/data") && response.request().method() === "GET");
          await tab(page, c.data);
          expect((await loaded).status()).toBe(200);
          await expect(
            page.getByRole("heading", { name: c.base, exact: true }),
          ).toBeVisible();
          const result = await new AxeBuilder({ page })
            .include("main")
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          results.push({
            theme,
            density,
            screen: c.data,
            violations: result.violations,
          });
          expect(result.violations).toEqual([]);
        }
      }
    for (const width of [1440, 1920, 390]) {
      await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: { ...original, theme: "light", density: "comfort" },
      });
      await page.setViewportSize({ width, height: 1000 });
      await page.goto("/products");
      await tab(page, p.matching);
      await expect(page.locator("main tbody tr").first()).toBeVisible();
      await expect(page.locator("main .skeleton")).toHaveCount(0);
      await page.screenshot({
        path: `${evidence}/${fixture ? "fixture" : "stand"}-matching-${width}.png`,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    await tab(page, c.imports);
    await expect(
      page.getByRole("heading", { name: c.defects, exact: true }),
    ).toBeVisible();
    const cachedMs = await page.evaluate(async (label) => {
      const target = Array.from(
        document.querySelectorAll<HTMLElement>('[role="tab"]'),
      ).find((el) => el.textContent === label)!;
      const start = performance.now();
      target.dispatchEvent(
        new MouseEvent("mousedown", { bubbles: true, button: 0 }),
      );
      target.click();
      while (
        !document.querySelector(".p4-matching tbody tr") &&
        performance.now() - start < 1000
      )
        await new Promise(requestAnimationFrame);
      if (!document.querySelector(".p4-matching tbody tr"))
        throw new Error("Cached tab did not open");
      return performance.now() - start;
    }, p.matching);
    writeFileSync(
      `${evidence}/performance-${fixture ? "fixture" : "stand"}.json`,
      JSON.stringify({ cachedMs }, null, 2),
    );
    expect(cachedMs).toBeLessThan(200);
    if (!fixture) {
      await page.goto("/lab/screens/products?theme=light&density=comfort");
      await expect(page.locator("main .skeleton")).toHaveCount(0);
      await page.screenshot({
        path: `${evidence}/p1-registry-light-comfort-1440.png`,
      });
      await page.goto("/products");
      await expect(page.locator("main tbody tr").first()).toBeVisible();
      await expect(page.locator("main .skeleton")).toHaveCount(0);
      await page.screenshot({
        path: `${evidence}/stand-registry-light-comfort-1440.png`,
      });
    }
  } finally {
    writeFileSync(
      `${evidence}/axe-${fixture ? "fixture" : "stand"}.json`,
      JSON.stringify(results, null, 2),
    );
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: original,
    });
  }
});

test("legacy comparison and merged catalog screens on the stand", async ({
  page,
  context,
}) => {
  test.skip(fixture, "Legacy comparisons use the read-only stand screens");
  test.setTimeout(120_000);
  await login(context, "head");
  const original = (await api(context, "/v3/me")).prefs;
  const comparisons: unknown[] = [];
  try {
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: { ...original, theme: "light", density: "comfort" },
    });
    const sku = (await api(context, "/v3/products/catalog/choices")).items[0]
      .id;
    await page.goto(`/products/${sku}`);
    await tab(page, c.data);
    await expect(
      page.getByRole("heading", { name: c.base, exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: `${evidence}/stand-data-light-comfort-1440.png`,
    });
    for (const label of [c.documents, c.imports]) {
      await page.goto("/products");
      await tab(page, label);
      await expect(page.locator("main .skeleton")).toHaveCount(0);
      await page.screenshot({
        path: `${evidence}/stand-${label === c.documents ? "documents" : "import"}-light-comfort-1440.png`,
      });
    }
    await context.route("http://127.0.0.1:13096/**", (route) =>
      ["GET", "HEAD"].includes(route.request().method())
        ? route.continue()
        : route.abort(),
    );
    for (const [key, path] of [
      ["quality", "/products/quality"],
      ["data", `/products/${sku}/data`],
      ["specs", "/products/specs"],
      ["attributes", "/products/attributes"],
      ["documents", "/products/documents"],
      ["import", "/products/import"],
    ]) {
      try {
        const response = await page.goto(`http://127.0.0.1:13096${path}`, {
          timeout: 15_000,
        });
        await page.waitForTimeout(1000);
        const password = await page.locator('input[type="password"]').count();
        const authenticated =
          !password &&
          !/auth|login/.test(new URL(page.url()).pathname) &&
          (await page.locator("main h1").count()) > 0;
        comparisons.push({
          key,
          path,
          status: response?.status(),
          authenticated,
        });
        if (authenticated)
          await page.screenshot({
            path: `${evidence}/old-${key}-light-comfort-1440.png`,
          });
      } catch {
        comparisons.push({
          key,
          path,
          authenticated: false,
          reason: "Audit legacy screen unavailable with the stand session",
        });
      }
    }
  } finally {
    writeFileSync(
      `${evidence}/legacy-comparison.json`,
      JSON.stringify(comparisons, null, 2),
    );
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: original,
    });
  }
});
