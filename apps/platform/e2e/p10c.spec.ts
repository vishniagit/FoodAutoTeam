import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { e } from "../src/sections/editor/copy";
import { f } from "../src/sections/factory/copy";
import { shell as s } from "../src/i18n/shell";

const root = new URL("../../../", import.meta.url).pathname;
const origin = "http://127.0.0.1:13125";
const evidence = `${root}docs/platform/reports/P10c-evidence`;
mkdirSync(evidence, { recursive: true });
const sku = JSON.parse(
  readFileSync("/tmp/codex-P10c-work/product.json", "utf8"),
) as { id: string; name: string };
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => [
      line.slice(0, line.indexOf("=")),
      line.slice(line.indexOf("=") + 1),
    ]),
);

async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel(s.username, { exact: true }).fill(`stand-${role}`);
  await page.locator('input[name="password"]').evaluate((el, value) => {
    (el as HTMLInputElement).value = value;
  }, accounts[`STAND_${role.toUpperCase()}_PASSWORD`]);
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/auth/local/login") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: s.login, exact: true }).click();
  const status = (await response).status();
  await page
    .locator('input[name="password"]')
    .evaluate((el) => {
      (el as HTMLInputElement).value = "";
    })
    .catch(() => {});
  expect(status).toBe(200);
  await expect(
    page.getByRole("navigation", { name: s.navigation }),
  ).toBeVisible();
}

async function choose(page: Page, label: string, option: string | RegExp) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option }).first().click();
}

async function step(page: Page, index: number) {
  await page.locator(".factory-steps button").nth(index).click();
  await expect(page.locator(".factory-steps li").nth(index)).toHaveAttribute(
    "aria-current",
    "step",
  );
}

test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});

test("factory → editor export → human confirmation → public pixels → revoke", async ({
  page,
  request,
  context,
}) => {
  await login(page, "head");
  await page.goto(`/factory?sku=${sku.id}`);
  await expect(page.locator(".factory-heading")).toBeVisible();
  await page.getByRole("checkbox", { name: "WB", exact: true }).click();
  await page
    .getByRole("checkbox", { name: "Яндекс Маркет", exact: true })
    .click();
  await step(page, 1);
  await choose(page, f.category, /Продукты питания/);
  await page
    .getByLabel(f.description, { exact: true })
    .fill("Описание для проверки публичных фото P10c.");
  await page.getByLabel(f.brand, { exact: true }).fill("SlimTeam");
  await page
    .getByLabel("Состав (fixture) *", { exact: true })
    .fill("Овсяные хлопья");
  await choose(page, "Вид продукта (fixture) *", "Продукты питания");
  for (const label of [f.length, f.width, f.height])
    await page.getByLabel(label, { exact: true }).fill("20");
  await page.getByLabel(f.weight, { exact: true }).fill("200");
  await page.getByLabel(f.price, { exact: true }).fill("100");
  await step(page, 2);
  await page.getByRole("link", { name: f.editor, exact: true }).click();
  await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
  const exportedResponse = page.waitForResponse((r) =>
    /\/projects\/[^/]+\/export$/.test(r.url()),
  );
  await page.getByRole("button", { name: e.export, exact: true }).click();
  const exported = await exportedResponse;
  expect(exported.status()).toBe(201);
  const asset = await exported.json();
  expect(asset.publication).toBeNull();
  await expect(page.getByText(e.unpublished, { exact: true })).toBeVisible();
  const original = await page.request.get(origin + asset.image_url);
  await page.getByRole("link", { name: e.back, exact: true }).click();
  await expect(
    page.getByText(f.publicationPending, { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(f.publication, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: f.addPhoto, exact: true }).click();
  await step(page, 3);
  const validation = page.waitForResponse((r) => /\/validate$/.test(r.url()));
  await page.getByRole("button", { name: f.validate, exact: true }).click();
  const checked = await (await validation).json();
  expect(checked.valid, JSON.stringify(checked.errors)).toBe(true);
  await page.getByRole("checkbox", { name: f.reviewed, exact: true }).click();
  await step(page, 4);
  const draftedResponse = page.waitForResponse(
    (r) => r.url().endsWith("/v3/actions") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: f.prepare, exact: true }).click();
  const action = (await (await draftedResponse).json()).items[0];
  const link = action.preview.media_links[0];
  expect((await request.get(link)).status()).toBe(404);
  await page.getByRole("button", { name: f.open, exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("link", { name: link, exact: true }),
  ).toBeVisible();
  const confirmedResponse = page.waitForResponse((r) =>
    /\/confirm$/.test(r.url()),
  );
  await dialog.getByRole("button", { name: f.confirm, exact: true }).click();
  const confirmed = await (await confirmedResponse).json();
  expect(JSON.stringify(confirmed.payload)).toContain(link);
  expect(JSON.stringify(confirmed.request)).toContain(link);
  expect(JSON.stringify(confirmed.payload)).not.toContain(asset.image_url);
  const anonymous = await request.get(link);
  expect(anonymous.status()).toBe(200);
  expect(anonymous.headers()["content-type"]).toBe("image/png");
  // Canvas PNG has no metadata; Pillow's lossless rewrite preserves decoded pixels.
  const samePixels = page.waitForFunction(
    async ({ source, published }) => {
      const read = async (url: string) => {
        const image = await createImageBitmap(await (await fetch(url)).blob());
        const canvas = document.createElement("canvas");
        canvas.width = image.width;
        canvas.height = image.height;
        const context = canvas.getContext("2d")!;
        context.drawImage(image, 0, 0);
        return [
          ...new Uint8Array(
            await crypto.subtle.digest(
              "SHA-256",
              context.getImageData(0, 0, canvas.width, canvas.height).data,
            ),
          ),
        ].join(",");
      };
      return (await read(source)) === (await read(published));
    },
    { source: origin + asset.image_url, published: link },
  );
  await samePixels;
  expect((await original.body()).length).toBeGreaterThan(0);
  execFileSync(
    `${root}.venv/bin/python`,
    [`${root}apps/platform/e2e/p10c-stand.py`, "--tick"],
    { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, stdio: "pipe" },
  );
  await expect(
    dialog.getByText(f.statuses.dry_run_ok, { exact: true }),
  ).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({
    path: `${evidence}/factory-confirmed-1440.png`,
    fullPage: true,
  });
  await page.goto(`/editor?sku=${sku.id}`);
  await expect(page.getByText(e.published, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: e.copyLink, exact: true }).click();
  await expect(page.getByText(e.copied, { exact: true })).toBeVisible();
  for (const theme of ["light", "dark"] as const) {
    for (const density of ["compact", "comfort", "spacious"] as const) {
      const response = await page.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: { theme, density },
      });
      expect(response.status()).toBe(200);
      await page.reload();
      await expect(page.getByText(e.published, { exact: true })).toBeVisible();
      expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
      if (theme === "light" && density === "comfort") {
        await page.screenshot({
          path: `${evidence}/editor-light-comfort-1440.png`,
          fullPage: true,
        });
        const prototype = await context.newPage();
        await prototype.goto("/lab/screens/editor?theme=light&density=comfort");
        await expect(
          prototype.locator(".editor-canvas canvas").first(),
        ).toBeVisible();
        await prototype.screenshot({
          path: `${evidence}/p1-editor-light-comfort-1440.png`,
          fullPage: true,
        });
        await prototype.close();
        await page.setViewportSize({ width: 390, height: 844 });
        await page.screenshot({
          path: `${evidence}/editor-light-390.png`,
          fullPage: true,
        });
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        ).toBe(true);
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
    }
  }
  await page.screenshot({
    path: `${evidence}/editor-dark-spacious-1440.png`,
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: `${evidence}/editor-390.png`, fullPage: true });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.screenshot({
    path: `${evidence}/editor-dark-spacious-1920.png`,
    fullPage: true,
  });
  await page.getByRole("button", { name: e.revoke, exact: true }).click();
  await expect(page.getByText(e.revokeNotice, { exact: true })).toBeVisible();
  expect((await request.get(link)).status()).toBe(200);
  await page
    .getByRole("button", { name: e.revokeConfirm, exact: true })
    .click();
  await expect(
    page
      .getByRole("list", { name: e.exports })
      .getByText(e.revoked, { exact: true }),
  ).toBeVisible();
  expect((await request.get(link)).status()).toBe(404);
});

