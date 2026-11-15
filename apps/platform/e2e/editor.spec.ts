import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { e } from "../src/sections/editor/copy";
import { shell as s } from "../src/i18n/shell";
const origin = process.env.P1089FIX_ORIGIN ?? "http://127.0.0.1:13116";
const evidence = process.env.P1089FIX_EVIDENCE
  ? `${process.env.P1089FIX_EVIDENCE}/P10b/`
  : new URL("../../../docs/platform/reports/P10b-evidence/", import.meta.url)
      .pathname;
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
async function enter(page: Page) {
  await page.getByRole("link", { name: e.title, exact: true }).click();
  await expect(page.locator(".p10b-editor")).toBeVisible();
  await page.getByRole("combobox", { name: e.product, exact: true }).click();
  await page.getByRole("option").first().click();
  await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
}
async function save(page: Page) {
  const response = page.waitForResponse(
    (r) =>
      r.url().includes("/v3/editor/projects") &&
      ["POST", "PUT"].includes(r.request().method()) &&
      !/\/(restore|comments|images|export)$/.test(r.url()),
  );
  await page.getByRole("button", { name: e.save, exact: true }).click();
  const next = await response;
  expect(next.status()).toBeLessThan(300);
  return next.json();
}
async function imageFile(page: Page) {
  const url = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 400;
    const c = canvas.getContext("2d")!;
    c.fillStyle = "white";
    c.fillRect(0, 0, 400, 400);
    c.fillStyle = "seagreen";
    c.fillRect(100, 60, 200, 280);
    return canvas.toDataURL();
  });
  await page
    .getByLabel(e.rights, { exact: true })
    .fill("Синтетическое тестовое изображение P10b, автор SlimTeam");
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v3/editor/assets") && r.request().method() === "POST",
  );
  await page.getByLabel(e.upload, { exact: true }).setInputFiles({
    name: "P10b-test-photo.png",
    mimeType: "image/png",
    buffer: Buffer.from(url.split(",")[1], "base64"),
  });
  expect((await response).status()).toBe(201);
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});
test("designer: template → photo and text → versions → WB / Ozon PNG and JPG", async ({
  page,
}) => {
  const started = Date.now();
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await login(page, "designer");
  await enter(page);
  await choose(page, e.templates, e.templateNames.benefits);
  await page.getByRole("button", { name: "Заголовок", exact: true }).click();
  await page
    .getByLabel(e.text, { exact: true })
    .fill("P10b · карточка за пять минут");
  await page.getByRole("button", { name: e.undo, exact: true }).click();
  await expect(page.getByLabel(e.text, { exact: true })).not.toHaveValue(
    "P10b · карточка за пять минут",
  );
  await page.getByRole("button", { name: e.redo, exact: true }).click();
  await expect(page.getByLabel(e.text, { exact: true })).toHaveValue(
    "P10b · карточка за пять минут",
  );
  await imageFile(page);
  await choose(page, e.format, e.formats[1].label);
  await choose(page, e.format, e.formats[0].label);
  await page
    .getByLabel(e.titleField, { exact: true })
    .fill("P10b · браузерная приёмка");
  const first = await save(page);
  await page.getByRole("button", { name: "Заголовок", exact: true }).click();
  await page.getByLabel(e.text, { exact: true }).fill("Вторая версия P10b");
  const second = await save(page);
  expect(second.version).toBe(first.version + 1);
  await choose(page, e.selectedVersion, new RegExp(`^v${first.version} ·`));
  await page.getByRole("button", { name: e.openVersion, exact: true }).click();
  await page.getByRole("button", { name: "Заголовок", exact: true }).click();
  await expect(page.getByLabel(e.text, { exact: true })).toHaveValue(
    "P10b · карточка за пять минут",
  );
  const restored = page.waitForResponse((r) => r.url().endsWith("/restore"));
  await page.getByRole("button", { name: e.restore, exact: true }).click();
  expect((await restored).status()).toBe(200);
  await page
    .getByLabel(e.comment, { exact: true })
    .fill("P10b: проверены версии и экспорт");
  await page.getByRole("button", { name: e.sendComment, exact: true }).click();
  await expect(
    page.getByText("P10b: проверены версии и экспорт"),
  ).toBeVisible();
  const exports = [];
  for (const [format, encoding] of [
    ["wb", "png"],
    ["ozon_square", "jpeg"],
    ["ozon_portrait", "png"],
    ["ym", "jpeg"],
  ] as const) {
    await choose(
      page,
      e.exportFormat,
      e.formats.find((f) => f.value === format)!.label,
    );
    await choose(page, e.encoding, encoding === "png" ? "PNG" : "JPG");
    const exported = page.waitForResponse((r) => r.url().endsWith("/export"));
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: e.export, exact: true }).click();
    const response = await exported;
    expect(response.status()).toBe(201);
    const asset = await response.json();
    exports.push({ format, encoding, ...asset });
    expect(asset.bytes).toBeLessThanOrEqual(10_000_000);
    const file = await download;
    const path = await file.path();
    const data = readFileSync(path!);
    expect(data.length).toBe(asset.bytes);
    const dimensions = await page.evaluate(
      async ({ mime, data }) => {
        const i = new Image();
        i.src = `data:${mime};base64,${data}`;
        await i.decode();
        return [i.naturalWidth, i.naturalHeight];
      },
      { mime: `image/${encoding}`, data: data.toString("base64") },
    );
    expect(dimensions).toEqual(
      format === "ozon_square" ? [1000, 1000] : [900, 1200],
    );
  }
  writeFileSync(`${evidence}exports.json`, JSON.stringify(exports, null, 2));
  writeFileSync(
    `${evidence}scenario.json`,
    JSON.stringify(
      {
        project_id: first.id,
        sku_id: first.sku_id,
        first_version: first.version,
        edited_version: second.version,
        restored_version: second.version + 1,
        elapsed_seconds: (Date.now() - started) / 1000,
      },
      null,
      2,
    ),
  );
  expect(errors).toEqual([]);
});

