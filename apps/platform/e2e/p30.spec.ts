import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { photoCopy as t } from "../src/sections/editor/photo-copy";
import {
  photoHref,
  PHOTOCRAFT_CHANNEL,
} from "../src/sections/editor/photo-image";
const work = "/tmp/codex-P30-work";
const outputName = `Результат PhotoCraft P30 ${Date.now()}`;
const fixture = JSON.parse(readFileSync(`${work}/fixture.json`, "utf8")) as {
  sku: string;
  asset: string;
  png: string;
  accounts: Record<string, { login: string; password: string }>;
};
const evidence = new URL(
  "../../../docs/platform/reports/P30-evidence/",
  import.meta.url,
).pathname;
mkdirSync(evidence, { recursive: true });
async function login(page: Page, role = "designer") {
  const response = await page.request.post("/api/auth/local/login", {
    headers: { origin: "http://127.0.0.1:13166" },
    data: fixture.accounts[role],
  });
  expect(response.status()).toBe(200);
}
async function exportFromFrame(page: Page) {
  const frame = page
    .frames()
    .find((frame) => frame.url().includes("/vendor/photocraft/index.html"))!;
  await frame.evaluate(
    ({ png, channel }) => {
      const state = window as typeof window & { p30DocumentId?: string };
      if (!state.p30DocumentId)
        throw Error("No open message was delivered to real iframe");
      const bytes = Uint8Array.from(atob(png.split(",")[1]), (c) =>
        c.charCodeAt(0),
      ).buffer;
      parent.postMessage(
        {
          channel,
          type: "export",
          documentId: state.p30DocumentId,
          mime: "image/png",
          bytes,
        },
        location.origin,
        [bytes],
      );
    },
    { png: fixture.png, channel: PHOTOCRAFT_CHANNEL },
  );
}
test.beforeEach(async ({ context, page }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "localhost"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
  await page.route("**/api/v3/me", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({
      response,
      json: {
        ...body,
        prefs: {
          ...body.prefs,
          onboarding: { dismissed: true },
          help_progress: {
            "shell-v1": "skipped",
            "editor-v1": "skipped",
            "products-v1": "skipped",
            "factory-v1": "skipped",
          },
        },
      },
    });
  });
  await page.addInitScript(() => {
    window.addEventListener("message", (event) => {
      if (
        event.data?.channel === "foodautoteam.photocraft.v1" &&
        event.data.type === "open"
      )
        (window as typeof window & { p30DocumentId?: string }).p30DocumentId =
          event.data.documentId;
    });
  });
});

