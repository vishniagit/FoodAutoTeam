import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { t } from "../src/sections/tables/copy";
import { shell as s } from "../src/i18n/shell";
const base = process.env.P26_BASE_URL ?? "http://127.0.0.1:13136",
  evidence = resolve(
    process.env.P26_EVIDENCE_DIR ?? "../../docs/platform/reports/P26-evidence",
  );
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const n = l.indexOf("=");
      return [l.slice(0, n), l.slice(n + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role = "head") {
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const response = await context.request.post(base + "/api/auth/local/login", {
    headers: { Origin: base },
    data: {
      login: "stand-" + role,
      password: accounts["STAND_" + role.toUpperCase() + "_PASSWORD"],
    },
  });
  expect(response.status()).toBe(200);
  const me = await (await context.request.get(base + "/api/v3/me")).json();
  const prefs = await context.request.put(base + "/api/v3/me/prefs", {
    headers: { Origin: base },
    data: { ...me.prefs, collapsed: false, theme: "light", density: "comfort" },
  });
  expect(prefs.status()).toBe(200);
}
async function choose(page: Page, name: string, option: string) {
  await page.getByRole("combobox", { name, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}
async function resetView(context: BrowserContext) {
  const detail = await (
    await context.request.get(base + "/api/v3/tables/p26-adaptive")
  ).json();
  const view = detail.views[0];
  const result = await context.request.patch(
    `${base}/api/v3/tables/p26-adaptive/views/${view.id}`,
    {
      headers: { Origin: base },
      data: {
        name: "Рабочий вид",
        kind: "grid",
        filters: [],
        sorts: [],
        group_by: null,
        hidden_columns: detail.columns
          .slice(6)
          .map((c: { key: string }) => c.key),
        column_widths: {},
        layout: {},
        version: view.version,
      },
    },
  );
  expect(result.status()).toBe(200);
}
async function table(page: Page) {
  await page.goto("/tables/p26-adaptive");
  await expect(page.getByTestId("table-viewport")).toBeVisible();
  await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}
async function tools(page: Page) {
  if (page.viewportSize()!.width < 720) {
    await expect(page.locator(".p26-screen > .p26-layout-toolbar")).toHaveCount(
      0,
    );
  }
  if (await page.getByRole("button", { name: t.fit, exact: true }).isVisible())
    return false;
  await page.getByRole("button", { name: t.actions, exact: true }).click();
  await page.getByRole("menuitem", { name: t.adapt, exact: true }).click();
  return true;
}
async function narrowView(page: Page, value: string) {
  const sheet = await tools(page);
  await choose(page, t.narrowView, value);
  if (sheet) await close(page);
}
async function config(page: Page) {
  await page
    .getByRole("button", { name: t.columns, exact: true })
    .first()
    .click();
}
async function close(page: Page) {
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
}
async function saved(page: Page) {
  await expect
    .poll(async () => {
      const detail = await (
        await page.request.get(base + "/api/v3/tables/p26-adaptive")
      ).json();
      return detail.views[0]?.layout;
    })
    .not.toBeUndefined();
  await page.waitForTimeout(650);
}
async function shot(page: Page, name: string) {
  await page.mouse.move(0, 0);
  await page
    .locator("[data-sonner-toast] [data-close-button]")
    .evaluateAll((buttons) =>
      buttons.forEach((button) => (button as HTMLButtonElement).click()),
    );
  await page.waitForTimeout(250);
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    )
    .toBe(true);
  await page.screenshot({
    path: `${evidence}/${name}.png`,
    animations: "disabled",
  });
}
test.beforeAll(() => mkdirSync(evidence, { recursive: true }));
test("three stand roles: adaptive table and original write access", async ({
  browser,
}) => {
  const checks = [];
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext();
    await login(context, role);
    const page = await context.newPage();
    await table(page);
    await expect(
      page.getByRole("button", { name: t.addRow, exact: true }),
    ).toBeVisible();
    const started = performance.now();
    const response = await context.request.get(
      base + "/api/v3/tables/p26-adaptive/summary?group_by=status",
    );
    expect(response.status()).toBe(200);
    expect((await response.json()).count).toBe(10000);
    checks.push({
      role,
      summary_ms: performance.now() - started,
      status: response.status(),
    });
    const source = await context.request.post(
      base + "/api/v3/tables/system:products/views",
      { headers: { Origin: base }, data: { name: "P26" } },
    );
    expect(source.status()).toBe(403);
    await context.close();
  }
  writeFileSync(evidence + "/roles.json", JSON.stringify(checks, null, 2));
});
test("settings, editor, grouping, dimensions, axe and persisted view", async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(context);
  await resetView(context);
  await table(page);
  await page.getByRole("button", { name: t.fit, exact: true }).click();
  await config(page);
  await choose(page, t.rowDensity, t.highRows);
  await page.getByLabel(t.freeze, { exact: true }).fill("2");
  await choose(page, t.summary, t.sum);
  await page.getByLabel(`${t.wrap}: Название`, { exact: true }).check();
  await page.getByLabel(t.zoom, { exact: true }).fill("110");
  await page
    .getByRole("button", { name: `${t.moveDown}: Название`, exact: true })
    .click();
  await page.getByLabel(t.columnSearch, { exact: true }).fill("Дата");
  await page.getByRole("checkbox", { name: "Дата", exact: true }).uncheck();
  await close(page);
  await saved(page);
  await page.reload();
  await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
  await config(page);
  await expect(page.getByLabel(t.freeze, { exact: true })).toHaveValue("2");
  await expect(page.getByLabel(t.zoom, { exact: true })).toHaveValue("110");
  await expect(
    page.getByLabel(`${t.wrap}: Название`, { exact: true }),
  ).toBeChecked();
  await expect(
    page.getByRole("checkbox", { name: "Дата", exact: true }),
  ).not.toBeChecked();
  await close(page);
  // The grid's native boundary double-click must persist the resized column.
  const canvas = page.locator(".p89-grid canvas").first();
  const before = await (
    await context.request.get(base + "/api/v3/tables/p26-adaptive")
  ).json();
  const boundary = (44 + before.views[0].column_widths.code) * 1.1;
  await canvas.dblclick({ position: { x: boundary, y: 20 }, force: true });
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(base + "/api/v3/tables/p26-adaptive")
          ).json()
        ).views[0].layout.width_mode,
    )
    .toBe("manual");
  const auto = await (
    await context.request.get(base + "/api/v3/tables/p26-adaptive")
  ).json();
  const autoWidth = auto.views[0].column_widths.code;
  expect(autoWidth).not.toBe(before.views[0].column_widths.code);
  const box = (await canvas.boundingBox())!;
  const edge = box.x + (44 + autoWidth) * 1.1;
  await page.mouse.move(edge, box.y + 20);
  await page.mouse.down();
  await page.mouse.move(edge + 80, box.y + 20, { steps: 8 });
  await page.mouse.up();
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(base + "/api/v3/tables/p26-adaptive")
          ).json()
        ).views[0].column_widths.code,
    )
    .toBeGreaterThan(autoWidth);
  // Restore all important columns, standard scale and a readable density.
  await choose(page, t.preset, t.fullPreset);
  await config(page);
  await page
    .getByRole("button", { name: t.importantOnly, exact: true })
    .click();
  await close(page);
  await page.locator(".p89-view-settings > summary").click();
  await choose(page, t.group, "Статус");
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(
              base + "/api/v3/tables/p26-adaptive/summary?group_by=status",
            )
          ).json()
        ).groups.length,
    )
    .toBe(3);
  await page.locator(".p89-view-settings > summary").click();
  await expect(page.getByTestId("table-viewport")).toHaveAttribute(
    "data-group-count",
    "3",
  );
  await canvas.click({ position: { x: 150, y: 60 }, force: true });
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(base + "/api/v3/tables/p26-adaptive")
          ).json()
        ).views[0].layout.collapsed_groups.length,
    )
    .toBe(1);
  await page.reload();
  const persisted = await (
    await context.request.get(base + "/api/v3/tables/p26-adaptive")
  ).json();
  expect(persisted.views[0].layout.collapsed_groups.length).toBe(1);
  await page.locator(".p89-view-settings > summary").click();
  await choose(page, t.group, t.noGroup);
  await page.locator(".p89-view-settings > summary").click();
  await page.getByRole("button", { name: t.fullscreen, exact: true }).click();
  await expect(page.locator(".p26-fullscreen")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".p26-fullscreen")).toHaveCount(0);
  // ResizeObserver follows both shell panels and viewport changes.
  const geometry: unknown[] = [];
  for (const mode of ["fit", "content"] as const) {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("button", {
        name: mode === "fit" ? t.fit : t.contentWidth,
        exact: true,
      })
      .click();
    for (const width of [1280, 1440, 1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await shot(page, `${mode}-${width}`);
      const plain = await page.getByTestId("table-viewport").boundingBox();
      if (plain!.width >= 720)
        await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
      await page.getByRole("button", { name: s.inspect, exact: true }).click();
      await expect(page.locator(".inspector")).toBeVisible();
      await shot(page, `${mode}-${width}-inspector`);
      const inspector = await page.getByTestId("table-viewport").boundingBox();
      if (width === 1440) {
        expect(inspector!.width).toBeGreaterThanOrEqual(720);
        await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
        await expect(page.locator(".p26-row-cards")).toHaveCount(0);
      }
      geometry.push({ mode, width, plain, inspector });
      await page
        .locator(".inspector")
        .getByRole("button", { name: "Закрыть", exact: true })
        .click();
    }
  }
  writeFileSync(evidence + "/geometry.json", JSON.stringify(geometry, null, 2));
  await expect(
    page.locator(".p1089-table-toolbar").getByRole("button"),
  ).toHaveCount(2);
  // Phone editing uses a sheet and the same typed mutation endpoint.
  await expect(page.locator(".p26-row-cards")).toBeVisible();
  await page.locator(".p26-row-card dd button").first().click();
  await page
    .getByRole("dialog")
    .getByLabel(t.editCell, { exact: true })
    .fill("P26-проверено");
  const patch = page.waitForResponse(
    (r) => r.url().endsWith("/cells") && r.request().method() === "PATCH",
  );
  await page
    .getByRole("dialog")
    .getByRole("button", { name: t.save, exact: true })
    .click();
  expect((await patch).status()).toBe(200);
  await narrowView(page, t.list);
  await expect(page.locator(".p26-row-cards.is-list")).toBeVisible();
  await shot(page, "mobile-list-390");
  await page.setViewportSize({ width: 1440, height: 1000 });
  const axes: Record<string, unknown> = {};
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      await page.waitForTimeout(250);
      axes[theme + "-" + density] = (
        await new AxeBuilder({ page })
          .include('[data-testid="table-screen"]')
          .analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
    }
  writeFileSync(evidence + "/axe.json", JSON.stringify(axes, null, 2));
  expect(Object.values(axes).flat()).toEqual([]);
  await shot(page, "dark-spacious-1440");
  expect(errors).toEqual([]);
});
test("10000 rows x 30 columns: scrolling, resize and cached navigation", async ({
  page,
  context,
}) => {
  await login(context);
  test.setTimeout(90000);
  await resetView(context);
  await table(page);
  await choose(page, t.preset, t.fullPreset);
  await saved(page);
  await page.waitForTimeout(800);
  let staleInjected = false;
  await page.route("**/api/v3/tables/p26-adaptive/rows?**", (route) => {
    if (
      !staleInjected &&
      new URL(route.request().url()).searchParams.get("cursor")
    ) {
      staleInjected = true;
      return route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ detail: t.conflict }),
      });
    }
    return route.continue();
  });
  // Require row-count progress; save-status changes are not a new page.
  const loaded = async () =>
    Number(
      (await page.locator(".p26-screen > .row-between").innerText()).match(
        /Загружено строк: (\d+)/,
      )?.[1] ?? 0,
    );
  for (let pageIndex = 0; pageIndex < 25; pageIndex++) {
    const count = await loaded();
    if (count >= 10000) break;
    await page.getByRole("button", { name: t.more, exact: true }).click();
    await expect.poll(loaded).toBeGreaterThan(count);
  }
  await expect.poll(loaded).toBe(10000);
  expect(staleInjected).toBe(true);
  const perf = await page.evaluate(async () => {
    const scroller = document.querySelector<HTMLElement>(".dvn-scroller")!;
    if (!scroller) throw new Error("Grid scroller missing");
    const measure = async (resize: boolean) => {
      const frames: number[] = [];
      let last = performance.now();
      const main = document.querySelector<HTMLElement>("main")!;
      const width = main.getBoundingClientRect().width;
      for (let i = 0; i < 180; i++) {
        await new Promise<void>((resolve) =>
          requestAnimationFrame((now) => {
            if (i > 10) frames.push(now - last);
            last = now;
            scroller.scrollTop =
              (i * 1600) %
              Math.max(1, scroller.scrollHeight - scroller.clientHeight);
            if (resize) main.style.width = `${width - (i % 20) * 4}px`;
            resolve();
          }),
        );
      }
      main.style.width = "";
      frames.sort((a, b) => a - b);
      return {
        p95_ms: frames[Math.floor(frames.length * 0.95)],
        max_ms: frames.at(-1),
        samples: frames.length,
      };
    };
    return { scroll: await measure(false), resize: await measure(true) };
  });
  writeFileSync(evidence + "/performance.json", JSON.stringify(perf, null, 2));
  await page.waitForTimeout(1000);
  await page.getByRole("button", { name: t.back, exact: true }).click();
  await expect(page.getByTestId("tables-list")).toBeVisible();
  const cached = await page.evaluate(async () => {
    const button = [
      ...document.querySelectorAll<HTMLButtonElement>(".p89-open"),
    ].find((node) => node.textContent?.includes("P26 ·"))!;
    const start = performance.now();
    button.click();
    await new Promise<void>((resolve) => {
      const check = () =>
        document.querySelector(".p89-grid canvas")
          ? resolve()
          : requestAnimationFrame(check);
      check();
    });
    return performance.now() - start;
  });
  writeFileSync(
    evidence + "/performance.json",
    JSON.stringify({ ...perf, cached_navigation_ms: cached }, null, 2),
  );
  expect(cached).toBeLessThan(200);
  expect(perf.scroll.p95_ms).toBeLessThan(20);
  expect(perf.resize.p95_ms).toBeLessThan(20);
});