for (const role of ["head", "manager", "designer"])
  test(`${role}: live access and permissions`, async ({ page, context }) => {
    await login(page, role);
    await enter(page);
    if (role === "manager") {
      await expect(
        page.getByRole("button", { name: e.save, exact: true }),
      ).toHaveCount(0);
      await expect(
        page.getByRole("button", { name: e.generate, exact: true }),
      ).toBeDisabled();
      const projects = page.getByRole("combobox", {
        name: e.open,
        exact: true,
      });
      await projects.click();
      const option = page
        .getByRole("option", { name: /P10b · браузерная/ })
        .first();
      await option.click();
      await page
        .getByLabel(e.comment, { exact: true })
        .fill("P10b: комментарий менеджера");
      await page
        .getByRole("button", { name: e.sendComment, exact: true })
        .click();
      await expect(page.getByText("P10b: комментарий менеджера")).toBeVisible();
      const workspace = await context.request.get(
        `${origin}/api/v3/editor/projects/missing`,
      );
      expect(workspace.status()).toBe(404);
      const forbidden = await context.request.post(
        `${origin}/api/v3/editor/projects`,
        { headers: { Origin: origin }, data: {} },
      );
      expect(forbidden.status()).toBe(403);
    } else {
      await expect(
        page.getByRole("button", { name: e.save, exact: true }),
      ).toBeVisible();
    }
  });

test("light/dark × 3 densities, P1 pairs 1440/1920/390, cached transition", async ({
  page,
  context,
}) => {
  await login(page, "designer");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs;
  const audits = [];
  try {
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        expect(
          (
            await context.request.put(`${origin}/api/v3/me/prefs`, {
              headers: { Origin: origin },
              data: { ...original, theme, density },
            })
          ).status(),
        ).toBe(200);
        await page.goto("/editor");
        await page
          .getByRole("combobox", { name: e.product, exact: true })
          .click();
        await page.getByRole("option").first().click();
        await expect(page.locator(".p10b-canvas canvas").first()).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        const axe = await new AxeBuilder({ page })
          .include(".p10b-editor")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        audits.push({
          theme,
          density,
          violations: axe.violations.map((v) => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map((n) => n.target),
          })),
        });
        writeFileSync(`${evidence}axe.json`, JSON.stringify(audits, null, 2));
        expect(axe.violations).toEqual([]);
        await page.screenshot({
          path: `${evidence}live-${theme}-${density}-1440.png`,
        });
        if (density === "comfort")
          for (const width of [1920, 390]) {
            await page.setViewportSize({ width, height: 1000 });
            await page.screenshot({
              path: `${evidence}live-${theme}-comfort-${width}.png`,
            });
            expect(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth + 1,
              ),
            ).toBe(true);
          }
        await page.setViewportSize({ width: 1440, height: 1000 });
        if (density === "comfort") {
          const prototype = await context.newPage();
          for (const width of [1440, 1920, 390]) {
            await prototype.setViewportSize({ width, height: 1000 });
            await prototype.goto(
              `/lab/screens/editor?theme=${theme}&density=${density}`,
            );
            await expect(
              prototype.locator(".editor-canvas canvas").first(),
            ).toBeVisible();
            await prototype.screenshot({
              path: `${evidence}p1-${theme}-comfort-${width}.png`,
            });
          }
          await prototype.close();
        }
      }
    await page
      .getByRole("link", { name: s.sections.products, exact: true })
      .click();
    const elapsed = await page.evaluate(
      async () =>
        new Promise<number>((resolve) => {
          const start = performance.now();
          const observer = new MutationObserver(() => {
            if (document.querySelector(".p10b-editor")) {
              observer.disconnect();
              resolve(performance.now() - start);
            }
          });
          observer.observe(document.body, { childList: true, subtree: true });
          (document.querySelector('a[href="/editor"]') as HTMLElement).click();
        }),
    );
    writeFileSync(
      `${evidence}navigation.json`,
      JSON.stringify({ cached_transition_ms: elapsed }, null, 2),
    );
    expect(elapsed).toBeLessThan(200);
  } finally {
    await context.request.put(`${origin}/api/v3/me/prefs`, {
      headers: { Origin: origin },
      data: original,
    });
  }
});

