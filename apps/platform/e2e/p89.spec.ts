import {
  test,
  expect,
  type Page,
  type BrowserContext,
  type APIRequestContext,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { shell as s } from "../src/i18n/shell";
import { t } from "../src/sections/tables/copy";
import { r } from "../src/sections/reports/copy";
import type { components } from "../src/api/schema";
const defaultQuery = {
  source: "system",
  metrics: ["revenue"],
  dimensions: ["month", "provider"],
  period: { since: "2026-09-01", until: "2026-10-31" },
  compare: null,
  limit: 1000,
  filters: {},
};
type Detail = components["schemas"]["TableDetail"];
type Row = components["schemas"]["RowOut"];
type Prefs = components["schemas"]["Prefs"];
type Run = components["schemas"]["RunOut"];
const origin = process.env.P1089FIX_ORIGIN ?? "http://127.0.0.1:13112";
const evidence = process.env.P1089FIX_EVIDENCE
  ? `${process.env.P1089FIX_EVIDENCE}/P89ui/`
  : new URL("../../../docs/platform/reports/P89ui-evidence/", import.meta.url)
      .pathname;
const accounts = Object.fromEntries(
  readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const i = line.indexOf("=");
      return [line.slice(0, i), line.slice(i + 1)];
    }),
);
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
  return (await context.request.get(`${origin}/api/v3/me`)).json();
}
async function write(
  request: APIRequestContext,
  method: "post" | "put" | "patch" | "delete",
  path: string,
  data: unknown,
) {
  const response = await request[method](`${origin}/api/v3${path}`, {
    headers: { Origin: origin },
    data,
  });
  expect(
    response.status(),
    `${method} ${path}: ${response.status()}`,
  ).toBeLessThan(300);
  return response.json();
}
async function cleanup(request: APIRequestContext, path: string) {
  const response = await request.get(`${origin}/api/v3${path}`);
  if (response.ok())
    await write(request, "delete", path, {
      version: (await response.json()).version,
    });
}
async function choose(page: Page, name: string, value: string) {
  await page.getByRole("combobox", { name, exact: true }).click();
  await page.getByRole("option", { name: value, exact: true }).click();
}
async function settle(page: Page) {
  await expect(page.locator("main")).toBeVisible();
  await expect(page.locator("main .skeleton-wrap")).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  await page
    .locator("[data-sonner-toast] [data-close-button]")
    .evaluateAll((buttons) =>
      buttons.forEach((button) => (button as HTMLButtonElement).click()),
    );
  await page.mouse.move(0, 0);
  await page.waitForTimeout(200);
}
async function gridEdit(page: Page, value: string, x = 110, y = 60) {
  const canvas = page.locator(".p89-grid canvas").first();
  await canvas.click({ position: { x, y }, force: true });
  if (
    !(await page
      .getByRole("textbox", { name: t.editCell, exact: true })
      .count())
  )
    await page.keyboard.press("Enter");
  await page
    .getByRole("textbox", { name: t.editCell, exact: true })
    .fill(value);
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("textbox", { name: t.editCell, exact: true }),
  ).toHaveCount(0);
}
test.afterEach(async ({ page }, info) => {
  if (!process.env.P1089FIX_WORK && info.status !== info.expectedStatus) {
    await page.screenshot({ path: "/tmp/codex-P89ui-work/failure.png" });
    writeFileSync(
      "/tmp/codex-P89ui-work/failure.txt",
      await page.locator("main").innerText(),
    );
  }
});
test.beforeEach(async ({ context, page }) => {
  page.setDefaultTimeout(10000);
  mkdirSync(evidence, { recursive: true });
  await context.route(/^https?:\/\//, (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});
for (const role of ["manager", "designer"])
  test(`${role}: live tables/reports respect role catalog`, async ({
    page,
    context,
  }) => {
    const me = await login(context, role);
    await page.goto("/tables");
    await expect(page.getByTestId("tables-list")).toBeVisible();

    await page.goto("/reports");
    await page.getByRole("button", { name: r.new, exact: true }).click();
    const catalog = await (
      await context.request.get(`${origin}/api/v3/reports/catalog`)
    ).json();
    const financial = me.permissions.includes("finance.read");
    expect(
      catalog.metrics.some((m: { key: string }) => m.key === "revenue"),
    ).toBe(financial);
    if (!financial)
      await expect(
        page.getByRole("checkbox", { name: "Выручка", exact: true }),
      ).toHaveCount(0);
    await settle(page);
    await expect(page.locator("main")).not.toContainText(t.failed);
  });
test("head: live checklist import, edit, conflict, views, history, mock AI 20 rows", async ({
  page,
  context,
}) => {
  await login(context);
  let tableId = "";
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await page.goto("/tables");
    await page.getByRole("button", { name: t.import, exact: true }).click();
    await page
      .getByLabel(t.file, { exact: true })
      .setInputFiles(
        "/home/vishnia/Foodautoteam-wt/fixtures/PnL_SlimTeam_cheklist 3.xlsx",
      );
    await page.getByRole("button", { name: t.preview, exact: true }).click();
    await expect(page.getByRole("dialog")).toContainText("98");
    const applied = page.waitForResponse(
      (response) => response.url().endsWith("/tables/import/apply"),
      { timeout: 15000 },
    );
    await page
      .getByRole("dialog")
      .getByLabel(t.name, { exact: true })
      .fill("P89ui Чеклист");
    await page.getByRole("button", { name: t.apply, exact: true }).click();
    const table: Detail = await (await applied).json();
    tableId = table.id;
    await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
    await expect(page.getByTestId("table-screen")).toContainText("98");
    // Append a typed test column to the real imported 98-SKU checklist.
    await write(context.request, "post", `/tables/${tableId}/columns`, {
      key: "note_ui",
      title: "Заметка",
      type: "text",
      position: 0,
    });
    await page.reload();
    const rows: Row[] = (
      await (
        await context.request.get(
          `${origin}/api/v3/tables/${tableId}/rows?limit=500`,
        )
      ).json()
    ).items;
    const first = table.columns[0];
    // Edit an existing writable text column, using the actual grid editor.
    if (first.type === "text") {
      const patched = page.waitForResponse(
        (response) =>
          response.url().endsWith(`/tables/${tableId}/cells`) &&
          response.request().method() === "PATCH",
        { timeout: 15000 },
      );
      await gridEdit(page, "P89ui проверено");
      expect((await patched).status()).toBe(200);
    }
    await page.getByRole("button", { name: t.actions, exact: true }).click();
    await page.getByRole("menuitem", { name: t.history, exact: true }).click();
    await expect(page.getByRole("dialog")).toContainText(t.before);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Закрыть", exact: true })
      .click();
    // A 409 must refresh the actual server value and preserve an understandable message.
    let stale = true;
    await page.route(`**/v3/tables/${tableId}/cells`, async (route) => {
      if (!stale) {
        await route.continue();
        return;
      }
      stale = false;
      const body = route.request().postDataJSON();
      const result = await context.request.patch(
        `${origin}/api/v3/tables/${tableId}/cells`,
        {
          headers: { Origin: origin },
          data: {
            edits: body.edits.map((edit: { version: number }) => ({
              ...edit,
              version: Math.max(1, edit.version - 1),
            })),
          },
        },
      );
      await route.fulfill({ response: result });
    });
    if (first.type === "text") {
      await gridEdit(page, "Конфликтная правка");
      await expect(page.getByTestId("table-screen")).toContainText(t.conflict);
    }
    await page.unroute(`**/v3/tables/${tableId}/cells`);
    await page.getByText(t.advanced, { exact: true }).click();
    await page
      .getByLabel(t.viewName, { exact: true })
      .fill("P89ui сохранённый вид");
    await page.getByRole("button", { name: t.saveView, exact: true }).click();
    await expect(
      page.getByRole("combobox", { name: t.view, exact: true }),
    ).toContainText("P89ui сохранённый вид");
    const aiColumn = await write(
      context.request,
      "post",
      `/tables/${tableId}/columns`,
      {
        key: "ai_ui",
        title: "ИИ проверка",
        type: "ai",
        config: { prompt: `Проверь {${first.key}}`, result_type: "text" },
      },
    );
    let mockRuns: Run[] = [];
    await page.route(`**/v3/tables/${tableId}/ai-run`, async (route) => {
      const body = route.request().postDataJSON();
      expect(body.column).toBe("ai_ui");
      mockRuns = rows.slice(0, 20).map((row) => ({
        id: `mock-${row.id}`,
        row_id: row.id,
        column_id: aiColumn.id,
        status: "done",
        output: { value: "Проверить доставку" },
        error: null,
        job_id: "mock",
        prompt_hash: "a".repeat(64),
        created_at: new Date().toISOString(),
        finished_at: new Date().toISOString(),
      }));
      await route.fulfill({ status: 202, json: { items: mockRuns } });
    });
    await page.route(`**/v3/tables/${tableId}/ai-runs?**`, (route) =>
      route.fulfill({ json: { items: mockRuns, next_cursor: null } }),
    );
    await page.route(
      `**/v3/tables/${tableId}/ai-runs/accept`,
      async (route) => {
        const body = route.request().postDataJSON();
        mockRuns = mockRuns.map((run) =>
          body.run_ids.includes(run.id)
            ? { ...run, status: body.decision }
            : run,
        );
        await route.fulfill({ json: { items: mockRuns } });
      },
    );
    await page.reload();
    await page.getByRole("button", { name: t.runEmpty, exact: true }).click();
    await expect(page.locator(".p89-suggestion")).toHaveCount(20);
    await page
      .getByRole("button", { name: t.reject, exact: true })
      .first()
      .click();
    await expect(page.locator(".p89-suggestion")).toHaveCount(19);
    await page.getByRole("button", { name: t.acceptAll, exact: true }).click();
    await expect(page.locator(".p89-suggestion")).toHaveCount(0);
    expect(mockRuns.filter((run) => run.status === "accepted")).toHaveLength(
      19,
    );
    expect(errors).toEqual([]);
  } finally {
    if (tableId) await cleanup(context.request, `/tables/${tableId}`);
  }
});
test("head: report builder live September/October totals, save, dashboard and mock summary", async ({
  page,
  context,
}) => {
  await login(context);
  let reportId = "",
    dashboardId = "";
  try {
    await page.goto("/reports");
    await page.getByRole("button", { name: r.new, exact: true }).click();
    await expect(page.getByTestId("report-result")).toBeVisible();
    const result = await (
      await context.request.post(`${origin}/api/v3/reports/query`, {
        headers: { Origin: origin },
        data: defaultQuery,
      })
    ).json();
    const reconciliation = [];
    for (const month of ["2026-09", "2026-10"]) {
      const sales = await (
        await context.request.get(
          `${origin}/api/v3/sales/overview?period=${month}&compare=none`,
        )
      ).json();
      for (const provider of sales.providers) {
        const row = result.rows.find(
          (row: { dimensions: { month: string; provider: string } }) =>
            row.dimensions.month === `${month}-01` &&
            row.dimensions.provider === provider.provider,
        );
        expect(row).toBeTruthy();
        const reportValue =
          row.metrics.revenue.value ?? row.metrics.revenue.known_value;
        const salesValue =
          provider.current.revenue.value ??
          provider.current.revenue.known_value;
        expect(Number(reportValue)).toBeCloseTo(Number(salesValue), 2);
        reconciliation.push({
          month,
          provider: provider.provider,
          report: reportValue,
          sales: salesValue,
          difference: Number(reportValue) - Number(salesValue),
          complete: row.metrics.revenue.complete,
        });
      }
    }
    writeFileSync(
      `${evidence}/reconciliation.json`,
      JSON.stringify(reconciliation, null, 2),
    );
    await page
      .getByLabel(r.name, { exact: true })
      .fill("P89ui Выручка сентябрь–октябрь 2026");
    const saved = page.waitForResponse(
      (response) =>
        response.url().endsWith("/v3/reports") &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: r.save, exact: true }).click();
    reportId = (await (await saved).json()).id;
    await expect(
      page.getByRole("button", { name: r.requestSummary, exact: true }),
    ).toBeEnabled();
    const job = {
      id: "mock-summary",
      task_code: "report_summary",
      subject_id: `${reportId}:1`,
      status: "queued",
      result: null,
      error: null,
      decision: null,
      rating: null,
      created_at: new Date().toISOString(),
      finished_at: null,
    };
    await page.route(`**/v3/reports/${reportId}/summary`, (route) =>
      route.fulfill({ status: 202, json: job }),
    );
    await page.route(
      `**/v3/reports/${reportId}/summary/mock-summary`,
      (route) =>
        route.fulfill({
          json: {
            ...job,
            status: "done",
            result: {
              headline: "Данные двух месяцев проверены",
              points: ["Расхождение отсутствует"],
              limitations: [],
            },
          },
        }),
    );
    await page
      .getByRole("button", { name: r.requestSummary, exact: true })
      .click();
    await expect(page.locator("main")).toContainText(
      "Данные двух месяцев проверены",
    );
    for (const kind of [
      "Таблица",
      "Сводная",
      "Линия",
      "Столбцы",
      "KPI",
      "Водопад",
    ]) {
      await page.getByRole("tab", { name: kind, exact: true }).click();
      await expect(page.getByTestId("report-result")).toBeVisible();
    }
    await page.getByRole("button", { name: r.schedule, exact: true }).click();
    await expect(page.getByRole("dialog")).toContainText(r.time);
    await expect(
      page.getByRole("button", { name: /Отправить пробно/ }),
    ).toHaveCount(0);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Закрыть", exact: true })
      .click();
    await page.getByRole("button", { name: r.back, exact: true }).click();
    await page.getByRole("tab", { name: r.dashboards, exact: true }).click();
    await page
      .getByLabel(r.dashboardName, { exact: true })
      .fill("P89ui дашборд");
    const created = page.waitForResponse(
      (response) =>
        response.url().endsWith("/v3/dashboards") &&
        response.request().method() === "POST",
    );
    await page
      .getByRole("button", { name: r.createDashboard, exact: true })
      .click();
    dashboardId = (await (await created).json()).id;
    await choose(page, r.report, "P89ui Выручка сентябрь–октябрь 2026");
    await page.getByRole("button", { name: r.addWidget, exact: true }).click();
    await page
      .getByRole("spinbutton", { name: `${r.width} 1`, exact: true })
      .fill("12");
    await page
      .getByRole("button", { name: r.saveDashboard, exact: true })
      .click();
    await expect(page.locator(".p89-widget")).toHaveCount(1);
    const dashboard = await (
      await context.request.get(`${origin}/api/v3/dashboards/${dashboardId}`)
    ).json();
    expect(dashboard.widgets[0].width).toBe(12);
  } finally {
    if (dashboardId)
      await cleanup(context.request, `/dashboards/${dashboardId}`);
    if (reportId) await cleanup(context.request, `/reports/${reportId}`);
  }
});
test("head: P1 pairs, light/dark × three densities and collaboration", async ({
  page,
  context,
  browser,
}) => {
  const me = await login(context),
    original: Prefs = me.prefs;
  let tableId = "";
  const checks: unknown[] = [],
    measurements: Record<string, unknown> = {};
  const other = await browser.newContext({ baseURL: origin });
  try {
    const file = readFileSync(
      "/home/vishnia/Foodautoteam-wt/fixtures/PnL_SlimTeam_cheklist 3.xlsx",
    );
    const preview = await (
      await context.request.post(
        `${origin}/api/v3/tables/import?filename=checklist.xlsx`,
        {
          headers: {
            Origin: origin,
            "Content-Type": "application/octet-stream",
          },
          data: file,
        },
      )
    ).json();
    expect(preview.row_count).toBe(98);
    const table: Detail = await write(
      context.request,
      "post",
      "/tables/import/apply",
      {
        name: "P89ui Себестоимость SKU",
        preview: preview.preview,
        preview_hash: preview.preview_hash,
        acl: {
          read: ["head", "marketplace_manager"],
          write: ["head", "marketplace_manager"],
        },
      },
    );
    tableId = table.id;
    // The screenshot fixture is the actual 98-SKU checklist, without applying a P&L binding.
    for (const theme of ["light", "dark"] as const)
      for (const density of ["compact", "comfort", "spacious"] as const) {
        await write(context.request, "put", "/me/prefs", {
          ...original,
          theme,
          density,
          direction: "a",
          accent: "green",
          open_tabs: [],
        });
        await page.goto(`/tables/${tableId}`);
        await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
        await settle(page);
        const tablesAxe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        checks.push({
          screen: "tables",
          theme,
          density,
          violations: tablesAxe.violations,
        });
        expect(tablesAxe.violations).toEqual([]);
        await page.screenshot({
          path: `${evidence}/tables-${theme}-${density}-1440.png`,
        });
        await page.goto("/reports");
        await page.getByRole("button", { name: r.new, exact: true }).click();
        await expect(page.getByTestId("report-result")).toBeVisible();
        await settle(page);
        const reportsAxe = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        checks.push({
          screen: "reports",
          theme,
          density,
          violations: reportsAxe.violations,
        });
        expect(reportsAxe.violations).toEqual([]);
        await page.screenshot({
          path: `${evidence}/reports-${theme}-${density}-1440.png`,
        });
      }
    await write(context.request, "put", "/me/prefs", {
      ...original,
      theme: "light",
      density: "comfort",
      direction: "a",
      accent: "green",
      open_tabs: [],
    });
    for (const screen of ["tables", "reports"]) {
      await page.goto(
        `/lab/screens/${screen}?theme=light&density=comfort&direction=a&accent=green`,
      );
      await settle(page);
      if (screen === "tables")
        await expect(page.locator("canvas").first()).toBeVisible();
      else await expect(page.locator(".chart svg").first()).toBeVisible();
      await page.screenshot({
        path: `${evidence}/P1-${screen}-light-comfort-1440.png`,
      });
    }
    for (const width of [1920, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      for (const screen of ["tables", "reports"]) {
        await page.goto(
          screen === "tables" ? `/tables/${tableId}` : "/reports",
        );
        if (screen === "reports")
          await page.getByRole("button", { name: r.new, exact: true }).click();
        if (screen === "tables")
          await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
        else await expect(page.getByTestId("report-result")).toBeVisible();
        await settle(page);
        await page.screenshot({
          path: `${evidence}/${screen}-light-comfort-${width}.png`,
        });
        expect(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        ).toBe(true);
      }
    }
    await page.setViewportSize({ width: 1440, height: 1000 });
    // Head sees another person's edit through table_changed/SSE or the 4 s fallback.
    await page.goto(`/tables/${tableId}`);
    await settle(page);
    await login(other, "manager");
    const rows: Row[] = (
      await (
        await context.request.get(
          `${origin}/api/v3/tables/${tableId}/rows?limit=500`,
        )
      ).json()
    ).items;
    const key = table.columns.find((c) => c.type === "text")!.key;
    const updateReceived = page.waitForResponse(
      async (response) =>
        response.url().includes(`/tables/${tableId}/rows?`) &&
        response.status() === 200 &&
        (await response.json()).items.some(
          (row: Row) => row.cells[key] === "P89ui совместная правка",
        ),
      { timeout: 5000 },
    );
    const start = Date.now();
    await write(other.request, "patch", `/tables/${tableId}/cells`, {
      edits: [
        {
          row_id: rows[0].id,
          key,
          value: "P89ui совместная правка",
          version: rows[0].version,
        },
      ],
    });
    await updateReceived;
    await page
      .locator(".p89-grid canvas")
      .first()
      .dblclick({ position: { x: 110, y: 60 }, force: true });
    await expect(
      page.getByRole("textbox", { name: t.editCell, exact: true }),
    ).toHaveValue("P89ui совместная правка");
    await page.keyboard.press("Escape");
    console.log("P89: collaboration verified");
    measurements.collaborationMs = Date.now() - start;
    expect(measurements.collaborationMs).toBeLessThan(5000);
    // Revisit the cached registry through SPA navigation and wait for a paint.
    await page.getByRole("button", { name: t.back, exact: true }).click();
    await expect(page.getByTestId("tables-list")).toBeVisible();
    await page
      .getByRole("link", { name: s.sections.reports, exact: true })
      .click();
    await page.getByRole("button", { name: r.new, exact: true }).click();
    await page
      .getByRole("link", { name: s.sections.tables, exact: true })
      .click();
    const cacheTimes: number[] = [];
    for (let i = 0; i < 5; i++) {
      await page
        .getByRole("link", { name: s.sections.reports, exact: true })
        .click();
      cacheTimes.push(
        await page.evaluate(async () => {
          const start = performance.now();
          const link =
            document.querySelector<HTMLAnchorElement>('a[href="/tables"]')!;
          link.click();
          while (!document.querySelector('[data-testid="tables-list"]'))
            await new Promise<void>((resolve) =>
              requestAnimationFrame(() => resolve()),
            );
          await new Promise<void>((resolve) =>
            requestAnimationFrame(() => resolve()),
          );
          return performance.now() - start;
        }),
      );
    }
    console.log("P89: cached navigation verified");
    measurements.cachedNavigationMs = cacheTimes;
    expect(Math.max(...cacheTimes)).toBeLessThan(200);
  } finally {
    writeFileSync(`${evidence}/axe.json`, JSON.stringify(checks, null, 2));
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify(measurements, null, 2),
    );
    await other.close();
    if (tableId) await cleanup(context.request, `/tables/${tableId}`);
    await write(context.request, "put", "/me/prefs", original);
  }
});
test("head: money/date/select editors, block paste, fill-down, formulas and table report source", async ({
  page,
  context,
}) => {
  const me = await login(context);
  let tableId = "";
  try {
    await write(context.request, "put", "/me/prefs", {
      ...me.prefs,
      density: "comfort",
    });
    const table: Detail = await write(context.request, "post", "/tables", {
      name: "P89ui редакторы",
      description: "Проверка типов",
    });
    tableId = table.id;
    for (const [position, column] of [
      { key: "cost", title: "Стоимость", type: "money" },
      { key: "day", title: "Дата", type: "date" },
      {
        key: "status",
        title: "Статус",
        type: "select",
        config: { choices: ["Новый", "Готово"] },
      },
    ].entries())
      await write(context.request, "post", `/tables/${tableId}/columns`, {
        ...column,
        position,
      });
    await write(context.request, "post", `/tables/${tableId}/rows`, {
      rows: [
        { cells: { cost: 100, day: "2026-01-01", status: "Новый" } },
        { cells: { cost: 200, day: "2026-01-02", status: "Новый" } },
      ],
    });
    const rows = async () =>
      (
        await (
          await context.request.get(`${origin}/api/v3/tables/${tableId}/rows`)
        ).json()
      ).items as Row[];
    await page.goto(`/tables/${tableId}`);
    await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
    await gridEdit(page, "1 234,56");
    await expect.poll(async () => (await rows())[0].cells.cost).toBe(123456);
    await gridEdit(page, "15.11.2026", 270);
    await expect
      .poll(async () => (await rows())[0].cells.day)
      .toBe("2026-11-15");
    await page
      .locator(".p89-grid canvas")
      .first()
      .dblclick({ position: { x: 430, y: 60 }, force: true });
    await page
      .getByRole("combobox", { name: t.editCell, exact: true })
      .selectOption("Готово");
    await page.keyboard.press("Enter");
    await expect
      .poll(async () => (await rows())[0].cells.status)
      .toBe("Готово");
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    const canvas = page.locator(".p89-grid canvas").first();
    await canvas.click({ position: { x: 110, y: 60 }, force: true });
    await page.evaluate(() =>
      navigator.clipboard.writeText("12,34\t16.11.2026\n56,78\t17.11.2026"),
    );
    await page.keyboard.press("Control+v");
    await expect
      .poll(async () => (await rows()).map((row) => row.cells.cost))
      .toEqual([1234, 5678]);
    await canvas.focus();
    await page.keyboard.press("Shift+ArrowDown");
    await page.keyboard.press("Control+d");
    await expect
      .poll(async () => (await rows()).map((row) => row.cells.cost))
      .toEqual([1234, 1234]);
    await page.getByRole("button", { name: t.addColumn, exact: true }).click();
    await page
      .getByRole("dialog")
      .getByLabel(t.key, { exact: true })
      .fill("formula_ui");
    await page
      .getByRole("dialog")
      .getByLabel(t.name, { exact: true })
      .fill("Формула");
    await choose(page, t.type, t.types.formula);
    await page.getByLabel(t.expression, { exact: true }).fill("{cost}+");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.save, exact: true })
      .click();
    await expect(
      page.getByLabel(t.expression, { exact: true }),
    ).toHaveAttribute("aria-invalid", "true");
    await page.getByLabel(t.expression, { exact: true }).fill("{cost}/100");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: t.save, exact: true })
      .click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await write(context.request, "post", `/tables/${tableId}/columns`, {
      key: "photo_ui",
      title: "Фото",
      type: "text",
      position: 4,
    });
    const first = (await rows())[0];
    await write(context.request, "patch", `/tables/${tableId}/cells`, {
      edits: [
        {
          row_id: first.id,
          key: "photo_ui",
          value: "/icon-192.png",
          version: first.version,
        },
      ],
    });
    await page.reload();
    await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
    await page.getByRole("tab", { name: t.kanban, exact: true }).click();
    await page.getByText(t.advanced, { exact: true }).click();
    await page
      .locator(".p89-view-settings")
      .getByRole("combobox", { name: t.group, exact: true })
      .click();
    await page.getByRole("option", { name: "Статус", exact: true }).click();
    await expect(page.locator(".kanban")).toBeVisible();
    await page.getByRole("tab", { name: t.gallery, exact: true }).click();
    await choose(page, t.photoColumn, "Фото");
    await expect(page.locator(".p89-cards img")).toHaveCount(1);
    await expect(page.locator(".p89-cards img")).toHaveJSProperty(
      "naturalWidth",
      192,
    );
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: t.actions, exact: true }).click();
    await page.getByRole("menuitem", { name: t.export, exact: true }).click();
    expect((await download).suggestedFilename()).toMatch(/\.xlsx$/);
    await page.goto("/reports");
    await page.getByRole("button", { name: r.new, exact: true }).click();
    await choose(page, r.source, "P89ui редакторы");
    await expect(page.getByTestId("report-result")).toBeVisible();
    await expect(page.getByTestId("report-result")).toContainText("24,68");
    await expect(page.locator("main")).not.toContainText(t.failed);
  } finally {
    if (tableId) await cleanup(context.request, `/tables/${tableId}`);
    await write(context.request, "put", "/me/prefs", me.prefs);
  }
});

