import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { charts as t } from "../src/i18n/charts";
const origin = process.env.P19_BASE_URL ?? "http://127.0.0.1:13122",
  evidence =
    process.env.P19_EVIDENCE_DIR ??
    new URL("../../../docs/platform/reports/P19-evidence/", import.meta.url)
      .pathname;
mkdirSync(evidence, { recursive: true });
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((l) => l.includes("="))
    .map((l) => {
      const n = l.indexOf("=");
      return [l.slice(0, n), l.slice(n + 1).replace(/^["']|["']$/g, "")];
    }),
);
async function login(context: BrowserContext, role: string) {
  await context.route("**/*", (route) =>
    ["127.0.0.1", "127.0.0.2", "localhost"].includes(
      new URL(route.request().url()).hostname,
    )
      ? route.continue()
      : route.abort(),
  );
  const response = await context.request.post(
    origin + "/api/auth/local/login",
    {
      headers: { Origin: origin },
      data: {
        login: "stand-" + role,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
  const me = await (await context.request.get(origin + "/api/v3/me")).json();
  return me;
}
async function preferences(
  context: BrowserContext,
  prefs: Record<string, unknown>,
) {
  expect(
    (
      await context.request.put(origin + "/api/v3/me/prefs", {
        headers: { Origin: origin },
        data: prefs,
      })
    ).status(),
  ).toBe(200);
}
async function chart(page: Page, url: string, id: string) {
  await page.goto(url);
  const figure = page.locator(`[data-chart-id="${id}"]`);
  await expect(figure).toBeVisible();
  return figure;
}
for (const role of ["head", "manager", "designer"])
  test(`${role}: personal chart settings, reload and existing rights`, async ({
    context,
    page,
  }) => {
    const me = await login(context, role),
      original = me.prefs;
    try {
      if (role === "designer") {
        await page.goto("/sales?tab=overview");
        expect(
          (
            await context.request.get(origin + "/api/v3/sales/overview")
          ).status(),
        ).toBe(403);
        expect(
          (
            await context.request.get(origin + "/api/v3/pnl?months=2026-10")
          ).status(),
        ).toBe(403);
        await expect(page.locator('[data-chart-id="sales.daily"]')).toHaveCount(
          0,
        );
        // Presentation preferences expose no source facts and are personal for all roles.
        expect(
          (
            await context.request.put(
              origin + "/api/v3/charts/preferences/test.designer",
              { headers: { Origin: origin }, data: { view: "table" } },
            )
          ).status(),
        ).toBe(200);
        return;
      }
      await preferences(context, {
        ...original,
        charts: {},
        sales: {
          period: "2026-10",
          provider: "all",
          compare: "previous_period",
        },
      });
      const cases =
        role === "head"
          ? [
              ["/home", "home.trend", "area"],
              ["/sales", "sales.daily", "bar"],
              ["/finance", "finance.pnl", "table"],
            ]
          : [
              ["/home", "home.trend", "area"],
              ["/home", "home.providers", "stacked"],
              ["/sales", "sales.daily", "bar"],
            ];
      for (const [url, id, view] of cases) {
        let figure = await chart(page, url, id);
        await figure.getByLabel(t.view, { exact: true }).selectOption(view);
        await figure
          .getByRole("button", { name: t.settings, exact: true })
          .click();
        const dialog = page.getByRole("dialog", { name: t.settings });
        await dialog.getByLabel(t.zero).uncheck();
        if (view !== "table")
          await dialog
            .getByLabel(t.grain, { exact: true })
            .selectOption("week");
        await dialog.getByRole("button", { name: t.close }).click();
        await expect
          .poll(
            async () =>
              await (
                await context.request.get(
                  origin + "/api/v3/charts/preferences/" + id,
                )
              ).json(),
          )
          .toMatchObject({ view, zero: false });
        await page.reload();
        figure = page.locator(`[data-chart-id="${id}"]`);
        await expect(figure.getByLabel(t.view, { exact: true })).toHaveValue(
          view,
        );
        await figure
          .getByRole("button", { name: t.settings, exact: true })
          .click();
        await expect(dialog.getByLabel(t.zero)).not.toBeChecked();
        if (view !== "table")
          await expect(dialog.getByLabel(t.grain, { exact: true })).toHaveValue(
            "week",
          );
        await dialog.getByRole("button", { name: t.close }).click();
      }
    } finally {
      await preferences(context, original);
    }
  });

function parseCSV(text: string) {
  return text
    .replace(/^\uFEFF/, "")
    .split("\r\n")
    .map((line) =>
      line
        .slice(1, -1)
        .split('";"')
        .map((v) => v.replaceAll('""', '"')),
    );
}
test("CSV, XLSX, tooltip, keyboard, PNG, fullscreen and report handoff", async ({
  context,
  page,
}) => {
  const me = await login(context, "head"),
    original = me.prefs;
  try {
    await preferences(context, {
      ...original,
      charts: {},
      sales: { period: "2026-10", provider: "all", compare: "none" },
    });
    const figure = await chart(page, "/sales", "sales.daily");
    await expect(figure.locator(".chart svg")).toBeVisible();
    await figure.getByRole("button", { name: t.settings, exact: true }).click();
    let settings = page.getByRole("dialog", { name: t.settings });
    await settings.getByLabel(t.metric, { exact: true }).selectOption("units");
    await settings
      .getByLabel(t.breakdown, { exact: true })
      .selectOption("products");
    await settings.getByLabel(t.topCount, { exact: true }).selectOption("3");
    await settings.getByRole("button", { name: t.close }).click();
    await figure.getByLabel(t.view, { exact: true }).selectOption("table");
    await expect
      .poll(
        async () =>
          (
            await (
              await context.request.get(
                origin + "/api/v3/charts/preferences/sales.daily",
              )
            ).json()
          )?.top,
      )
      .toBe(3);
    await page.reload();
    await expect(figure.getByLabel(t.view, { exact: true })).toHaveValue(
      "table",
    );
    await expect(figure.locator("tbody tr")).toHaveCount(4);
    await expect(figure.locator("tbody")).toContainText(t.other);
    await figure.getByRole("button", { name: t.settings, exact: true }).click();
    settings = page.getByRole("dialog", { name: t.settings });
    await expect(settings.getByLabel(t.metric, { exact: true })).toHaveValue(
      "units",
    );
    await expect(settings.getByLabel(t.breakdown, { exact: true })).toHaveValue(
      "products",
    );
    await settings.getByRole("button", { name: t.reset }).click();
    await settings.getByRole("button", { name: t.close }).click();
    await expect(figure.locator(".chart svg")).toBeVisible();
    const ozon = figure
      .locator(".chart-legend button")
      .filter({ hasText: "Ozon" });
    await ozon.click();
    await expect(ozon).toHaveAttribute("aria-pressed", "false");
    await expect
      .poll(
        async () =>
          (
            await (
              await context.request.get(
                origin + "/api/v3/charts/preferences/sales.daily",
              )
            ).json()
          )?.hidden,
      )
      .toContain("ozon");
    await page.reload();
    await expect(ozon).toHaveAttribute("aria-pressed", "false");
    await ozon.click();

    await figure.locator('.chart[role="img"]').focus();
    await page.keyboard.press("ArrowRight");
    const readout = await figure.locator(".chart-readout").innerText();
    await figure.locator(".chart-export summary").click();
    let downloading = page.waitForEvent("download");
    await figure.getByRole("button", { name: t.csv }).click();
    const csv = await downloading;
    const csvPath = evidence + "/sales.csv";
    await csv.saveAs(csvPath);
    const rows = parseCSV(readFileSync(csvPath, "utf8"));
    const firstValue = rows[2][1];
    expect(readout).toContain(
      firstValue === t.missing
        ? t.missing
        : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(
            Number(firstValue.replace(",", ".")),
          ),
    );
    downloading = page.waitForEvent("download");
    await figure.getByRole("button", { name: t.xlsx }).click();
    const xlsx = await downloading;
    const xlsxPath = evidence + "/sales.xlsx";
    await xlsx.saveAs(xlsxPath);
    const check = spawnSync(
      new URL("../../../.venv/bin/python", import.meta.url).pathname,
      [
        "-c",
        "from openpyxl import load_workbook; import sys; w=load_workbook(sys.argv[1]); s=w['Данные графика']; assert s.max_row==int(sys.argv[2]); assert s['B2'].data_type=='n'; assert '₽' in s['B2'].number_format; assert 'Условия выгрузки' in w; print('XLSX PASS')",
        xlsxPath,
        String(rows.length),
      ],
      { encoding: "utf8" },
    );
    expect(check.status, check.stderr).toBe(0);
    downloading = page.waitForEvent("download");
    await figure.getByRole("button", { name: t.png }).click();
    const png = await downloading;
    await png.saveAs(evidence + "/sales-export.png");
    expect(
      readFileSync(evidence + "/sales-export.png")
        .subarray(1, 4)
        .toString(),
    ).toBe("PNG");
    await figure.getByRole("button", { name: t.fullscreen }).click();
    await expect
      .poll(() => page.evaluate(() => !!document.fullscreenElement))
      .toBe(true);
    await page.evaluate(() => document.exitFullscreen());
    await figure.getByLabel(t.view, { exact: true }).selectOption("table");
    await expect(figure.locator("tbody tr")).toHaveCount(rows.length - 1);
    for (let i = 1; i < Math.min(rows.length, 5); i++)
      for (let c = 1; c < rows[i].length; c++) {
        const value = rows[i][c],
          expected =
            value === t.missing
              ? t.missing
              : new Intl.NumberFormat("ru-RU", {
                  maximumFractionDigits: 2,
                }).format(Number(value.replace(",", ".")));
        await expect(
          figure
            .locator("tbody tr")
            .nth(i - 1)
            .locator("td")
            .nth(c - 1),
        ).toHaveText(expected);
      }
    await figure.getByRole("button", { name: t.report }).click();
    const transferred = page.locator('[data-chart-id="report-transfer"]');
    await expect(transferred).toBeVisible();
    await expect(transferred.getByLabel(t.view, { exact: true })).toHaveValue(
      "table",
    );
    await expect(transferred.locator("tbody tr")).toHaveCount(rows.length - 1);
    writeFileSync(
      evidence + "/export-check.json",
      JSON.stringify(
        {
          readout,
          rows: rows.length - 1,
          csv: "PASS",
          xlsx: check.stdout.trim(),
          png: "PASS",
          fullscreen: "PASS",
          report: "PASS",
        },
        null,
        2,
      ),
    );
  } finally {
    await preferences(context, original);
  }
});

test("screens: chart inventory, themes, densities, mobile settings and axe", async ({
  context,
  page,
}) => {
  const me = await login(context, "head"),
    original = me.prefs;
  const screenshots =
    (process.env.P19_WORK_DIR ?? "/tmp/codex-P19-work") + "/after";
  mkdirSync(screenshots, { recursive: true });
  const inventory: Record<string, unknown>[] = [],
    audits: Record<string, unknown>[] = [];
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await preferences(context, {
      ...original,
      charts: {},
      sales: { period: "2026-10", provider: "all", compare: "none" },
    });
    const products = await (
      await context.request.get(origin + "/api/v3/products?limit=1")
    ).json();
    const tables = await (
      await context.request.get(origin + "/api/v3/tables")
    ).json();
    const reports = await (
      await context.request.get(origin + "/api/v3/reports")
    ).json();
    const productId = products.items[0]?.id,
      tableId = tables.items.find(
        (t: { source_kind: string }) => t.source_kind !== "system",
      )?.id,
      reportId = reports.items[0]?.id;
    const screens: [string, string, string?][] = [
      ["home", "/home"],
      ["sales", "/sales"],
      ["trends", "/sales", "Тренды"],
      ["abc", "/sales", "ABC"],
      ["geo", "/sales", "География"],
      ["funnel", "/sales", "Воронка"],
      ["prices", "/sales", "Цены и акции"],
      ["ads", "/sales", "Реклама"],
      ["pnl", "/finance"],
      ["structure", "/finance", "Структура расходов"],
      ["unit", "/finance", "Юнит-экономика"],
      ["supply", "/supply", "Остатки"],
      // P22 research now presents manual assessments, with no chart in this tab.
      ["feedback", "/feedback", "Аналитика"],
      ["report-builder", "/reports", "Конструктор отчёта"],
      ...(productId
        ? ([
            ["product-sales", "/products/" + productId, "Продажи"],
            ["product-stock", "/products/" + productId, "Остатки"],
          ] as [string, string, string][])
        : []),
      ...(tableId
        ? ([["table", "/tables/" + tableId, "График"]] as [
            string,
            string,
            string,
          ][])
        : []),
      ...(reportId
        ? ([["report", "/reports/" + reportId]] as [string, string][])
        : []),
    ];
    for (const [screen, url, tab] of screens) {
      console.log("P19 screen:", screen);
      await page.goto(url);
      await page.waitForTimeout(700);
      if (tab) {
        const target = page.getByRole("tab", { name: tab, exact: true });
        await expect(target).toBeVisible();
        await target.click();
        await page.waitForTimeout(200);
      }
      await expect(page.locator(".skeleton")).toHaveCount(0);
      await page.waitForTimeout(200);
      const figures = page.locator(".chart-panel");
      await expect(figures.first()).toBeVisible();
      inventory.push({
        screen,
        url,
        tab,
        charts: await figures.evaluateAll((nodes) =>
          nodes.map((n) => ({
            id: n.getAttribute("data-chart-id"),
            title: n.querySelector("h2")?.textContent,
            views: [
              ...n.querySelectorAll('select[aria-label="Вид графика"] option'),
            ].map((o) => o.textContent),
          })),
        ),
      });
      for (const theme of ["light", "dark"]) {
        await page.evaluate((theme) => {
          document.documentElement.dataset.theme = theme;
          document.documentElement.dataset.density = "comfort";
        }, theme);
        await page.waitForTimeout(200);
        for (let i = 0; i < (await figures.count()); i++)
          await figures
            .nth(i)
            .screenshot({ path: `${screenshots}/${screen}-${i}-${theme}.png` });
        if (await figures.count())
          for (const density of ["compact", "comfort", "spacious"]) {
            await page.evaluate(
              (density) => (document.documentElement.dataset.density = density),
              density,
            );
            const violations = (
              await new AxeBuilder({ page }).include(".chart-panel").analyze()
            ).violations;
            audits.push({
              screen,
              theme,
              density,
              violations: violations.map((v) => ({
                id: v.id,
                targets: v.nodes.map((n) => n.target),
              })),
            });
            expect(violations, `${screen}/${theme}/${density}`).toEqual([]);
          }
      }
    }
    await page.goto("/sales?tab=overview");
    await expect(page.locator('[data-chart-id="sales.daily"]')).toBeVisible();
    for (const [width, theme] of [
      [390, "light"],
      [1920, "dark"],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(
        (theme) => (document.documentElement.dataset.theme = theme),
        theme,
      );
      await page.screenshot({
        path: `${evidence}/sales-${width}-${theme}.png`,
        fullPage: true,
      });
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
      ).toBeLessThanOrEqual(1);
    }
    for (const theme of ["light", "dark"]) {
      await page.evaluate(
        (theme) => (document.documentElement.dataset.theme = theme),
        theme,
      );
      await page.evaluate(async () => {
        await new Promise<void>((resolve) =>
          requestAnimationFrame(() => resolve()),
        );
        await Promise.all(
          document
            .getAnimations()
            .filter((animation) =>
              Number.isFinite(
                animation.effect?.getComputedTiming().endTime ?? 0,
              ),
            )
            .map((animation) => animation.finished.catch(() => undefined)),
        );
      });
      const full = (await new AxeBuilder({ page }).analyze()).violations;
      audits.push({
        screen: "sales-full-page",
        theme,
        density: "comfort",
        violations: full.map((v) => ({
          id: v.id,
          targets: v.nodes.map((n) => n.target),
        })),
      });
      const baseline = JSON.parse(
        readFileSync(evidence + "/axe-shell-baseline.json", "utf8"),
      ) as { theme: string; violations: unknown[] }[];
      // Chart/settings scopes require zero. Compare the shell against the
      // original UI: P18 owns its existing accessible-name mismatches.
      const allowed = baseline.find((b) => b.theme === theme)?.violations ?? [];
      expect(
        full
          .map((v) => ({ id: v.id, targets: v.nodes.map((n) => n.target) }))
          .filter(
            (v) =>
              !allowed.some(
                (previous) => JSON.stringify(previous) === JSON.stringify(v),
              ),
          ),
      ).toEqual([]);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page
      .locator('[data-chart-id="sales.daily"]')
      .getByRole("button", { name: t.settings, exact: true })
      .click();
    const dialog = page.getByRole("dialog", { name: t.settings });
    await expect(dialog).toBeVisible();
    const mobileViolations = (
      await new AxeBuilder({ page }).include(".chart-settings-sheet").analyze()
    ).violations;
    expect(mobileViolations).toEqual([]);
    await page.screenshot({ path: evidence + "/settings-390.png" });
    await dialog.getByRole("button", { name: t.close }).click();
    expect(errors).toEqual([]);
  } finally {
    writeFileSync(
      evidence + "/inventory.json",
      JSON.stringify(inventory, null, 2),
    );
    writeFileSync(evidence + "/axe.json", JSON.stringify(audits, null, 2));
    await preferences(context, original);
  }
});

test("saved report and dashboard use the common chart, original UI comparison", async ({
  context,
  page,
}) => {
  const me = await login(context, "head"),
    original = me.prefs;
  const headers = { Origin: origin };
  let report: { id: string; version: number } | undefined,
    dashboard: { id: string; version: number } | undefined;
  try {
    const created = await context.request.post(origin + "/api/v3/reports", {
      headers,
      data: {
        name: "P19: проверка графика",
        kind: "bar",
        query: {
          source: "system",
          metrics: ["revenue"],
          dimensions: ["provider"],
          period: { since: "2026-10-01", until: "2026-10-31" },
          limit: 1000,
        },
        acl: { read: [], write: [] },
      },
    });
    expect(created.status()).toBe(201);
    report = await created.json();
    const createdDashboard = await context.request.post(
      origin + "/api/v3/dashboards",
      {
        headers,
        data: {
          name: "P19: проверка дашборда",
          widgets: [{ report_id: report!.id, width: 12, height: 8 }],
          acl: { read: [], write: [] },
        },
      },
    );
    expect(createdDashboard.status()).toBe(201);
    dashboard = await createdDashboard.json();
    const inventory = JSON.parse(
      readFileSync(evidence + "/inventory.json", "utf8"),
    );
    const cookies = await context.cookies(origin);
    await context.addCookies(
      cookies.map((c) => ({ ...c, domain: "127.0.0.2" })),
    );
    for (const phase of ["before", "after"]) {
      const base =
        phase === "before"
          ? (process.env.P19_BASELINE_URL ?? "http://127.0.0.2:13122")
          : origin;
      for (const screen of ["report-builder", "saved-report", "dashboard"]) {
        await page.goto(
          screen === "saved-report"
            ? base + "/reports/" + report!.id
            : base + "/reports",
        );
        if (screen === "report-builder")
          await page
            .getByRole("tab", { name: "Конструктор отчёта", exact: true })
            .click();
        if (screen === "dashboard") {
          await page
            .getByRole("tab", { name: "Дашборды", exact: true })
            .click();
          await page
            .getByRole("combobox", { name: "Дашборды", exact: true })
            .click();
          await page
            .getByRole("option", {
              name: "P19: проверка дашборда",
              exact: true,
            })
            .click();
        }
        const figure = page
          .locator(phase === "after" ? ".chart-panel" : ".chart-figure")
          .first();
        await expect(figure).toBeVisible();
        for (const theme of ["light", "dark"]) {
          await page.evaluate(
            (theme) =>
              Object.assign(document.documentElement.dataset, {
                theme,
                density: "comfort",
              }),
            theme,
          );
          await figure.screenshot({
            path: `${process.env.P19_WORK_DIR ?? "/tmp/codex-P19-work"}/${phase === "before" ? "baseline" : "after"}/${screen}-0-${theme}.png`,
          });
          if (phase === "after")
            expect(
              (await new AxeBuilder({ page }).include(".chart-panel").analyze())
                .violations,
            ).toEqual([]);
        }
        if (phase === "after" && screen !== "report-builder")
          inventory.push({
            screen,
            url: "/reports",
            charts: await figure.evaluate((node) => [
              {
                id: node.getAttribute("data-chart-id"),
                title: node.querySelector("h2")?.textContent,
                views: [
                  ...node.querySelectorAll(
                    'select[aria-label="Вид графика"] option',
                  ),
                ].map((o) => o.textContent),
              },
            ]),
          });
      }
    }
    writeFileSync(
      evidence + "/inventory.json",
      JSON.stringify(inventory, null, 2),
    );
  } finally {
    if (dashboard)
      expect(
        (
          await context.request.delete(
            origin + "/api/v3/dashboards/" + dashboard.id,
            { headers, data: { version: dashboard.version } },
          )
        ).status(),
      ).toBe(200);
    if (report)
      expect(
        (
          await context.request.delete(
            origin + "/api/v3/reports/" + report.id,
            { headers, data: { version: report.version } },
          )
        ).status(),
      ).toBe(200);
    await preferences(context, original);
  }
});

test("mini charts preserve marketplace colors and do not sum ratings", async ({
  context,
  page,
}) => {
  await login(context, "head");
  const cookies = await context.cookies(origin);
  await context.addCookies(cookies.map((c) => ({ ...c, domain: "127.0.0.2" })));
  for (const phase of ["before", "after"]) {
    const base =
      phase === "before"
        ? (process.env.P19_BASELINE_URL ?? "http://127.0.0.2:13122")
        : origin;
    await page.goto(base + "/feedback", { waitUntil: "commit" });
    await page.getByRole("tab", { name: "Аналитика", exact: true }).click();
    await page.locator(".p11-insights .sparkline-control").first().click();
    const target = page.locator(
      phase === "before" ? ".sparkline-data" : ".sparkline-data .chart-panel",
    );
    await expect(target).toBeVisible();
    if (phase === "after") {
      await expect(target.locator(".chart svg")).toBeVisible();
      await expect(target.locator(".chart-total strong")).toHaveText(t.missing);
      expect(
        (await new AxeBuilder({ page }).include(".sparkline-data").analyze())
          .violations,
      ).toEqual([]);
    }
    for (const theme of ["light", "dark"]) {
      await page.evaluate(
        (theme) =>
          Object.assign(document.documentElement.dataset, {
            theme,
            density: "comfort",
          }),
        theme,
      );
      await target.screenshot({
        path: `${process.env.P19_WORK_DIR ?? "/tmp/codex-P19-work"}/${phase === "before" ? "baseline" : "after"}/mini-0-${theme}.png`,
      });
    }
  }
});