test("AI background: mocked runner queue and result, real project and asset", async ({
  page,
}) => {
  await page.route("**/api/v3/editor/workspace/*", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({ response, json: { ...data, runner_ready: true } });
  });
  await login(page, "designer");
  await enter(page);
  await imageFile(page);
  await save(page);
  const asset = await page
    .locator(".p10b-assets img")
    .first()
    .getAttribute("src");
  const assetId = asset!.split("/").at(-2)!;
  const job = {
    id: "p10b-mock-job",
    status: "queued",
    position: 2,
    progress: "queued",
    asset_id: null,
    error: null,
  };
  await page.route("**/api/v3/editor/projects/*/images", (route) =>
    route.fulfill({ status: 202, json: job }),
  );
  let reads = 0;
  await page.route("**/api/v3/editor/images/p10b-mock-job", (route) => {
    reads++;
    return route.fulfill({
      json:
        reads < 2
          ? job
          : reads < 3
            ? {
                ...job,
                status: "running",
                position: null,
                progress: "generating",
              }
            : {
                ...job,
                status: "done",
                position: null,
                progress: "done",
                asset_id: assetId,
              },
    });
  });
  await page.getByRole("button", { name: e.generate, exact: true }).click();
  await expect(page.getByText(`${e.queued} 2`, { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: e.apply, exact: true }),
  ).toBeVisible({ timeout: 20_000 });
  const before = await page
    .locator('.p10b-layer-list [role="listitem"]')
    .count();
  await page.getByRole("button", { name: e.apply, exact: true }).click();
  await expect(page.locator('.p10b-layer-list [role="listitem"]')).toHaveCount(
    before + 1,
  );
});

test("30 layers: pointer drag and p95 animation frame", async ({ page }) => {
  await login(page, "designer");
  await enter(page);
  const list = page.locator('.p10b-layer-list [role="listitem"]');
  const count = await list.count();
  for (let i = count; i < 30; i++)
    await page
      .getByRole("button", { name: `${e.addLayer}: ${e.addText}`, exact: true })
      .click();
  await expect(list).toHaveCount(30);
  await list.first().locator(".p10b-layer-name").click();
  await page.getByLabel(e.x, { exact: true }).fill("100");
  await page.getByLabel(e.y, { exact: true }).fill("400");
  await page.locator(".p10b-canvas").scrollIntoViewIfNeeded();
  const bounds = await page
    .locator(".p10b-canvas canvas")
    .first()
    .boundingBox();
  expect(bounds).toBeTruthy();
  await page.evaluate(() => {
    const sample = { frames: [] as number[], last: 0, active: true };
    (window as unknown as { p10bFrames: typeof sample }).p10bFrames = sample;
    const tick = (at: number) => {
      if (sample.last) sample.frames.push(at - sample.last);
      sample.last = at;
      if (sample.active) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  const x = bounds!.x + 55,
    y = bounds!.y + 185;
  await page.mouse.move(x, y);
  await page.mouse.down();
  for (let i = 0; i < 60; i++) await page.mouse.move(x + i * 2, y + i * 0.5);
  await page.mouse.up();
  const result = await page.evaluate(() => {
    const s = (
      window as unknown as { p10bFrames: { frames: number[]; active: boolean } }
    ).p10bFrames;
    s.active = false;
    const sorted = s.frames.slice().sort((a, b) => a - b);
    return {
      samples: sorted.length,
      p95: sorted[Math.floor(sorted.length * 0.95)],
      frames: s.frames,
    };
  });
  writeFileSync(`${evidence}performance.json`, JSON.stringify(result, null, 2));
  expect(result.samples).toBeGreaterThan(10);
  expect(result.p95).toBeLessThan(25);
  expect(
    Number(await page.getByLabel(e.x, { exact: true }).inputValue()),
  ).toBeGreaterThan(100);
});