test("head: 10000 rows cursor loading, frame budget and editing after scroll", async ({
  page,
  context,
}) => {
  const me = await login(context);
  const measurements = JSON.parse(
    readFileSync(`${evidence}/performance.json`, "utf8"),
  ) as Record<string, unknown>;
  try {
    // A separate API-created table tests cursor loading and edits at 10k rows.
    const stress: Detail = await write(context.request, "post", "/tables", {
      name: "P89ui нагрузка 10000",
      description: "Временная таблица проверки",
    });
    try {
      await write(context.request, "post", `/tables/${stress.id}/columns`, {
        key: "name",
        title: "Товар",
        type: "text",
      });
      await write(context.request, "post", `/tables/${stress.id}/columns`, {
        key: "cost",
        title: "Себестоимость",
        type: "money",
        position: 1,
      });
      for (let offset = 0; offset < 10000; offset += 500)
        await write(context.request, "post", `/tables/${stress.id}/rows`, {
          rows: Array.from({ length: 500 }, (_, i) => ({
            cells: {
              name: `Нагрузочная строка ${offset + i + 1}`,
              cost: 12345,
            },
          })),
        });
      console.log("P89: 10000 rows created");
      await page.goto(`/tables/${stress.id}`);
      await expect(page.locator(".p89-grid canvas").first()).toBeVisible();
      for (let count = 500; count < 10000; count += 500) {
        await page.getByRole("button", { name: t.more, exact: true }).click();
        await expect(
          page.locator(".row-between").filter({ hasText: t.loaded }).first(),
        ).toContainText(String(count + 500));
      }
      expect(
        await page
          .locator(".p89-grid .dvn-scroller")
          .evaluate((el) => el.scrollHeight),
      ).toBeGreaterThan(200000);
      await page.locator(".p89-grid canvas").first().scrollIntoViewIfNeeded();
      const frames = await page.evaluate(async () => {
        const scroller = document.querySelector<HTMLElement>(
          ".p89-grid .dvn-scroller",
        )!;
        let previous = performance.now();
        const frames: number[] = [];
        for (let i = 0; i < 180; i++) {
          await new Promise<void>((resolve) =>
            requestAnimationFrame(() => resolve()),
          );
          const now = performance.now();
          if (i > 10) frames.push(now - previous);
          previous = now;
          scroller.scrollTop = 1000 + i * 40;
        }
        frames.sort((a, b) => a - b);
        return {
          p95: frames[Math.floor(frames.length * 0.95)],
          max: frames.at(-1),
          samples: frames.length,
        };
      });
      console.log("P89: 10000 rows loaded; frame p95", frames.p95);
      measurements.frames = frames;
      expect(frames.p95).toBeLessThan(25);
      await page.locator(".p89-grid .dvn-scroller").evaluate((el) => {
        el.scrollTop = 0;
      });
      await page.waitForTimeout(250);
      await gridEdit(page, "P89ui правка на 10000 строках");
      await expect
        .poll(
          async () =>
            (
              await (
                await context.request.get(
                  `${origin}/api/v3/tables/${stress.id}/rows?limit=1`,
                )
              ).json()
            ).items[0].cells.name,
        )
        .toBe("P89ui правка на 10000 строках");
      await page.screenshot({
        path: `${evidence}/tables-stress-10000-1440.png`,
      });
    } finally {
      await cleanup(context.request, `/tables/${stress.id}`);
    }
  } finally {
    writeFileSync(
      `${evidence}/performance.json`,
      JSON.stringify(measurements, null, 2),
    );
    await write(context.request, "put", "/me/prefs", me.prefs);
  }
});