test("shell panels, mobile grid and prototype comparison", async ({
  page,
  context,
}) => {
  await login(context);
  await resetView(context);
  await table(page);
  const width = (await page.getByTestId("table-viewport").boundingBox())!.width;
  await page.getByRole("button", { name: s.collapse, exact: true }).click();
  await expect
    .poll(
      async () =>
        (await page.getByTestId("table-viewport").boundingBox())!.width,
    )
    .toBeGreaterThan(width);
  const expanded = (await page.getByTestId("table-viewport").boundingBox())!
    .width;
  await page.getByRole("button", { name: s.assistant, exact: true }).click();
  await expect(page.locator(".assistant-panel")).toBeVisible();
  await expect
    .poll(
      async () =>
        (await page.getByTestId("table-viewport").boundingBox())!.width,
    )
    .toBeLessThan(expanded);
  await page
    .locator(".assistant-panel")
    .getByRole("button", { name: "Закрыть", exact: true })
    .click();
  await page.setViewportSize({ width: 390, height: 1000 });
  await narrowView(page, t.grid);
  await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
  await shot(page, "mobile-grid-390");
  await saved(page);
  await page.reload();
  await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() =>
    Object.assign(document.documentElement.dataset, {
      theme: "light",
      density: "comfort",
    }),
  );
  await shot(page, "live-reference-1440");
  await page.goto("/lab/screens/tables");
  await expect(page.locator(".canvas-grid canvas").first()).toBeVisible();
  await page.evaluate(() =>
    Object.assign(document.documentElement.dataset, {
      theme: "light",
      density: "comfort",
    }),
  );
  await shot(page, "p1-reference-1440");
});