test("product photo → real PhotoCraft ready/delivered → export → save → product, layout and factory media", async ({
  page,
}) => {
  await login(page);
  await page.goto(`/products/${fixture.sku}?tab=media`);
  await expect(
    page.getByRole("heading", { name: t.library, exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: t.edit })).toHaveCount(8);
  await page.getByRole("button", { name: t.edit }).first().click();
  await expect(page.getByText(t.ready, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.get("asset")).toBeTruthy();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.screenshot({ path: `${evidence}platform-photo-${width}.png` });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  const unload = page.waitForEvent("dialog").then((dialog) => dialog.accept());
  await page.reload();
  await unload;
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  const canvas = page.frameLocator("iframe").locator("canvas");
  // Pinned 0.9.0 draws its menus in a canvas; their labels have no DOM nodes.
  await canvas.click({ position: { x: 57, y: 15 } });
  await page.waitForTimeout(250);
  await canvas.hover({ position: { x: 120, y: 385 } });
  await page.waitForTimeout(250);
  await canvas.click({ position: { x: 390, y: 385 } });
  await expect(page.getByAltText(t.resultAlt)).toBeVisible();
  await page.getByLabel(t.name, { exact: true }).fill(outputName);
  await page
    .getByLabel(t.rights, { exact: true })
    .fill("Синтетический исходник для проверки P30");
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/design/assets") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: t.save, exact: true }).click();
  const saved = await response;
  expect(saved.status()).toBe(201);
  const asset = (await saved.json()) as { id: string };
  await expect(
    page.getByRole("button", { name: t.saved, exact: true }),
  ).toBeDisabled();
  await page.screenshot({ path: `${evidence}platform-saved-1440.png` });
  await page.getByRole("button", { name: t.libraryLink }).click();
  await expect(
    page
      .locator(".p23-route:not([hidden]) .photo-gallery")
      .getByText(outputName),
  ).toBeVisible();
  const workspace = (await (
    await page.request.get(`/api/v3/editor/workspace/${fixture.sku}`)
  ).json()) as { assets: { id: string }[] };
  const media = (await (
    await page.request.get(`/api/v3/editor/media/${fixture.sku}`)
  ).json()) as { id: string }[];
  expect(workspace.assets.some((a) => a.id === asset.id)).toBe(true);
  expect(media.some((a) => a.id === asset.id)).toBe(true);
  await page.goto(`/editor?sku=${fixture.sku}`);
  await expect(
    page
      .locator(".p10b-assets")
      .getByRole("button", { name: new RegExp(outputName) }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.photo, exact: true }).click();
  await expect(
    page.getByRole("heading", { name: t.title, exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: t.layout, exact: true }).click();
  const cachedTransition = await page.evaluate(
    async ({ photo, title }) => {
      const started = performance.now();
      const button = [
        ...document.querySelectorAll<HTMLButtonElement>(
          ".p23-route:not([hidden]) .photo-modes button",
        ),
      ].find((button) => button.textContent === photo)!;
      button.click();
      while (
        ![...document.querySelectorAll(".p23-route:not([hidden]) h1")].some(
          (h) => h.textContent === title,
        )
      ) {
        if (performance.now() - started > 1000)
          throw Error("Cached editor did not appear");
        await new Promise(requestAnimationFrame);
      }
      return performance.now() - started;
    },
    { photo: t.photo, title: t.title },
  );
  writeFileSync(
    `${evidence}cache-timing.json`,
    JSON.stringify({ milliseconds: cachedTransition, budget: 200 }, null, 2),
  );
  expect(cachedTransition).toBeLessThan(200);
  // The existing P10b template also has its own beforeunload guard.
  page.on('dialog', dialog => dialog.accept());
  await page.goto(`/factory?sku=${fixture.sku}&step=3`);
  page.removeAllListeners('dialog');
  await expect(
    page.getByRole("link", { name: t.open, exact: true }),
  ).toHaveAttribute("href", photoHref(fixture.sku));
  await expect(
    page.locator(".p10-export").getByText(outputName, { exact: true }),
  ).toBeVisible();
  writeFileSync(
    `${evidence}lifecycle.json`,
    JSON.stringify(
      {
        real_wasm: true,
        ready: true,
        delivered: true,
        export_method:
          "Native canvas menu: File → Export → Quick Export as PNG; pinned foodautoteam bridge intercepted the download",
        created: true,
        product_media: true,
        layout_media: true,
        factory_media: true,
      },
      null,
      2,
    ),
  );
});

test("manager can edit an uploaded photo but cannot save; original design API remains forbidden", async ({
  page,
}) => {
  await login(page, "manager");
  await page.goto(photoHref(fixture.sku));
  await expect(page.getByText(t.readonly, { exact: true })).toBeVisible();
  expect(
    (
      await page.request.get(`/api/v3/design/assets?sku_id=${fixture.sku}`)
    ).status(),
  ).toBe(403);
  await page
    .getByLabel(t.upload, { exact: true })
    .setInputFiles(`${work}/source.png`);
  await page.getByRole("button", { name: t.open, exact: true }).click();
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await exportFromFrame(page);
  await page.getByLabel(t.name, { exact: true }).fill("Нет права записи");
  await page.getByLabel(t.rights, { exact: true }).fill("Тестовый исходник");
  await expect(
    page.getByRole("button", { name: t.save, exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByText(t.readonly, { exact: true }).last(),
  ).toBeVisible();
  const denied = await page.request.post("/api/v3/design/assets", {
    data: {
      sku_id: fixture.sku,
      name: "Запрещено",
      rights: "Тестовый исходник",
      png: fixture.png,
    },
  });
  expect(denied.status()).toBe(403);
  await page.screenshot({ path: `${evidence}platform-manager-readonly.png` });
});

test("pagination, manual result, reload/SPA protection, missing installation, CSP and precache", async ({
  page,
}) => {
  await login(page, "head");
  await page.goto(photoHref(fixture.sku));
  await expect(page.locator(".photo-thumbnail")).toHaveCount(8);
  await page.getByRole("button", { name: t.next, exact: true }).click();
  await expect(page.locator(".photo-thumbnail").first()).toBeVisible();
  expect(await page.locator(".photo-thumbnail").count()).toBeLessThan(8);
  await page
    .getByLabel(t.upload, { exact: true })
    .setInputFiles(`${work}/source.png`);
  await page.getByRole("button", { name: t.open, exact: true }).click();
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await page.getByRole("button", { name: t.result, exact: true }).click();
  await page
    .getByLabel(t.manual, { exact: true })
    .setInputFiles(`${work}/source.png`);
  await expect(page.getByAltText(t.resultAlt)).toBeVisible();
  let dialogs = 0;
  page.on("dialog", async (dialog) => {
    dialogs++;
    await dialog.dismiss();
  });
  await page
    .locator('a[href="/products"]')
    .first()
    .evaluate((el) => (el as HTMLAnchorElement).click());
  await expect.poll(() => dialogs).toBe(1);
  expect(page.url()).toContain("mode=photo");
  page.removeAllListeners("dialog");
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: t.close, exact: true }).click();
  await page.route("**/vendor/photocraft/availability.json", (route) =>
    route.fulfill({ json: { available: false } }),
  );
  await page.reload();
  await expect(page.getByRole("heading", { name: t.missing })).toBeVisible();
  await expect(page.getByText(t.admin, { exact: true })).toBeVisible();
  for (const path of ["/editor", "/vendor/photocraft/index.html"]) {
    const response = await page.request.get(`http://127.0.0.1:13167${path}`);
    expect(response.headers()["x-frame-options"]).toBe(
      path === "/editor" ? "DENY" : "SAMEORIGIN",
    );
    expect(response.headers()["content-security-policy"]).toContain(
      path === "/editor" ? "frame-ancestors 'none'" : "'wasm-unsafe-eval'",
    );
  }
  const sw = readFileSync(`${work}/dist/sw.js`, "utf8");
  expect(sw).not.toContain("photocraft-web-");
  expect(sw).not.toContain("availability.json");
});

test("light/dark, three densities and three widths: editor and native workspace accessibility", async ({
  page,
}) => {
  await login(page);
  const violations: unknown[] = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"]) {
      await page.route("**/api/v3/me", async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        await route.fulfill({
          response,
          json: {
            ...body,
            prefs: {
              ...body.prefs,
              theme,
              density,
              onboarding: { dismissed: true },
              help_progress: {
                "shell-v1": "skipped",
                "editor-v1": "skipped",
                "products-v1": "skipped",
                "factory-v1": "skipped",
              },
            },
          },
        });
      });
      for (const width of [1440, 1920, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.goto(photoHref(fixture.sku));
        await expect(
          page.getByRole("heading", { name: t.library }),
        ).toBeVisible();
        await expect(page.locator(".photo-thumbnail").first()).toBeVisible();
        const result = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        violations.push(
          ...result.violations.map((v) => ({
            theme,
            density,
            width,
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
        );
        if (density === "comfort")
          await page.screenshot({
            path: `${evidence}platform-picker-${theme}-${width}.png`,
            fullPage: true,
          });
      }
      await page.unroute("**/api/v3/me");
    }
  writeFileSync(`${evidence}axe.json`, JSON.stringify(violations, null, 2));
  expect(violations).toEqual([]);
});

test("45 second recovery, fullscreen, reopening the same asset and workspace axe outside iframe", async ({
  page,
}) => {
  await login(page);
  await page.clock.install();
  await page.route("**/*.wasm", (route) => route.abort());
  await page.goto(photoHref(fixture.sku, fixture.asset));
  await expect(page.locator("iframe")).toBeVisible();
  await page.clock.fastForward(45_001);
  await expect(page.getByRole("alert")).toContainText(t.slow);
  await page.unroute("**/*.wasm");
  await page.getByRole("button", { name: t.restart, exact: true }).click();
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await page.getByRole("button", { name: t.fullscreen, exact: true }).click();
  await expect
    .poll(() => page.evaluate(() => document.fullscreenElement?.className))
    .toBe("photo-stage");
  await page.evaluate(() => document.exitFullscreen());
  const violations: unknown[] = [];
  for (const theme of ["light", "dark"])
    for (const density of ["comfort", "compact", "spacious"])
      for (const width of [1440, 1920, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.evaluate(
          ({ theme, density }) => {
            document.documentElement.dataset.theme = theme;
            document.documentElement.dataset.density = density;
          },
          { theme, density },
        );
        await page.waitForTimeout(300); // Let the shared theme transition finish before contrast sampling.
        const result = await new AxeBuilder({ page })
          .exclude("iframe")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        violations.push(
          ...result.violations.map((v) => ({
            theme,
            density,
            width,
            id: v.id,
            nodes: v.nodes.map((n) => n.target),
          })),
        );
      }
  writeFileSync(
    `${evidence}axe-workspace.json`,
    JSON.stringify(violations, null, 2),
  );
  expect(violations).toEqual([]);
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: t.close, exact: true }).click();
  await page
    .getByRole("button", { name: t.selected + "Исходное фото", exact: true })
    .click();
  await page.getByRole("button", { name: t.open, exact: true }).click();
  await expect(page.getByText(t.delivered, { exact: true })).toBeVisible({
    timeout: 60_000,
  });
});
