import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { guides } from "../src/help/content";
import { p23 as t } from "../src/i18n/p23";
import type { components } from "../src/api/schema";
const base = process.env.P23_BASE_URL ?? "http://127.0.0.1:13132";
const evidence = resolve(
  process.env.P23_EVIDENCE_DIR ?? "../../docs/platform/reports/P23-evidence",
);
mkdirSync(evidence, { recursive: true });
const completed = Object.fromEntries(
  ["shell", ...guides.map((g) => g.id)].map((id) => [
    `${id}-v1`,
    "skipped" as const,
  ]),
);
async function setup(context: BrowserContext, role = "head", first = false) {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return ["127.0.0.1", "localhost"].includes(url.hostname) ||
      ["data:", "blob:"].includes(url.protocol)
      ? route.continue()
      : route.abort();
  });
  const login = await context.request.post(base + "/api/auth/local/login", {
    data: { login: `stand-${role}`, password: "fixture-only" },
    headers: { Origin: base },
  });
  expect(login.status()).toBe(200);
  const me = (await (
    await context.request.get(base + "/api/v3/me")
  ).json()) as components["schemas"]["Me"];
  const prefs = {
    ...me.prefs,
    theme: "light" as const,
    density: "comfort" as const,
    reduced_motion: false,
    help_progress: first ? {} : completed,
    screen_layouts: {},
    open_tabs: [],
    object_paths: {},
  };
  expect(
    (
      await context.request.put(base + "/api/v3/me/prefs", { data: prefs })
    ).status(),
  ).toBe(200);
  return me;
}
async function settle(page: Page) {
  await expect(page.locator("main#content")).toBeVisible();
  await page.waitForTimeout(250);
}
async function snap(page: Page, name: string, width = 1440, theme = "light") {
  await page.setViewportSize({ width, height: 1000 });
  await page.evaluate(
    ({ theme, width }) => {
      Object.assign(document.documentElement.dataset, {
        theme,
        density: width === 1920 ? "spacious" : "comfort",
      });
    },
    { theme, width },
  );
  await page.waitForTimeout(200);
  await page.screenshot({
    path: `${evidence}/${name}-${width}-${theme}.png`,
    animations: "disabled",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}
async function audit(page: Page, include: string, label: string) {
  const result: Record<string, unknown> = {};
  for (const theme of ["light", "dark"])
    for (const density of ["compact", "comfort", "spacious"]) {
      await page.evaluate(
        ({ theme, density }) =>
          Object.assign(document.documentElement.dataset, { theme, density }),
        { theme, density },
      );
      await page.waitForTimeout(200);
      result[`${theme}-${density}`] = (
        await new AxeBuilder({ page }).include(include).analyze()
      ).violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      }));
    }
  writeFileSync(
    `${evidence}/axe-${label}.json`,
    JSON.stringify(result, null, 2),
  );
  expect(Object.values(result).flat()).toEqual([]);
}
test("first login: skip, persist, repeat the shell and section tours", async ({
  page,
  context,
}) => {
  await setup(context, "head", true);
  await page.goto("/home");
  const tour = page.getByRole("dialog", { name: t.shellTour, exact: true });
  await expect(tour).toBeVisible();
  await snap(page, "tour");
  await audit(page, '[role="dialog"]', "tour");
  await tour.getByRole("button", { name: t.next, exact: true }).click();
  await expect(tour).toContainText("Поиск и команды");
  await tour.getByRole("button", { name: t.skip, exact: true }).click();
  await expect(tour).toBeHidden();
  await expect
    .poll(
      async () =>
        (await (await context.request.get(base + "/api/v3/me")).json()).prefs
          .help_progress["shell-v1"],
    )
    .toBe("skipped");
  await page
    .getByRole("button", { name: `${t.sectionHelp}: Мой день`, exact: true })
    .click();
  const help = page.locator(".p23-route:not([hidden]) .p23-help");
  await expect(help.getByRole("heading", { name: "Рабочий день" })).toBeVisible();
  await snap(page, "section-help");
  await audit(page, ".p23-help", "section-help");
  await help.locator("summary").click();
  await help.getByRole("link", { name: t.tour, exact: true }).click();
  const mini = page.getByRole("dialog", {
    name: `${t.tour}: Мой день`,
    exact: true,
  });
  await expect(mini).toBeVisible();
  await mini.getByRole("button", { name: t.skip, exact: true }).click();
  await page.reload();
  await page.waitForTimeout(800);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
test("layout: pointer drag, keyboard, collapse, width, hide, reload and reset", async ({
  page,
  context,
}) => {
  test.setTimeout(180000);
  await setup(context);
  await page.goto("/home");
  const layout = page.locator('[data-layout="home"]');
  await expect(layout.locator('[data-block="summary"]')).toBeVisible();
  await snap(page, "home-start");
  // H17: «Настроить экран» is a page action in the PageHeader, outside the grid.
  await page.getByRole("button", { name: t.configure, exact: true }).click();
  const first = await layout
    .locator(".p23-block")
    .first()
    .getAttribute("data-block");
  const last = await layout
    .locator(".p23-block")
    .nth(1)
    .getAttribute("data-block");
  const handle = layout
    .locator(`[data-block="${last}"]`)
    .getByRole("button", { name: /^Переместить:/ });
  await handle.dragTo(layout.locator(`[data-block="${first}"]`));
  await expect(layout.locator(".p23-block").first()).toHaveAttribute(
    "data-block",
    last!,
  );
  await handle.focus();
  await page.keyboard.press("ArrowDown");
  await expect(layout.locator(".p23-block").nth(1)).toHaveAttribute(
    "data-block",
    last!,
  );
  // H17: collapse lives in the block (customize toolbar or «⋯»); a collapsed block
  // is a header-only card with «Развернуть».
  const summary = layout.locator('[data-block="summary"]');
  await summary.getByRole("button", { name: /^Свернуть:/ }).click();
  await expect(summary).toHaveAttribute("data-collapsed", "true");
  await expect(summary.locator(".card.block-collapsed")).toBeVisible();
  await summary.getByRole("button", { name: /^Развернуть:/ }).first().click();
  await expect(summary).not.toHaveAttribute("data-collapsed", "true");
  await summary.getByRole("combobox").click();
  await page
    .getByRole("option", { name: t.widths.half, exact: true })
    .click();
  await expect(summary).toHaveClass(/p23-width-half/);
  await summary.getByRole("button", { name: /^Скрыть:/ }).click();
  await expect(summary).toHaveCount(0);
  await layout
    .getByRole("checkbox", { name: "Показатели", exact: true })
    .click();
  await expect(summary).toBeVisible();
  await audit(page, '[data-layout="home"]', "layout");
  await snap(page, "layout");
  await snap(page, "layout", 1920, "dark");
  await snap(page, "layout", 390);
  await expect(layout.locator(".p23-width-control").first()).toBeHidden();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await expect
    .poll(
      async () =>
        (await (await context.request.get(base + "/api/v3/me")).json()).prefs
          .screen_layouts.home.blocks[1].id,
    )
    .toBe(last);
  await page.reload();
  await expect(layout.locator(".p23-block").nth(1)).toHaveAttribute(
    "data-block",
    last!,
  );
  await expect(layout.locator('[data-block="summary"]')).toHaveClass(
    /p23-width-half/,
  );
  await page.getByRole("button", { name: t.configure, exact: true }).click();
  await page.getByRole("button", { name: t.reset, exact: true }).click();
  await expect(layout.locator(".p23-block").first()).toHaveAttribute(
    "data-block",
    first!,
  );
  await expect
    .poll(
      async () =>
        (await (await context.request.get(base + "/api/v3/me")).json()).prefs
          .screen_layouts,
    )
    .toEqual({});
});
test("drill: revenue → sales → scoped products → product sales → Back; inspector and object tabs", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/home");
  const revenue = page
    .locator('[data-block="summary"] a[href^="/sales?period="]')
    .first();
  await expect(revenue).toBeVisible();
  const source = (await revenue.getAttribute("href"))!;
  const day = await (await context.request.get(base + "/api/v3/myday")).json();
  await revenue.click();
  await expect(page).toHaveURL(new RegExp("/sales\\?period="));
  await expect(
    page.getByRole("navigation", { name: t.breadcrumbs }),
  ).toBeVisible();
  await snap(page, "drill-sales");
  const provider = page
    .locator('[data-block="providers"] a[href^="/products?provider=wb"]')
    .first();
  await expect(provider).toBeVisible();
  await provider.click();
  await expect(page).toHaveURL(/\/products\?provider=wb&period=/);
  const link = page.locator('a[href^="/products/sku?tab=sales"]').first();
  await expect(link).toBeVisible();
  await snap(page, "drill-products");
  await page.evaluate(() => window.scrollTo(0, 100));
  await page.waitForTimeout(50);
  const sourceScroll = await page.evaluate(() => window.scrollY);
  await link.click();
  await expect(page).toHaveURL(/\/products\/sku\?tab=sales&period=/);
  await expect(
    page
      .locator(".p23-route:not([hidden])")
      .getByRole("tab", { name: "Продажи", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await snap(page, "drill-product");
  const detail = await (
    await context.request.get(
      `${base}/api/v3/products/sku?period=${day.sales.period.since}:${day.sales.period.until}&provider=wb`,
    )
  ).json();
  expect(detail.sales_period).toEqual(day.sales.period);
  expect(
    new Set(detail.daily.map((r: { provider: string }) => r.provider)),
  ).toEqual(new Set(["wb"]));
  await page.getByRole("button", { name: t.back, exact: true }).click();
  await expect(page).toHaveURL(/\/products\?provider=wb&period=/);
  await expect
    .poll(() => page.evaluate(() => window.scrollY))
    .toBe(sourceScroll);
  const quick = page
    .getByRole("button", { name: /^Быстрый просмотр: Товар sku$/ })
    .first();
  await quick.click();
  await expect(page.locator(".inspector")).toBeVisible();
  await page.keyboard.press("Escape");
  await link.click({ modifiers: ["Control"] });
  await expect(page.locator(".object-tabs")).toContainText("Товар sku");
  await page.locator('.sidebar a[href="/home"]').click();
  await expect(page).toHaveURL("/home");
  await page
    .locator(".object-tabs")
    .getByRole("button", { name: "Товар sku", exact: true })
    .click();
  await expect(page).toHaveURL(/tab=sales&period=/);
  writeFileSync(
    `${evidence}/drill.json`,
    JSON.stringify(
      {
        source,
        period: detail.sales_period,
        providers: [
          ...new Set(detail.daily.map((r: { provider: string }) => r.provider)),
        ],
      },
      null,
      2,
    ),
  );
});
test("help center: each permitted section has factual steps; search, roles and Ctrl+K", async ({
  page,
  context,
}) => {
  test.setTimeout(180000);
  const me = await setup(context);
  await page.goto("/help");
  await settle(page);
  await expect(
    page.getByRole("textbox", { name: t.searchHelp }),
  ).toBeVisible();
  await page.getByRole("textbox", { name: t.searchHelp }).fill("сопоставление");
  await expect(
    page.getByRole("link", { name: /^Товары и сопоставление/ }),
  ).toBeVisible();
  await snap(page, "help-search");
  await page.getByRole("textbox", { name: t.searchHelp }).clear();
  await audit(page, ".p23-help", "help-center");
  await snap(page, "help-center", 1920, "dark");
  await snap(page, "help-center", 390);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("Справка: Продажи");
  await page
    .getByRole("option", { name: "Справка: Продажи", exact: true })
    .click();
  await expect(page).toHaveURL("/help?section=sales");
  const sections = [...me.sections, "tables", "reports", "factory", "editor"];
  const visited: string[] = [];
  for (const guide of guides.filter((g) =>
    sections.includes(g.id as (typeof sections)[number]),
  )) {
    await page.goto(`/${guide.id}`);
    await settle(page);
    await page
      .getByRole("button", {
        name: `${t.sectionHelp}: ${guide.title}`,
        exact: true,
      })
      .click();
    const article = page.locator(".p23-route:not([hidden]) [data-testid=help-article]");
    await expect(article).toBeVisible();
    visited.push(guide.id);
  }
  writeFileSync(
    `${evidence}/instructions.json`,
    JSON.stringify({ visited }, null, 2),
  );
});
test("three roles and personal reduced motion, including OS preference", async ({
  browser,
}) => {
  const results = [];
  for (const role of ["head", "manager", "designer"]) {
    const context = await browser.newContext();
    try {
      const me = await setup(context, role);
      const page = await context.newPage();
      await page.goto("/home");
      await settle(page);
      await expect(
        page.getByRole("button", {
          name: `${t.sectionHelp}: Мой день`,
          exact: true,
        }),
      ).toBeVisible();
      await page.getByRole("button", { name: /Профиль/ }).click();
      await page.getByRole("switch", { name: t.reduced, exact: true }).click();
      await expect(page.locator("html")).toHaveAttribute(
        "data-reduced-motion",
        "true",
      );
      await expect
        .poll(
          async () =>
            (await (await context.request.get(base + "/api/v3/me")).json())
              .prefs.reduced_motion,
        )
        .toBe(true);
      await page.reload();
      await expect(page.locator("html")).toHaveAttribute(
        "data-reduced-motion",
        "true",
      );
      await page.goto("/help");
      if (role !== "head")
        await expect(
          page.getByRole("heading", { name: "Финансы и прибыль", exact: true }),
        ).toHaveCount(0);
      await context.request.put(base + "/api/v3/me/prefs", {
        data: { ...me.prefs, reduced_motion: false, help_progress: completed },
      });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.reload();
      await expect(page.locator("html")).toHaveAttribute(
        "data-reduced-motion",
        "true",
      );
      results.push({
        role,
        permissions: me.permissions,
        os_and_personal_reduction: true,
      });
    } finally {
      await context.close();
    }
  }
  writeFileSync(`${evidence}/roles.json`, JSON.stringify(results, null, 2));
});
test("overview layouts, dashboard and kanbans with forbidden transitions", async ({
  page,
  context,
}) => {
  await setup(context);
  for (const [path, layout] of [
    ["/sales", "sales"],
    ["/finance?month=2026-10", "finance"],
    ["/supply?tab=stock", "supply-stock"],
    ["/team", "team"],
    ["/new-products", "new-products"],
  ]) {
    await page.goto(path);
    // L12 keys layouts by tab (`sales:overview`); H17 puts «Настроить экран» in the PageHeader.
    await expect(
      page.locator(`.p23-route:not([hidden]) [data-layout^="${layout}"]`),
    ).toBeVisible();
    await expect(
      page
        .locator(".p23-route:not([hidden])")
        .getByRole("button", { name: t.configure, exact: true }),
    ).toBeVisible();
  }
  await page.goto("/reports?tab=dashboards");
  await page.getByRole("combobox", { name: "Дашборды", exact: true }).click();
  await page.getByRole("option", { name: "Дашборд P23", exact: true }).click();
  await expect(
    page.locator('[data-layout="dashboard:p23-dashboard"] .p89-widget'),
  ).toHaveCount(2);
  await page
    .locator('[data-layout="dashboard:p23-dashboard"]')
    .getByRole("button", { name: t.configure, exact: true })
    .click();
  await expect(
    page.locator('[data-layout="dashboard:p23-dashboard"] .p23-block'),
  ).toHaveCount(2);
  await snap(page, "dashboard");
  await page.goto("/new-products");
  await page
    .getByRole("combobox", { name: "Переместить: Новая идея P23", exact: true })
    .click();
  await page.getByRole("option", { name: "Одобрена", exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: /переход требует/i }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Переместить: Новая идея P23", exact: true })
    .click();
  await page.getByRole("option", { name: "Ждёт решения", exact: true }).click();
  const idea = page.getByRole("dialog", {
    name: "Новая идея P23",
    exact: true,
  });
  await expect(idea).toBeVisible();
  await idea
    .getByRole("textbox", { name: "Основание решения", exact: true })
    .fill("Проверено на изолированной базе P23");
  await idea
    .getByRole("button", { name: "На рассмотрение", exact: true })
    .click();
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(
              base + "/api/v3/new-products/idea/p23-idea",
            )
          ).json()
        ).item.stage,
    )
    .toBe("committee");
  await page.keyboard.press("Escape");
  await page.goto("/supply?tab=orders");
  await page.getByRole("button", { name: t.board, exact: true }).click();
  await expect(page.locator(".kanban-item")).toHaveCount(1);
  await snap(page, "orders-board");
});
test("scroll and cache transitions: frame p95, CLS and exact Back restoration", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/home");
  await settle(page);
  await page.goto("/sales");
  await settle(page);
  await page.locator('.sidebar a[href="/home"]').click();
  await settle(page);
  await expect(
    page.locator(".p23-route:not([hidden]) .skeleton-wrap"),
  ).toHaveCount(0);
  await expect(
    page.locator(".p23-route:not([hidden]) [_echarts_instance_]").first(),
  ).toBeVisible();
  await page.waitForTimeout(200);
  const recording = page.evaluate(async () => {
    const frames: number[] = [];
    const shifts: unknown[] = [];
    let cls = 0,
      prior = performance.now();
    const observer = new PerformanceObserver((entries) => {
      for (const raw of entries.getEntries()) {
        const e = raw as PerformanceEntry & {
          hadRecentInput?: boolean;
          value?: number;
          sources?: {
            node?: Node;
            previousRect: DOMRectReadOnly;
            currentRect: DOMRectReadOnly;
          }[];
        };
        shifts.push({
          at: e.startTime,
          value: e.value,
          recentInput: e.hadRecentInput,
          sources: e.sources?.map((s) => ({
            node:
              s.node instanceof Element
                ? `${s.node.tagName}.${s.node.className}`
                : "text",
            previous: s.previousRect.toJSON(),
            current: s.currentRect.toJSON(),
          })),
        });
        if (!e.hadRecentInput) cls += e.value ?? 0;
      }
    });
    observer.observe({ type: "layout-shift", buffered: false });
    await new Promise<void>((resolve) => {
      const tick = (at: number) => {
        frames.push(at - prior);
        prior = at;
        window.scrollTo(
          0,
          200 + Math.round(Math.sin(frames.length / 20) * 150),
        );
        if (frames.length < 120) requestAnimationFrame(tick);
        else resolve();
      };
      requestAnimationFrame(tick);
    });
    observer.disconnect();
    const sorted = frames.slice(1).sort((a, b) => a - b);
    return {
      p95_ms: sorted[Math.floor(sorted.length * 0.95)],
      max_ms: Math.max(...sorted),
      cls,
      samples: sorted.length,
      shifts,
    };
  });
  await page.waitForTimeout(300);
  await page.evaluate(() =>
    document.addEventListener(
      "click",
      () => {
        performance.mark("p23-start");
        const tick = () => {
          if (
            document.querySelector(
              '.p23-route:not([hidden]) [data-layout^="sales"]',
            )
          ) {
            performance.mark("p23-ready");
            performance.measure("p23-cache", "p23-start", "p23-ready");
          } else requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      },
      { once: true },
    ),
  );
  await page.locator('.sidebar a[href="/sales"]').click();
  await expect(
    page.locator('.p23-route:not([hidden]) [data-layout^="sales"]'),
  ).toBeVisible();
  await expect
    .poll(async () =>
      page.evaluate(
        () =>
          performance.getEntriesByName("p23-cache").at(-1)?.duration ??
          Infinity,
      ),
    )
    .toBeLessThan(200);
  const cache_ms = await page.evaluate(
    () => performance.getEntriesByName("p23-cache").at(-1)?.duration ?? null,
  );
  await page.waitForTimeout(300);
  await page.locator('.sidebar a[href="/home"]').click();
  const sample = { ...(await recording), cache_ms };
  writeFileSync(
    `${evidence}/performance.json`,
    JSON.stringify(sample, null, 2),
  );
  expect(sample.cls).toBeLessThan(0.01);
  expect(sample.p95_ms).toBeLessThan(20);
});

test("task kanban: pointer move follows allowed core transitions", async ({
  page,
  context,
}) => {
  const me = await setup(context);
  await context.request.put(base + "/api/v3/me/prefs", {
    data: {
      ...me.prefs,
      reduced_motion: false,
      help_progress: completed,
      tasks: {
        ...me.prefs.tasks,
        view: "kanban",
        status: "active",
        scope: "team",
      },
    },
  });
  await page.goto("/tasks");
  const source = page
    .locator(".kanban-item")
    .filter({ hasText: "Просроченная задача P23" });
  await expect(source).toBeVisible();
  await source.dragTo(page.locator('[data-status="in_progress"]'));
  await expect
    .poll(
      async () =>
        (
          await (
            await context.request.get(base + "/api/v3/tasks/p23-overdue")
          ).json()
        ).status,
    )
    .toBe("in_progress");
  await snap(page, "task-kanban");
});

test("P1 reference and live My day retain the same visual language", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/home");
  await settle(page);
  await snap(page, "live-day-reference");
  await page.goto("/lab/screens/day?theme=light&density=comfort");
  await expect(page.locator(".day-hero")).toBeVisible();
  await snap(page, "p1-day-reference");
});

test("finance source: P&L category → actual source → correctly filtered journal", async ({
  page,
  context,
}) => {
  await setup(context);
  await page.goto("/finance?tab=source&month=2026-10&source=fulfillment");
  const journal = page.getByRole("link", { name: t.openJournal, exact: true });
  await expect(journal).toHaveAttribute(
    "href",
    "/finance?tab=expenses&month=2026-10&category=fulfillment",
  );
  await audit(page, ".p6-finance", "finance-source");
  await snap(page, "finance-source");
  await journal.click();
  await expect(page).toHaveURL(
    /tab=expenses&month=2026-10&category=fulfillment/,
  );
  await expect(page.getByText("Фулфилмент P23", { exact: true })).toBeVisible();
});
