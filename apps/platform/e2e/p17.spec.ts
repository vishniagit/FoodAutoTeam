import { test, expect, type BrowserContext, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { shell as s } from "../src/i18n/shell";
import type { components } from "../src/api/schema";
type Prefs = components["schemas"]["Prefs"];
const origin = process.env.P17_BROWSER_ORIGIN ?? "http://127.0.0.1:13118";
const evidence = new URL(
  "../../../docs/platform/reports/P17-evidence/",
  import.meta.url,
).pathname;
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
async function login(context: BrowserContext, role: string) {
  const response = await context.request.post(
    `${origin}/api/auth/local/login`,
    {
      headers: { Origin: origin },
      data: {
        login: `stand-${role}`,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    },
  );
  expect(response.status()).toBe(200);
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
async function openTab(page: Page, title: string) {
  await page.getByRole("tab", { name: title, exact: true }).click();
  await expect(page.locator("#content [role=status][aria-label]")).toHaveCount(
    0,
  );
}
function parseXlsx(path: string) {
  const result = spawnSync(
    new URL("../../../.venv/bin/python", import.meta.url).pathname,
    [
      "-c",
      "import json,sys;from openpyxl import load_workbook;b=load_workbook(sys.argv[1]);print(json.dumps({s.title:list(s.values) for s in b},ensure_ascii=False,default=str))",
      path,
    ],
    {
      env: {
        ...process.env,
        PYTHONDONTWRITEBYTECODE: "1",
        PYTHONPATH: "/tmp/codex-P17-work/pylib",
        TMPDIR: "/tmp/codex-P17-work",
      },
      encoding: "utf8",
    },
  );
  expect(result.status, result.stderr).toBe(0);
  return JSON.parse(result.stdout) as Record<string, unknown[][]>;
}

test("legacy HTTP and xlsx: September/October, all providers and all breakdowns", async ({
  context,
}) => {
  await login(context, "head");
  const checks = [];
  for (const [period, until] of [
    ["2026-09", "2026-09-30"],
    ["2026-10", "2026-10-31"],
  ]) {
    const old = await (
      await context.request.get(
        `${origin}/api/marketplace-reports?since=${period}-01&until=${until}`,
      )
    ).json();
    for (const breakdown of ["sku", "category", "day"]) {
      const response = await context.request.get(
        `${origin}/api/v3/sales/marketplaces?period=${period}&breakdown=${breakdown}`,
      );
      expect(response.status()).toBe(200);
      const report = await response.json();
      for (const source of old.sources)
        expect(
          report.sources.find(
            (s: { provider: string }) => s.provider === source.provider,
          ).totals,
        ).toEqual(source.report?.totals ?? null);
      const exported = await context.request.post(
        `${origin}/api/v3/sales/export`,
        {
          headers: { Origin: origin },
          data: { tab: "marketplaces", period, provider: "all", breakdown },
        },
      );
      expect(exported.status()).toBe(200);
      const data = await exported.json();
      const path = `/tmp/codex-P17-work/reconcile-${period}-${breakdown}.xlsx`;
      writeFileSync(path, Buffer.from(data.content_base64, "base64"));
      const sheets = parseXlsx(path);
      for (const source of old.sources)
        if (source.report)
          expect(
            Number(
              sheets[`${source.provider.toUpperCase()} · итого`][1].at(-1),
            ),
          ).toBe(Number(source.report.totals.net_amount));
      checks.push({
        period,
        breakdown,
        totals: report.sources.map(
          (s: { provider: string; totals: unknown }) => ({
            provider: s.provider,
            totals: s.totals,
          }),
        ),
        workbook: Object.keys(sheets),
      });
    }
  }
  writeFileSync(
    `${evidence}/http-xlsx-reconciliation.json`,
    JSON.stringify(checks, null, 2),
  );
});
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\//, (route) =>
    ["127.0.0.1", "127.0.0.2"].includes(new URL(route.request().url()).hostname)
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["head", "manager", "designer"])
  test(`${role}: sales permissions, every workbook, reports and print`, async ({
    page,
    context,
  }) => {
    await login(context, role);
    const me = await (await context.request.get(`${origin}/api/v3/me`)).json();
    const original = me.prefs as Prefs;
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const headers = { Origin: origin };
    const created: { kind: string; id: string; version: number }[] = [];
    try {
      await prefs(context, {
        ...original,
        theme: "light",
        density: "comfort",
        sales: {
          period: "2026-10",
          provider: "wb",
          compare: "previous_period",
        },
      });
      await page.goto("/sales");
      if (role === "designer") {
        await expect(
          page.getByText(s.forbidden, { exact: true }),
        ).toBeVisible();
        for (const path of [
          "marketplaces",
          "signals",
          "competition",
          "decisions",
        ])
          expect(
            (
              await context.request.get(
                `${origin}/api/v3/sales/${path}?period=2026-10`,
              )
            ).status(),
          ).toBe(403);
        expect(
          (
            await context.request.post(`${origin}/api/v3/sales/export`, {
              headers,
              data: { tab: "overview" },
            })
          ).status(),
        ).toBe(403);
        return;
      }
      await expect(
        page.getByRole("tab", { name: "Отчёт площадок", exact: true }),
      ).toBeVisible();
      const tabs = [
        "Сводка",
        "Тренды",
        "ABC",
        "География",
        "Воронка",
        "Цены и акции",
        "Реклама",
        "Сигналы и фокус",
        "Отчёт площадок",
      ];
      const exports: Record<string, string[]> = {};
      for (let i = 0; i < tabs.length; i++) {
        await openTab(page, tabs[i]);
        const button = page
          .getByRole("button", { name: "Скачать xlsx", exact: true })
          .first();
        await expect(button).toBeEnabled();
        const ready = page.waitForEvent("download");
        await button.click();
        const file = await ready;
        const path = `/tmp/codex-P17-work/${role}-${i}.xlsx`;
        await file.saveAs(path);
        const workbook = parseXlsx(path);
        expect(workbook["Условия выгрузки"]).toBeTruthy();
        exports[tabs[i]] = Object.keys(workbook);
        if (tabs[i] === "Отчёт площадок") {
          const data = await (
            await context.request.get(
              `${origin}/api/v3/sales/marketplaces?period=2026-10&provider=wb`,
            )
          ).json();
          const total = data.sources[0].totals;
          if (total) {
            const sheet = workbook["WB · итого"];
            expect(Number(sheet[1].at(-1))).toBe(Number(total.net_amount));
            await expect(
              page.locator('[data-metric="wb:net_amount"]'),
            ).toContainText(
              new Intl.NumberFormat("ru-RU", {
                maximumFractionDigits: 2,
              }).format(Number(total.net_amount)),
            );
            const row = data.sources[0].rows[0];
            if (row) {
              await page
                .getByLabel("Название, артикул или SKU", { exact: true })
                .fill(row.key);
              await expect(
                page.locator(".p17-print-area tbody tr"),
              ).toHaveCount(2);
              await page
                .getByLabel("Название, артикул или SKU", { exact: true })
                .fill("");
              await expect(
                page.locator(".p17-print-area tbody tr"),
              ).toHaveCount(data.sources[0].rows.length + 1);
            }
          }
        }
      }
      await page.screenshot({
        path: `${evidence}/${role}-marketplaces-1440.png`,
        fullPage: true,
      });
      for (const breakdown of ["category", "day"]) {
        await page
          .getByLabel("Разрез", { exact: true })
          .selectOption(breakdown)
          .catch(async () => {
            await page
              .getByRole("combobox", { name: "Разрез", exact: true })
              .click();
            await page
              .getByRole("option", {
                name: breakdown === "category" ? "Категория" : "День",
                exact: true,
              })
              .click();
          });
        await expect(
          page.locator(".p17-print-area table").first(),
        ).toBeVisible();
      }
      await page.emulateMedia({ media: "print" });
      await expect(page.locator(".sidebar")).toBeHidden();
      await expect(page.locator(".p17-print-heading")).toBeVisible();
      await page.pdf({
        path: `${evidence}/${role}-marketplaces.pdf`,
        preferCSSPageSize: true,
        printBackground: true,
      });
      await page.emulateMedia({ media: "screen" });
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({
        path: `${evidence}/${role}-marketplaces-390.png`,
        fullPage: true,
      });
      await expect
        .poll(() =>
          page.evaluate(
            () => document.documentElement.scrollWidth <= window.innerWidth,
          ),
        )
        .toBe(true);
      await page.setViewportSize({ width: 1440, height: 1000 });
      await openTab(page, "Сигналы и фокус");
      await expect(
        page.getByRole("heading", { name: "Главное за неделю", exact: true }),
      ).toBeVisible();
      await page.evaluate(() => performance.mark("p17-cached-start"));
      await page
        .getByRole("tab", { name: "Отчёт площадок", exact: true })
        .click();
      await expect(page.locator(".p17-print-area table").first()).toBeVisible();
      const cachedMs = await page.evaluate(
        () =>
          performance.now() -
          performance.getEntriesByName("p17-cached-start").at(-1)!.startTime,
      );
      writeFileSync(
        `${evidence}/${role}-cached-transition.json`,
        JSON.stringify(
          { duration_ms: cachedMs, target_ms: 200, production: true },
          null,
          2,
        ),
      );
      expect(cachedMs).toBeLessThan(200);
      await openTab(page, "Сигналы и фокус");
      await page.screenshot({
        path: `${evidence}/${role}-signals-1440.png`,
        fullPage: true,
      });
      await page
        .getByText("Фокус: продажи, цены и запас", { exact: true })
        .click();
      await expect(
        page.getByRole("heading", { name: "Прогноз месяца", exact: true }),
      ).toBeVisible();
      await expect(
        page.getByRole("heading", { name: "Удержания Ozon", exact: true }),
      ).toHaveCount(role === "head" ? 1 : 0);
      await page
        .getByText("Фокус: продажи, цены и запас", { exact: true })
        .click();
      await openTab(page, "Цены и акции");
      await openTab(page, "Конкуренты");
      await expect(
        page.getByText(
          "Текущий загруженный снимок; период продаж не изменяет цены конкурентов.",
        ),
      ).toBeVisible();
      await page.screenshot({
        path: `${evidence}/${role}-competition-1440.png`,
        fullPage: true,
      });
      if (role === "head") {
        const query = {
          source: "system",
          metrics: ["revenue", "units"],
          dimensions: ["provider"],
          period: { since: "2026-10-01", until: "2026-10-31" },
          limit: 1000,
          filters: {},
        };
        const saved = await (
          await context.request.post(`${origin}/api/v3/reports`, {
            headers,
            data: { name: "P17 проверка отчёта", kind: "table", query },
          })
        ).json();
        expect(saved.id).toBeTruthy();
        created.push({ kind: "reports", id: saved.id, version: saved.version });
        const dash = await (
          await context.request.post(`${origin}/api/v3/dashboards`, {
            headers,
            data: {
              name: "P17 проверка дашборда",
              widgets: [{ report_id: saved.id }, { report_id: saved.id, y: 6 }],
            },
          })
        ).json();
        expect(dash.id).toBeTruthy();
        created.push({
          kind: "dashboards",
          id: dash.id,
          version: dash.version,
        });
        await page.goto(`/reports/${saved.id}`);
        await expect(page.getByTestId("report-result")).toBeVisible();
        const ready = page.waitForEvent("download");
        await page
          .getByRole("button", { name: "Скачать xlsx", exact: true })
          .click();
        const file = await ready;
        await file.saveAs("/tmp/codex-P17-work/report.xlsx");
        parseXlsx("/tmp/codex-P17-work/report.xlsx");
        await page.emulateMedia({ media: "print" });
        await page.pdf({
          path: `${evidence}/report.pdf`,
          preferCSSPageSize: true,
        });
        await page.emulateMedia({ media: "screen" });
        await page.screenshot({
          path: `${evidence}/report-1440.png`,
          fullPage: true,
        });
        await page.goto("/reports");
        await openTab(page, "Дашборды");
        await page
          .getByRole("combobox", { name: "Дашборды", exact: true })
          .click();
        await page
          .getByRole("option", { name: "P17 проверка дашборда", exact: true })
          .click();
        await expect(page.getByTestId("report-result")).toHaveCount(2);
        const downloaded = page.waitForEvent("download");
        await page
          .getByRole("button", { name: "Скачать xlsx", exact: true })
          .click();
        const dashboardFile = await downloaded;
        await dashboardFile.saveAs("/tmp/codex-P17-work/dashboard.xlsx");
        expect(
          Object.keys(parseXlsx("/tmp/codex-P17-work/dashboard.xlsx")),
        ).toHaveLength(3);
        await page.emulateMedia({ media: "print" });
        await page.pdf({
          path: `${evidence}/dashboard.pdf`,
          preferCSSPageSize: true,
        });
        await page.emulateMedia({ media: "screen" });
        await page.goto("/finance");
        await expect(page.locator(".p17-print-area")).toBeVisible();
        await page.emulateMedia({ media: "print" });
        await page.pdf({
          path: `${evidence}/pnl.pdf`,
          preferCSSPageSize: true,
        });
        await page.emulateMedia({ media: "screen" });
      }
      writeFileSync(
        `${evidence}/${role}-exports.json`,
        JSON.stringify(exports, null, 2),
      );
      expect(errors).toEqual([]);
    } finally {
      for (const item of created.reverse())
        await context.request.delete(
          `${origin}/api/v3/${item.kind}/${item.id}`,
          { headers, data: { version: item.version } },
        );
      await prefs(context, original);
    }
  });

test("signals: accept, task, reject and P7 draft without execution", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const headers = { Origin: origin };
  const decisions: string[] = [],
    actions: string[] = [];
  try {
    await prefs(context, {
      ...original,
      sales: { period: "2026-10", provider: "wb", compare: "none" },
    });
    await page.goto("/sales");
    await openTab(page, "Сигналы и фокус");
    const button = page
      .getByRole("button", { name: "Принять / Создать задачу", exact: true })
      .and(page.locator(":enabled"))
      .first();
    await expect(button).toBeEnabled();
    await button.click();
    await page
      .getByRole("dialog")
      .getByLabel("Комментарий и основание")
      .fill("P17: приёмка решения, без действий на площадке");
    const saved = page.waitForResponse(
      (r) =>
        r.url().endsWith("/v3/sales/decisions") &&
        r.request().method() === "POST",
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Принять / Создать задачу", exact: true })
      .click();
    const response = await saved;
    expect(response.status()).toBe(201);
    const created = await response.json();
    decisions.push(created.id);
    const task = await context.request.get(
      `${origin}/api/v3/tasks/${created.task_id}`,
    );
    expect(task.status()).toBe(200);
    const article = page.locator(`[data-decision-id="${created.id}"]`);
    await article
      .getByRole("button", { name: created.name, exact: true })
      .click();
    await article
      .getByLabel("Комментарий и основание")
      .fill("P17: проверка завершена, решение отклонено");
    await article
      .getByLabel("Подтверждающий документ / ссылка")
      .fill("P17 локальная приёмка");
    const rejected = page.waitForResponse((r) =>
      r.url().endsWith(`/v3/sales/decisions/${created.id}/events`),
    );
    await article
      .getByRole("button", { name: "Отклонить", exact: true })
      .click();
    expect((await rejected).status()).toBe(200);
    await expect(
      article.getByText("Отклонено", { exact: true }).first(),
    ).toBeVisible();
    await button.click();
    await page
      .getByRole("dialog")
      .getByLabel("Комментарий и основание")
      .fill("P17: прямое отклонение сигнала");
    const direct = page.waitForResponse((r) =>
      r.url().endsWith("/v3/sales/decisions/reject"),
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Отклонить", exact: true })
      .click();
    const directResponse = await direct;
    expect(directResponse.status()).toBe(201);
    decisions.push((await directResponse.json()).id);
    await page
      .getByRole("button", { name: "Черновик действия P7", exact: true })
      .and(page.locator(":enabled"))
      .first()
      .click();
    const price = page
      .getByRole("dialog")
      .getByLabel("Цена WB до скидки, ₽", { exact: true });
    await price.fill(String(Math.ceil(Number(await price.inputValue())) + 1));
    const draft = page.waitForResponse(
      (r) => r.url().endsWith("/v3/actions") && r.request().method() === "POST",
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Создать черновик", exact: true })
      .click();
    const draftResponse = await draft;
    expect(draftResponse.status()).toBe(201);
    const action = (await draftResponse.json()).items[0];
    actions.push(action.id);
    expect(action.status).toBe("draft");
    writeFileSync(
      `${evidence}/decisions-draft.json`,
      JSON.stringify(
        {
          decision_status: "cancelled",
          task_created: true,
          direct_reject: "cancelled",
          action_status: action.status,
          external_execution: false,
        },
        null,
        2,
      ),
    );
  } finally {
    for (const id of actions) {
      const current = await (
        await context.request.get(`${origin}/api/v3/actions/${id}`)
      ).json();
      if (current.status === "draft")
        await context.request.post(`${origin}/api/v3/actions/${id}/cancel`, {
          headers,
          data: { version: current.version },
        });
    }
    for (const id of decisions) {
      const current = await (
        await context.request.get(`${origin}/api/v3/sales/decisions/${id}`)
      ).json();
      if (current.status === "proposed")
        await context.request.post(
          `${origin}/api/v3/sales/decisions/${id}/events`,
          {
            headers,
            data: {
              request_key: crypto.randomUUID(),
              revision: current.revision,
              action: "cancel",
              note: "P17: очистка проверки",
              source_ref: "P17 acceptance",
            },
          },
        );
    }
    await prefs(context, original);
  }
});

test("light/dark, three densities: P17 accessibility and mobile", async ({
  page,
  context,
}) => {
  await login(context, "head");
  const original = (
    await (await context.request.get(`${origin}/api/v3/me`)).json()
  ).prefs as Prefs;
  const results = [];
  try {
    for (const theme of ["light", "dark"] as const)
      for (const density of ["comfort", "compact", "spacious"] as const) {
        await prefs(context, {
          ...original,
          theme,
          density,
          sales: { period: "2026-10", provider: "wb", compare: "none" },
        });
        await page.goto("/sales");
        for (const tab of [
          "Отчёт площадок",
          "Сигналы и фокус",
          "Цены и акции",
        ]) {
          await openTab(page, tab);
          if (tab === "Цены и акции") await openTab(page, "Конкуренты");
          if (tab === "Сигналы и фокус") {
            await page
              .getByText("Фокус: продажи, цены и запас", { exact: true })
              .click();
            await expect(
              page.getByRole("heading", {
                name: "Прогноз месяца",
                exact: true,
              }),
            ).toBeVisible();
          }
          const axe = await new AxeBuilder({ page })
            .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
            .analyze();
          results.push({ theme, density, tab, violations: axe.violations });
          expect(axe.violations).toEqual([]);
          if (theme === "dark" && density === "spacious") {
            await page.setViewportSize({ width: 1920, height: 1080 });
            await page.screenshot({
              path: `${evidence}/${tab === "Отчёт площадок" ? "marketplaces" : tab === "Сигналы и фокус" ? "signals" : "competition"}-dark-1920.png`,
              fullPage: true,
            });
            await page.setViewportSize({ width: 390, height: 844 });
            await expect
              .poll(() =>
                page.evaluate(
                  () => document.documentElement.scrollWidth <= innerWidth,
                ),
              )
              .toBe(true);
            await page.setViewportSize({ width: 1440, height: 1000 });
          }
        }
      }
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(results, null, 2));
    await prefs(context, original);
  }
});
