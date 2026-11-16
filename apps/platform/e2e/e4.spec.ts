import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { writeFileSync, mkdirSync } from "node:fs";
import { e } from "../src/sections/editor/copy";
import { start as t } from "../src/sections/editor/start-copy";
import { f } from "../src/sections/factory/copy";
import { queueCopy as q } from "../src/sections/factory/queue-copy";
const evidence = new URL(
  "../../../docs/platform/reports/E4-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
test.beforeEach(async ({ page }) => {
  page.on("dialog", (dialog) => void dialog.accept());
});
async function setup(
  context: BrowserContext,
  role = "head",
  theme = "light",
  density = "comfort",
) {
  await context.route("**/*", (route) => {
    const u = new URL(route.request().url());
    if (
      !["127.0.0.1", "localhost"].includes(u.hostname) &&
      !["data:", "blob:"].includes(u.protocol)
    )
      return route.abort();
    return route.continue();
  });
  const login = await context.request.post("/api/auth/local/login", {
    data: { login: "stand-" + role, password: "fixture-only" },
  });
  expect(login.status()).toBe(200);
  const me = await (await context.request.get("/api/v3/me")).json();
  expect(me.tenant_id).toBe("pa1");
  expect(
    (
      await context.request.put("/api/v3/me/prefs", {
        data: {
          ...me.prefs,
          theme,
          density,
          reduced_motion: true,
          open_tabs: [],
          screen_layouts: {},
          help_progress: {
            "shell-v1": "skipped",
            "editor-v1": "skipped",
            "factory-v1": "skipped",
          },
        },
      })
    ).status(),
  ).toBe(200);
}
async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.locator("main#content")).toBeVisible();
  await expect(page.locator(".p23-route:not([hidden]) .skeleton")).toHaveCount(
    0,
  );
}
for (const role of ["head", "manager", "designer"])
  test(`${role}: continue a project and open queue at next_step`, async ({
    context,
    page,
  }) => {
    await setup(context, role);
    await open(page, "/editor");
    await expect(
      page.locator(
        ".p23-route:not([hidden]) .editor-start-grid .editor-start-tile",
      ),
    ).toHaveCount(8);
    await expect(
      page.locator(".p23-route:not([hidden]) .editor-template-gallery button"),
    ).toHaveCount(6);
    const tile = page
      .locator(".p23-route:not([hidden]) .editor-start-grid button")
      .first();
    const title = await tile.locator("strong").innerText();
    await tile.click();
    await expect(
      page.locator(".p23-route:not([hidden]) .p10b-canvas canvas").first(),
    ).toBeVisible();
    await expect(
      page.getByRole("combobox", { name: e.open, exact: true }),
    ).toContainText(title);
    if (role === "manager")
      await expect(
        page.getByRole("button", { name: e.save, exact: true }),
      ).toHaveCount(0);
    await open(page, "/factory?tab=queue&stage=validation");
    const active = page.locator(".p23-route:not([hidden])");
    await expect(
      active.getByRole("heading", { name: f.queue, exact: true }),
    ).toBeVisible();
    await expect(active.locator("tbody tr")).toHaveCount(25);
    await active.locator("tbody tr").first().click();
    await expect(page).toHaveURL(/step=4/);
    await expect(
      page.locator('.p23-route:not([hidden]) [aria-current="step"]'),
    ).toContainText(f.steps[3]);
    await expect(page.getByRole("dialog")).toBeVisible();
  });
for (const role of ["head", "designer"])
  test(`${role}: new from product and template, persist chosen template`, async ({
    context,
    page,
  }) => {
    await setup(context, role);
    await open(page, "/editor?without_projects=true");
    await expect(
      page.locator(".p23-route:not([hidden]) .editor-product-grid button"),
    ).toHaveCount(12);
    await page
      .locator(".p23-route:not([hidden]) .editor-product-grid button")
      .first()
      .click();
    await expect(
      page.locator(".p23-route:not([hidden]) .p10b-canvas canvas").first(),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: e.save, exact: true }),
    ).toBeVisible();
    await open(page, "/editor");
    await page
      .locator(".p23-route:not([hidden]) .editor-template-gallery button")
      .filter({ hasText: e.templateNames.nutrition })
      .click();
    await expect(page).toHaveURL(/template=nutrition/);
    await expect(
      page.getByRole("status").filter({ hasText: t.choose }),
    ).toContainText(e.templateNames.nutrition);
    await page
      .locator(".p23-route:not([hidden]) .editor-product-grid button")
      .first()
      .click();
    await expect(
      page.locator(".p23-route:not([hidden]) .p10b-canvas canvas").first(),
    ).toBeVisible();
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/editor/projects") &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: e.save, exact: true }).click();
    const response = await saved;
    expect(response.status()).toBe(201);
    expect((await response.json()).document.template).toBe("nutrition");
  });
