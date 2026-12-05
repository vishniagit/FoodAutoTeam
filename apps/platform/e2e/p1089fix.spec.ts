import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { f } from "../src/sections/factory/copy";
import { e } from "../src/sections/editor/copy";
import { r } from "../src/sections/reports/copy";
import { t } from "../src/sections/tables/copy";
import { shell as s } from "../src/i18n/shell";
import type { components } from "../src/api/schema";

const origin = "http://127.0.0.1:13112";
const work = "/tmp/codex-P1089fix-work";
const evidence = new URL(
  "../../../docs/platform/reports/P1089fix-evidence/",
  import.meta.url,
).pathname;
const root = new URL("../../../", import.meta.url).pathname;
const product = JSON.parse(
  readFileSync(`${work}/products.json`, "utf8"),
)[0] as { id: string; code: string; name: string };
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const at = l.indexOf("=");
      return [l.slice(0, at), l.slice(at + 1)];
    }),
);
type Prefs = components["schemas"]["Prefs"];
type Action = components["schemas"]["Action-Output"];
mkdirSync(evidence, { recursive: true });

async function login(context: BrowserContext, role = "head") {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: {
        login: `${process.env.P1089FIX_LOGIN_PREFIX ?? "stand"}-${role}`,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
  return (await (await context.request.get(`${origin}/api/v3/me`)).json())
    .prefs as Prefs;
}
async function prefs(context: BrowserContext, value: Prefs) {
  expect(
    (
      await context.request.put(`${origin}/api/v3/me/prefs`, {
        headers: { Origin: origin },
        data: value,
      })
    ).status(),
  ).toBe(200);
}
async function choose(page: Page, label: string, option: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}
async function step(page: Page, index: number) {
  await page.locator(".factory-steps button").nth(index).click();
}
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});

test("factory → template with own photo → WB export → return → card_media dry run", async ({
  page,
  context,
}) => {
  const original = await login(context);
  try {
    await prefs(context, {
      ...original,
      theme: "light",
      density: "comfort",
      collapsed: false,
    });
    await page.goto(`/factory?sku=${product.id}`);
    await expect(page.locator(".factory-heading")).toBeVisible();
    for (const label of ["Ozon", "Яндекс Маркет"]) {
      const checkbox = page.getByRole("checkbox", { name: label, exact: true });
      if (await checkbox.isChecked()) await checkbox.click();
    }
    await step(page, 1);
    await page
      .getByLabel("Состав (fixture) *", { exact: true })
      .fill(product.name);
    await page
      .getByLabel("Масса нетто (fixture) *", { exact: true })
      .fill("100");
    await step(page, 2);
    await page.getByRole("link", { name: f.editor, exact: true }).click();
    await expect(page).toHaveURL(/\/editor\?sku=.+&return=/);
    await expect(
      page.locator('.p10b-canvas[data-fonts-ready="true"] canvas').first(),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: e.back, exact: true }),
    ).toBeVisible();
    await expect(
      page
        .locator(".p10b-layer-name")
        .filter({ has: page.locator("svg.lucide-image") }),
    ).not.toHaveCount(0);
    await choose(page, e.templates, e.templateNames.benefits);
    await page.evaluate(() => {
      const saved = CanvasRenderingContext2D.prototype.fillText;
      (window as unknown as { renderedText: string[] }).renderedText = [];
      CanvasRenderingContext2D.prototype.fillText = function (text, ...args) {
        (window as unknown as { renderedText: string[] }).renderedText.push(
          text,
        );
        return saved.call(this, text, ...args);
      };
    });
    const phrase = "Уточните состав и пищевую ценность по этикетке";
    await page
      .getByRole("button", { name: "Преимущество 1", exact: true })
      .click();
    await page.getByLabel(e.text, { exact: true }).fill(phrase);
    await expect
      .poll(() =>
        page.evaluate(
          (text) =>
            (
              window as unknown as { renderedText: string[] }
            ).renderedText.includes(text),
          phrase,
        ),
      )
      .toBe(true);
    await page
      .locator(".p10b-canvas")
      .screenshot({ path: `${evidence}canvas-russian-1440.png` });
    await page
      .getByLabel(e.titleField, { exact: true })
      .fill("P1089fix · экспорт WB");
    const response = page.waitForResponse(
      (res) =>
        res.url().endsWith("/export") && res.request().method() === "POST",
    );
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: e.export, exact: true }).click();
    const exported = await response;
    expect(exported.status()).toBe(201);
    const asset = await exported.json();
    await (await download).saveAs(`${evidence}export-russian-900.png`);
    expect([asset.width, asset.height, asset.format, asset.encoding]).toEqual([
      900,
      1200,
      "wb",
      "png",
    ]);
    await page.getByRole("link", { name: e.back, exact: true }).click();
    await expect(page.locator(".factory-steps li").nth(2)).toHaveAttribute(
      "aria-current",
      "step",
    );
    const row = page
      .getByRole("region", { name: f.exports })
      .locator(".p10-export")
      .filter({ has: page.locator(`img[src="${asset.image_url}"]`) });
    await expect(row).toContainText("900 × 1200");
    await row
      .getByRole("button", { name: f.addPhoto, exact: true })
      .first()
      .click();
    await expect(
      page.locator(`.p10-photos img[src="${asset.image_url}"]`),
    ).toBeVisible();
    await page.screenshot({ path: `${evidence}factory-export-1440.png` });
    await step(page, 3);
    await page.getByRole("button", { name: f.validate, exact: true }).click();
    await expect(page.locator(".validation-list")).toContainText(f.valid);
    await expect(page.locator(".validation-list")).toContainText(f.publication);
    await page.getByRole("checkbox", { name: f.reviewed, exact: true }).click();
    await step(page, 4);
    const prepared = page.waitForResponse(
      (res) =>
        res.url().endsWith("/v3/actions") && res.request().method() === "POST",
    );
    await page.getByRole("button", { name: f.prepare, exact: true }).click();
    const batch = (await (await prepared).json()) as { items: Action[] };
    const media = batch.items.find((a) => a.kind === "card_media");
    expect(media).toBeDefined();
    expect(media!.preview.validation_errors).toEqual([]);
    expect(media!.preview.validation_warnings).toContain(f.publication);
    // Open and confirm exactly the media draft through its ordinary UI.
    await page
      .getByRole("button", { name: `WB · ${f.open}`, exact: true })
      .nth(batch.items.findIndex((a) => a.id === media!.id))
      .click();
    await expect(page.getByRole("dialog")).toContainText(f.publication);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: f.confirm, exact: true })
      .click();
    await expect(page.getByRole("dialog")).toContainText(f.statuses.confirmed);
    const result = JSON.parse(
      execFileSync(
        `${root}.venv/bin/python`,
        [`${root}apps/platform/e2e/p1089fix-stand.py`, "--dry-run", media!.id],
        {
          cwd: root,
          env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
          encoding: "utf8",
        },
      ),
    );
    expect(result).toMatchObject({
      status: "dry_run_ok",
      external_requests: 0,
      reason: f.publication,
    });
    await expect(page.getByRole("dialog")).toContainText(f.statuses.dry_run_ok);
    await page.screenshot({ path: `${evidence}factory-dry-run-1440.png` });
    writeFileSync(
      `${evidence}scenario.json`,
      JSON.stringify(
        {
          sku_id: product.id,
          asset_id: asset.id,
          format: asset.format,
          width: asset.width,
          height: asset.height,
          bytes: asset.bytes,
          rendered_phrase: phrase,
          ...result,
        },
        null,
        2,
      ),
    );
  } finally {
    await prefs(context, original);
  }
});

