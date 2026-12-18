import { fixturePassword } from "../../../tools/ui-check/fixture-password.cjs";
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { imagesCopy as t } from "../src/sections/editor/images-copy";
import { photoCopy } from "../src/sections/editor/photo-copy";

const evidence = new URL(
  "../../../docs/platform/reports/G12-shots/",
  import.meta.url,
).pathname;
const helpProgress = Object.fromEntries(
  ["shell", "editor", "products"].map((section) => [
    section + "-v1",
    "skipped",
  ]),
);
mkdirSync(evidence, { recursive: true });
async function login(page: Page, role: string) {
  await expect
    .poll(async () => {
      const response = await page.request.post("/api/auth/local/login", {
        headers: { origin: "http://127.0.0.1:13194" },
        data: { login: "g12-" + role, password: fixturePassword() },
      });
      return response.status();
    })
    .toBe(200);
}
async function chooseSource(page: Page) {
  const source = page.getByRole("button", {
    name: t.selected + "Исходное фото G12",
    exact: true,
  });
  await expect(page.locator(".e26-source-item").first()).toBeVisible();
  for (let i = 0; i < 20 && !(await source.isVisible()); i++) {
    await page.getByRole("button", { name: t.next, exact: true }).click();
  }
  await source.click();
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  await context.route("**/api/v3/me", async (route) => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const me = await response.json();
    me.prefs = {
      ...me.prefs,
      help_progress: helpProgress,
      onboarding: { ...me.prefs?.onboarding, dismissed: true },
    };
    await route.fulfill({ response, json: me });
  });
});
for (const role of ["head", "designer"]) {
  test(`${role}: create → save → edit source → PhotoCraft`, async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await login(page, role);
    await page.goto("/editor?mode=images&sku=sku");
    await expect(
      page.getByRole("heading", { name: t.title, exact: true }),
    ).toBeVisible();
    // E26: the product view names the product in the header and offers «Сменить товар».
    await expect(
      page.getByRole("button", { name: t.change, exact: true }),
    ).toBeVisible();
    await page
      .getByLabel(t.prompt, { exact: true })
      .fill("Товар на светлом фоне · " + role);
    await page
      .getByRole("button", { name: t.kinds.features, exact: true })
      .click();
    const created = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/editor/images") &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: t.generate, exact: true }).click();
    const response = await created;
    expect(response.status()).toBe(202);
    const first = await response.json();
    const result = page.locator(".e26-result");
    await expect(result.getByRole("img")).toBeVisible();
    await result.getByRole("button", { name: t.save, exact: true }).click();
    await expect(
      result.getByRole("button", { name: t.saved, exact: true }),
    ).toBeDisabled();
    const media = await page.request.get("/api/v3/editor/media/sku");
    expect((await media.json()).length).toBeGreaterThan(0);
    await page.screenshot({
      path: evidence + role + "-generated-1440-light.png",
      fullPage: true,
    });
    // The same request key returns the same job even after completion.
    const original = response.request().postDataJSON();
    const repeated = await page.request.post("/api/v3/editor/images", {
      headers: { origin: "http://127.0.0.1:13194" },
      data: original,
    });
    expect((await repeated.json()).id).toBe(first.id);
    await expect(
      result.getByRole("button", { name: t.variant, exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: t.edit, exact: true }).click();
    await chooseSource(page);
    await page.getByLabel(t.logo, { exact: true }).check();
    await page
      .getByLabel(t.prompt, { exact: true })
      .fill("Замени фон на светлый, сохрани товар и логотип · " + role);
    await page.getByRole("button", { name: t.generate, exact: true }).click();
    await expect(result.getByRole("img")).toBeVisible();
    await result.getByRole("button", { name: t.photo, exact: true }).click();
    await expect(page).toHaveURL(/mode=photo.*sku=sku.*asset=/);
    await expect(
      page.getByRole("dialog", { name: photoCopy.frame }),
    ).toBeVisible();
    await expect(
      page.getByText(photoCopy.delivered, { exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: evidence + role + "-photocraft-1440-light.png",
    });
    expect(errors).toEqual([]);
  });
}
test("upload source, switch modes with shared product, product button and Ctrl K", async ({
  page,
}) => {
  await login(page, "designer");
  await page.goto("/products/editor?sku=sku");
  await expect(page).toHaveURL(/\/editor\?sku=sku&mode=images/);
  await page.getByRole("button", { name: t.edit, exact: true }).click();
  await page
    .getByLabel(t.rights, { exact: true })
    .fill("Синтетическая проверка G12");
  const image = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 128;
    c.height = 128;
    return c.toDataURL("image/png");
  });
  const uploadName = `G12-upload-${Date.now()}.png`;
  await page.getByLabel(t.upload, { exact: true }).setInputFiles({
    name: uploadName,
    mimeType: "image/png",
    buffer: Buffer.from(image.split(",")[1], "base64"),
  });
  await expect(
    page.getByRole("button", {
      name: t.selected + uploadName,
      exact: true,
    }),
  ).toHaveAttribute("aria-pressed", "true");
  await page
    .getByRole("button", { name: photoCopy.layout, exact: true })
    .click();
  await expect(page).toHaveURL(/mode=layout&sku=sku/);
  await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
  await page
    .getByRole("button", { name: photoCopy.photo, exact: true })
    .click();
  await expect(page).toHaveURL(/mode=photo&sku=sku/);
  await page.goto("/products/sku?tab=content");
  await page.getByRole("button", { name: t.title, exact: true }).click();
  await expect(page).toHaveURL(/mode=images&sku=sku/);
  await page.keyboard.press("Control+k");
  const option = page.getByRole("option", { name: t.title, exact: true });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(/mode=images$/);
});
test("manager sees history without generation controls", async ({ page }) => {
  await login(page, "manager");
  await page.goto("/editor?mode=images&sku=sku");
  await expect(page.getByText(t.readonly, { exact: true })).toBeVisible();
  await expect(
    page.locator(".e26-result img").first(),
  ).toBeVisible();
  await expect(page.getByLabel(t.prompt)).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: t.save, exact: true }),
  ).toHaveCount(0);
});
test("screenshots and axe at 1440 / 390 in both themes", async ({ page }) => {
  await login(page, "designer");
  const violations: unknown[] = [];
  for (const theme of ["light", "dark"] as const) {
    await page.route("**/api/v3/me", async (route) => {
      const response = await route.fetch(),
        me = await response.json();
      if (me.prefs) {
        me.prefs.theme = theme;
        me.prefs.help_progress = helpProgress;
        me.prefs.onboarding = { ...me.prefs.onboarding, dismissed: true };
      }
      await route.fulfill({ response, json: me });
    });
    await page.emulateMedia({ colorScheme: theme });
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto("/editor?mode=images&sku=sku");
      await expect(
        page.getByRole("heading", { name: t.title, exact: true }),
      ).toBeVisible();
      await page.getByRole("button", { name: t.edit, exact: true }).click();
      await chooseSource(page);
      await page.screenshot({
        path: `${evidence}images-edit-${width}-${theme}.png`,
        fullPage: true,
      });
      const audit = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      violations.push(
        ...audit.violations.map((v) => ({
          width,
          theme,
          id: v.id,
          nodes: v.nodes.map((n) => n.target),
        })),
      );
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    }
    await page.unroute("**/api/v3/me");
  }
  writeFileSync(evidence + "axe.json", JSON.stringify(violations, null, 2));
  expect(violations).toEqual([]);
});