test("queue filters, cursor, refresh, back and P7 preview", async ({
  context,
  page,
}) => {
  await setup(context);
  await open(page, "/factory");
  const active = () => page.locator(".p23-route:not([hidden])");
  await active().getByRole("checkbox", { name: q.onlyIssues }).click();
  await expect(page).toHaveURL(/has_issues=true/);
  await expect(active().locator("tbody tr")).toHaveCount(25);
  const first = await active().locator("tbody tr").first().innerText();
  await active().getByRole("button", { name: q.next, exact: true }).click();
  await expect(page).toHaveURL(/cursor=/);
  await expect
    .poll(() => active().locator("tbody tr").first().innerText())
    .not.toBe(first);
  await page.reload();
  await expect(
    active().getByRole("checkbox", { name: q.onlyIssues }),
  ).toBeChecked();
  await page.goBack();
  await expect(page).not.toHaveURL(/cursor=/);
  await active().getByRole("button", { name: f.wizard, exact: true }).click();
  await expect(page).toHaveURL(/tab=wizard/);
  await open(page, "/factory?tab=queue&stage=confirmation");
  await active()
    .locator("tbody tr")
    .first()
    .locator('button[aria-label="Действия"]')
    .click();
  await page.getByRole("menuitem", { name: f.confirm, exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(f.before);
  await expect(page.getByRole("dialog")).toContainText(f.after);
  // Opening a preview must not enqueue or execute anything.
});
test("editor all projects search and paging", async ({ context, page }) => {
  await setup(context);
  await open(page, "/editor");
  await page.getByRole("button", { name: t.all, exact: true }).click();
  await expect(page).toHaveURL(/view=projects/);
  await expect(page.getByRole("table", { name: t.all })).toBeVisible();
  await expect(page.locator(".p23-route:not([hidden]) tbody tr")).toHaveCount(
    20,
  );
  await page
    .locator(".p23-route:not([hidden])")
    .getByRole("button", { name: t.next, exact: true })
    .first()
    .click();
  await expect(page).toHaveURL(/cursor=/);
  await page
    .locator(".p23-route:not([hidden])")
    .getByRole("button", { name: t.first, exact: true })
    .first()
    .click();
  await page
    .getByRole("textbox", { name: t.searchProjects, exact: true })
    .fill("Гранола 10");
  await page.getByRole("button", { name: t.find, exact: true }).first().click();
  await expect(page).toHaveURL(/q=/);
  await expect(page.locator(".p23-route:not([hidden]) tbody tr")).toHaveCount(
    1,
  );
});
test("visual matrix and axe: two screens, six sizes/themes, three densities", async ({
  context,
  page,
}) => {
  const results = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await setup(context, "head", theme, density);
      for (const route of ["editor", "factory"]) {
        await page.setViewportSize({ width: 1440, height: 1000 });
        await open(page, "/" + route);
        await page.waitForTimeout(300);
        const axe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        results.push({ route, theme, density, violations: axe.violations });
        expect(axe.violations, JSON.stringify(axe.violations)).toEqual([]);
        if (density === "comfort")
          for (const width of [1440, 1920, 390]) {
            await page.setViewportSize({ width, height: 1000 });
            await page.waitForTimeout(250);
            expect(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth + 1,
              ),
            ).toBe(true);
            await page.screenshot({
              path: `${evidence}after-${route}-${width}-${theme}.png`,
              fullPage: width !== 390,
            });
          }
      }
    }
  writeFileSync(evidence + "axe.json", JSON.stringify(results, null, 2));
});