for (const role of ["manager", "designer"]) {
  test(`${role}: publication status and revocation rights`, async ({
    page,
  }) => {
    await login(page, role);
    await page.goto(`/editor?sku=${sku.id}`);
    await expect(page.locator(".p10b-editor")).toBeVisible();
    await expect(page.getByText(e.revoked, { exact: true })).toBeVisible();
    await expect(
      page.getByRole("button", { name: e.revoke, exact: true }),
    ).toHaveCount(0);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  });
}

test("cached editor navigation and export status response budget", async ({
  page,
}) => {
  await login(page, "head");
  await page.goto(`/editor?sku=${sku.id}`);
  await expect(
    page.getByRole("list", { name: e.exports }).locator(".badge").first(),
  ).toBeVisible();
  const started = performance.now();
  const response = await page.request.get(
    `${origin}/api/v3/editor/media/${sku.id}`,
  );
  const responseMs = performance.now() - started;
  expect(response.status()).toBe(200);
  expect(responseMs).toBeLessThan(500);
  await page.getByRole("link", { name: f.title, exact: true }).click();
  await expect(page.locator(".p10-factory")).toBeVisible();
  const cachedMs = await page.evaluate(
    () =>
      new Promise<number>((resolve, reject) => {
        const start = performance.now();
        const timeout = setTimeout(() => {
          observer.disconnect();
          reject(new Error("Cached editor did not render"));
        }, 3000);
        const observer = new MutationObserver(() => {
          if (document.querySelector(".p10c-exports .badge")) {
            observer.disconnect();
            clearTimeout(timeout);
            resolve(performance.now() - start);
          }
        });
        observer.observe(document.body, { childList: true, subtree: true });
        history.back();
      }),
  );
  expect(cachedMs).toBeLessThan(200);
  writeFileSync(
    `${evidence}/timings.json`,
    JSON.stringify(
      { cached_editor_ms: cachedMs, export_status_response_ms: responseMs },
      null,
      2,
    ) + "\n",
  );
});