test("a real product without photos offers upload and rejects an external return", async ({
  page,
  context,
}) => {
  await login(context);
  const catalog = await (
    await context.request.get(`${origin}/api/v3/factory/products?limit=100`)
  ).json();
  let empty = "";
  for (const candidate of catalog.items.filter(
    (p: { photo_url: string | null }) => !p.photo_url,
  )) {
    const detail = await (
      await context.request.get(
        `${origin}/api/v3/factory/products/${candidate.id}`,
      )
    ).json();
    const workspace = await (
      await context.request.get(
        `${origin}/api/v3/editor/workspace/${candidate.id}`,
      )
    ).json();
    if (!detail.photo_url && !workspace.assets.length) {
      empty = candidate.id;
      break;
    }
  }
  expect(empty).not.toBe("");
  await page.goto(
    `/editor?${new URLSearchParams({ sku: empty, return: "https://outside.invalid/" })}`,
  );
  await expect(page.getByText(e.noPhoto, { exact: true })).toBeVisible();
  await expect(
    page.getByRole("link", { name: e.back, exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: e.addPhoto, exact: true }).click();
  await expect(page.getByLabel(e.rights, { exact: true })).toBeFocused();
});

test("P1 pairs, Russian canvas, navigation groups, numeric grid, responsive and axe matrix", async ({
  page,
  context,
}) => {
  const original = await login(context);
  const tableResponse = await context.request.post(`${origin}/api/v3/tables`, {
    headers: { Origin: origin },
    data: {
      name: "P1089fix · типографика чисел",
      description: "Приёмка числовой сетки",
    },
  });
  expect(tableResponse.status()).toBe(201);
  const table = await tableResponse.json();
  const audits: unknown[] = [];
  try {
    for (const [position, column] of [
      { key: "product", title: "Товар", type: "text" },
      { key: "cost", title: "Себестоимость", type: "money" },
      { key: "quantity", title: "Количество", type: "number" },
    ].entries()) {
      expect(
        (
          await context.request.post(
            `${origin}/api/v3/tables/${table.id}/columns`,
            { headers: { Origin: origin }, data: { ...column, position } },
          )
        ).status(),
      ).toBe(201);
    }
    expect(
      (
        await context.request.post(`${origin}/api/v3/tables/${table.id}/rows`, {
          headers: { Origin: origin },
          data: {
            rows: [
              {
                cells: {
                  product: product.name,
                  cost: 123456,
                  quantity: "1111.11",
                },
              },
              {
                cells: {
                  product: "Упаковка",
                  cost: 888888,
                  quantity: "8888.88",
                },
              },
            ],
          },
        })
      ).status(),
    ).toBe(201);
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          collapsed: false,
          open_tabs: [],
        });
        for (const section of ["editor", "reports", "tables"] as const) {
          await page.goto(
            section === "editor"
              ? `/editor?sku=${product.id}`
              : section === "tables"
                ? `/tables/${table.id}`
                : "/reports",
          );
          if (section === "reports") {
            await page
              .getByRole("button", { name: r.new, exact: true })
              .click();
            await expect(page.getByTestId("report-result")).toBeVisible();
            await expect(
              page.getByRole("combobox", { name: r.compare, exact: true }),
            ).toHaveCount(1);
            await expect(
              page.getByRole("combobox").filter({ hasText: r.none }),
            ).toHaveCount(1);
          } else
            await expect(
              page
                .locator(
                  section === "editor"
                    ? ".p10b-canvas canvas"
                    : ".p89-grid canvas",
                )
                .first(),
            ).toBeVisible();
          await page.evaluate(() => document.fonts.ready);
          const audit = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          audits.push({
            section,
            theme,
            density,
            violations: audit.violations,
          });
          writeFileSync(`${evidence}axe.json`, JSON.stringify(audits, null, 2));
          expect(audit.violations).toEqual([]);
          if (theme === "light" && density === "comfort") {
            if (section === "tables") {
              const toolbar = page.locator(".p1089-table-toolbar");
              await expect(
                toolbar.getByRole("button", { name: t.addRow, exact: true }),
              ).toBeVisible();
              await toolbar
                .getByRole("button", { name: t.actions, exact: true })
                .click();
              for (const name of [t.rename, t.history, t.export, t.finance])
                await expect(
                  page.getByRole("menuitem", { name, exact: true }),
                ).toBeVisible();
              await page.keyboard.press("Escape");
            }
            await page.screenshot({
              path: `${evidence}live-${section}-light-comfort-1440.png`,
            });
            if (section === "editor") {
              await page.locator(".sidebar").screenshot({
                path: `${evidence}live-navigation-light-comfort-1440.png`,
              });
              const boxes = await page
                .locator(".p10b-actions > *")
                .evaluateAll((els) =>
                  els.map((el) => el.getBoundingClientRect().y),
                );
              expect(Math.max(...boxes) - Math.min(...boxes)).toBeLessThan(32);
            }
            const prototype = await context.newPage();
            await prototype.goto(
              `/lab/screens/${section}?theme=light&density=comfort&direction=a&accent=green`,
            );
            await expect(prototype.locator("main")).toBeVisible();
            await prototype.evaluate(() => document.fonts.ready);
            await prototype.waitForTimeout(400);
            await prototype.screenshot({
              path: `${evidence}p1-${section}-light-comfort-1440.png`,
            });
            if (section === "editor")
              await prototype.locator(".sidebar").screenshot({
                path: `${evidence}p1-navigation-light-comfort-1440.png`,
              });
            await prototype.close();
            await page.setViewportSize({ width: 390, height: 1000 });
            await page.screenshot({
              path: `${evidence}live-${section}-light-comfort-390.png`,
            });
            expect(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth + 1,
              ),
            ).toBe(true);
            await page.setViewportSize({ width: 1440, height: 1000 });
          }
          if (
            theme === "dark" &&
            density === "spacious" &&
            section === "editor"
          ) {
            await page.setViewportSize({ width: 1920, height: 1000 });
            await page.screenshot({
              path: `${evidence}live-editor-dark-spacious-1920.png`,
            });
            const prototype = await context.newPage();
            await prototype.setViewportSize({ width: 1920, height: 1000 });
            await prototype.goto(
              "/lab/screens/editor?theme=dark&density=spacious&direction=a&accent=green",
            );
            await expect(prototype.locator("canvas").first()).toBeVisible();
            await prototype.screenshot({
              path: `${evidence}p1-editor-dark-spacious-1920.png`,
            });
            await prototype.close();
            await page.setViewportSize({ width: 1440, height: 1000 });
          }
        }
      }
    await expect(page.locator(".live-nav-group-label")).toHaveText(
      Object.values(s.navigationGroups),
    );
    const numeric = await page.evaluate(async () => {
      await document.fonts.load('400 14px "Inter Tabular"');
      const ctx = document.createElement("canvas").getContext("2d")!;
      ctx.font = '14px "Inter Tabular"';
      return {
        one: ctx.measureText("111111").width,
        eight: ctx.measureText("888888").width,
      };
    });
    expect(numeric.one).toBeCloseTo(numeric.eight, 1);
    writeFileSync(`${evidence}numeric.json`, JSON.stringify(numeric, null, 2));
  } finally {
    const current = await (
      await context.request.get(`${origin}/api/v3/tables/${table.id}`)
    ).json();
    await context.request.delete(`${origin}/api/v3/tables/${table.id}`, {
      headers: { Origin: origin },
      data: { version: current.version },
    });
    await prefs(context, original);
  }
});
