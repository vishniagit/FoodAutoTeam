import { test, expect, type BrowserContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { charts as c } from "../src/i18n/charts";
import { r } from "../src/sections/reports/copy";
import { t } from "../src/sections/tables/copy";
const origin = process.env.F6B_BASE_ORIGIN || "http://127.0.0.1:13158";
const evidence =
  process.env.F6B_EVIDENCE ||
  new URL("../../../docs/platform/reports/F6b-evidence/", import.meta.url)
    .pathname;
mkdirSync(evidence, { recursive: true });
const accounts =
  process.env.F6B_FIXTURES === "true"
    ? {}
    : Object.fromEntries(
        readFileSync("/home/vishnia/Foodautoteam-stand/accounts.env", "utf8")
          .split("\n")
          .filter((l) => l.includes("="))
          .map((l) => {
            const n = l.indexOf("=");
            return [l.slice(0, n), l.slice(n + 1).replace(/^["']|["']$/g, "")];
          }),
      );
async function setup(context: BrowserContext, role = "head") {
  const fixture = process.env.F6B_FIXTURES === "true";
  let me;
  if (fixture) {
    await context.setExtraHTTPHeaders({ "X-F6b-Role": role });
    me = await (
      await context.request.get(origin + "/api/v3/me", {
        headers: { "X-F6b-Role": role },
      })
    ).json();
    expect(me.tenant_id).toBe("pa1");
  } else {
    const login = await context.request.post(origin + "/api/auth/local/login", {
      headers: { Origin: origin },
      data: {
        login: "stand-" + role,
        password: accounts[`STAND_${role.toUpperCase()}_PASSWORD`],
      },
    });
    expect(login.status()).toBe(200);
    me = await (await context.request.get(origin + "/api/v3/me")).json();
  }
  await context.route("**/*", async (route) => {
    const req = route.request(),
      url = new URL(req.url());
    if (
      !["127.0.0.1", "127.0.0.2", "localhost"].includes(url.hostname) &&
      !["data:", "blob:"].includes(url.protocol)
    )
      return route.abort();
    if (
      url.pathname.startsWith("/api/v3/charts/preferences/") &&
      req.method() === "GET"
    )
      return route.fulfill({ json: {} });
    if (url.pathname === "/api/v3/events")
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: ": fixture\n\n",
      });
    if (url.pathname === "/api/v3/me" && req.method() === "GET")
      return route.fulfill({
        json: {
          ...me,
          prefs: {
            ...me.prefs,
            theme: "light",
            density: "comfort",
            charts: {},
            open_tabs: [],
            sales: {
              period: "2026-10",
              provider: "all",
              compare: "previous_period",
            },
            help_progress: {
              "shell-v1": "skipped",
              "home-v1": "skipped",
              "sales-v1": "skipped",
              "reports-v1": "skipped",
              "tables-v1": "skipped",
            },
          },
        },
      });
    if (
      ["PUT", "PATCH", "DELETE"].includes(req.method()) ||
      (req.method() === "POST" &&
        ![
          "/api/auth/local/login",
          "/api/v3/reports/query",
          "/api/v3/reports/chart-guidance",
        ].includes(url.pathname))
    )
      return route.fulfill({ status: 200, json: {} });
    return route.continue();
  });
  return me;
}
for (const role of ["head", "manager", "designer"])
  test(`${role}: chart and report rights remain unchanged`, async ({
    context,
    page,
  }) => {
    await setup(context, role);
    const body = { period: { since: "2026-10-01", until: "2026-10-31" } };
    const result = await context.request.post(
      origin + "/api/v3/reports/chart-guidance",
      { headers: { Origin: origin, "X-F6b-Role": role }, data: body },
    );
    expect(result.status()).toBe(role === "head" ? 200 : 403);
    await page.goto("/sales?compare=none");
    if (role === "designer")
      await expect(page.locator('[data-chart-id="sales.daily"]')).toHaveCount(
        0,
      );
    else {
      const chart = page.locator('[data-chart-id="sales.daily"]');
      await expect(chart.getByRole("group", { name: c.view })).toBeVisible();
      await expect(chart.locator(".chart-previous-legend")).toHaveCount(0);
      await page
        .getByRole("combobox", { name: "Сравнение", exact: true })
        .first()
        .click();
      await page
        .getByRole("option", { name: "Прошлый период", exact: true })
        .click();
      await expect(chart.locator(".chart-previous-legend")).toHaveCount(1);
      await chart
        .getByRole("button", { name: c.views.percent, exact: true })
        .click();
      await chart
        .getByRole("button", { name: c.views.bar, exact: true })
        .click();
      if (role === "head")
        await expect(chart.locator(".chart-total")).toContainText("₽");
    }
    await page.goto("/reports?tab=builder");
    await expect(page.getByTestId("reports-screen")).toBeVisible();
  });
test("calendar comparison and each chart view retain drill context", async ({
  context,
  page,
}) => {
  await setup(context);
  const res = await context.request.post(origin + "/api/v3/reports/query", {
    headers: { Origin: origin, "X-F6b-Role": "head" },
    data: {
      metrics: ["revenue"],
      dimensions: ["month"],
      period: { since: "2026-09-01", until: "2026-10-31" },
      compare: "previous_period",
    },
  });
  expect(res.status()).toBe(200);
  expect((await res.json()).previous_period).toEqual({
    since: "2026-07-01",
    until: "2026-08-31",
  });
  for (const view of [
    "line",
    "area",
    "bar",
    "stacked",
    "percent",
    "table",
  ] as const) {
    await page.goto("/sales");
    const chart = page.locator('[data-chart-id="sales.daily"]');
    await chart
      .getByRole("button", { name: c.views[view], exact: true })
      .click();
    if (view === "table") await chart.locator("tbody button").first().click();
    else {
      const plot = chart.locator(".chart[role=img]");
      await expect(plot.locator("svg")).toBeVisible();
      await plot.press("Enter");
    }
    await expect(page).toHaveURL(/\/products\?/);
    expect(new URL(page.url()).searchParams.get("period")).toBeTruthy();
  }
});
test("AI table money matches the grid and empty fill requires a budget confirmation", async ({
  context,
  page,
}) => {
  const me = await setup(context);
  let started = 0;
  const detail = {
    id: "f6b-table",
    name: "Проверка денег",
    owner: me.id,
    source_kind: "user",
    version: 1,
    acl: { read: [], write: [] },
    binding: null,
    columns: [
      {
        id: "n",
        key: "name",
        title: "Товар",
        type: "text",
        config: {},
        position: 0,
        version: 1,
      },
      {
        id: "m",
        key: "money",
        title: "Сумма",
        type: "money",
        config: {},
        position: 1,
        version: 1,
      },
      {
        id: "a",
        key: "answer",
        title: "Описание",
        type: "ai",
        config: { prompt: "Опиши {name}", result_type: "text" },
        position: 2,
        version: 1,
      },
    ],
    views: [],
  };
  await context.route("**/api/v3/tables/f6b-table**", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/ai-estimate"))
      return route.fulfill({
        json: {
          rows: 21,
          batches: 2,
          estimated_cost: "0.02",
          budget_remaining: "12.34",
          ready: true,
          reason: null,
        },
      });
    if (url.pathname.endsWith("/ai-run")) {
      started++;
      return route.fulfill({ json: { items: [] } });
    }
    if (url.pathname.endsWith("/ai-runs"))
      return route.fulfill({ json: { items: [] } });
    if (url.pathname.endsWith("/rows"))
      return route.fulfill({
        json: {
          items: [
            {
              id: "row-a",
              position: 0,
              version: 1,
              cells: { name: "Товар А", money: 123456, answer: null },
              missing: {},
            },
            {
              id: "row-b",
              position: 1,
              version: 1,
              cells: { name: "Товар Б", money: 200000, answer: null },
              missing: {},
            },
          ],
          version: 1,
        },
      });
    if (url.pathname.endsWith("/summary"))
      return route.fulfill({
        json: { count: 2, columns: {}, groups: [], version: 1 },
      });
    if (url.pathname.endsWith("/history"))
      return route.fulfill({ json: { items: [] } });
    return route.fulfill({ json: detail });
  });
  await page.goto("/tables/f6b-table");
  await expect(page.getByTestId("table-screen")).toBeVisible();
  await page.getByText(c.chartsTab, { exact: true }).click();
  const chart = page.locator('[data-chart-id="table.f6b-table"]');
  await chart.getByRole("button", { name: c.views.table, exact: true }).click();
  await expect(chart.locator("tbody")).toContainText("1 234,56");
  for (const theme of ["light", "dark"])
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
      }, theme);
      await chart.screenshot({
        path: `${evidence}/after-table-fixture-${theme}-${width}.png`,
      });
    }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.locator("summary").filter({ hasText: t.extra }).click();
  await page.getByRole("button", { name: t.runEmpty, exact: true }).click();
  expect(started).toBe(0);
  const dialog = page.getByRole("dialog", { name: t.runEmpty });
  await expect(dialog).toContainText("21");
  await expect(dialog).toContainText("12,34 ₽");
  await dialog.getByRole("button", { name: t.runEmpty, exact: true }).click();
  await expect.poll(() => started).toBe(1);
});
test("report filters, ruble chart and pivot are accessible in both themes", async ({
  context,
  page,
}) => {
  await setup(context);
  await page.goto("/reports?tab=builder");
  await expect(page.getByTestId("report-result")).toBeVisible();
  await expect(
    page.locator("[data-chart-id]").getByText(c.report, { exact: true }),
  ).toHaveCount(0);
  await page.locator("summary").filter({ hasText: r.filter }).first().click();
  await page
    .getByRole("combobox", { name: r.filterDimension, exact: true })
    .click();
  await page.getByRole("option", { name: "Площадка", exact: true }).click();
  await page
    .getByRole("combobox", { name: r.filterValues, exact: true })
    .click();
  await page.getByRole("option", { name: "WB", exact: true }).click();
  await page.getByRole("button", { name: r.addFilter, exact: true }).click();
  const chip = page.getByRole("button", {
    name: "Убрать фильтр: Площадка · WB",
    exact: true,
  });
  await expect(chip).toBeVisible();
  await page
    .getByRole("textbox", { name: r.preset, exact: true })
    .fill("Только WB");
  await page.getByRole("button", { name: r.savePreset, exact: true }).click();
  await chip.click();
  await expect(chip).toHaveCount(0);
  await page.getByRole("combobox", { name: r.preset, exact: true }).click();
  await page.getByRole("option", { name: "Только WB", exact: true }).click();
  await expect(chip).toBeVisible();
  const issues = [];
  for (const theme of ["light", "dark"]) {
    await page.evaluate((theme) => {
      document.documentElement.dataset.theme = theme;
    }, theme);
    const results = await new AxeBuilder({ page })
      .include('[data-testid="report-result"]')
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    issues.push({ theme, violations: results.violations });
    expect(results.violations).toEqual([]);
  }
  writeFileSync(evidence + "/axe.json", JSON.stringify(issues, null, 2));
});
test("saved AI summaries keep context and test deliveries require a preview", async ({
  context,
  page,
}) => {
  const me = await setup(context);
  let sent = 0;
  let summaries = 0;
  const query = {
    source: "system",
    metrics: ["revenue"],
    dimensions: ["provider"],
    period: { since: "2026-10-01", until: "2026-10-31" },
    limit: 1000,
  };
  const doc = {
    id: "f6b-report",
    name: "Отчёт F6b",
    owner: me.id,
    version: 2,
    kind: "bar",
    query,
    acl: { read: [], write: [] },
  };
  const item = {
    job: {
      id: "job-1",
      task_code: "report_summary",
      subject_id: "f6b-report:1",
      status: "done",
      result: {
        headline: "Выручка по сохранённым фактам",
        points: ["Данные отчёта сохранены"],
        limitations: ["Часть источников неполная"],
      },
      error: null,
      decision: null,
      rating: null,
      created_at: "2026-11-15T10:00:00Z",
      finished_at: "2026-11-15T10:01:00Z",
    },
    report_version: 1,
    period: query.period,
    cost: "0",
  };
  await context.route("**/api/v3/reports/f6b-report**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/summaries"))
      return route.fulfill({
        json: {
          items: [
            item,
            { ...item, job: { ...item.job, id: "job-0" }, report_version: 0 },
          ],
        },
      });
    if (path.endsWith("/summary-estimate"))
      return route.fulfill({
        json: {
          rows: 1,
          batches: 1,
          estimated_cost: "0.01",
          budget_remaining: "10",
          ready: true,
        },
      });
    if (path.endsWith("/summary")) {
      summaries++;
      return route.fulfill({ json: item.job });
    }
    if (path.endsWith("/deliveries"))
      return route.fulfill({ json: { items: [] } });
    if (path.endsWith("/delivery-preview"))
      return route.fulfill({
        json: {
          text: "Отчёт F6b\nВыручка: 100 ₽",
          period: query.period,
          targets: [{ key: "fixture", label: "Команда" }],
          version: 2,
        },
      });
    if (path.endsWith("/test-delivery")) {
      sent++;
      return route.fulfill({ json: { items: [] } });
    }
    return route.fulfill({ json: doc });
  });
  await page.goto("/reports/f6b-report");
  await expect(
    page.getByRole("heading", { name: r.main, exact: true }),
  ).toBeVisible();
  await expect(page.locator(".report-limitations").first()).toContainText(
    "Часть источников неполная",
  );
  await expect(page.locator(".p89-summary").first()).toContainText(
    "Версия отчёта 1",
  );
  await page.reload();
  await expect(
    page.getByRole("heading", { name: r.main, exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: r.requestSummary, exact: true })
    .click();
  expect(summaries).toBe(0);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: r.confirmSummary, exact: true })
    .click();
  await expect.poll(() => summaries).toBe(1);
  await page.getByRole("button", { name: r.testNow, exact: true }).click();
  const preview = page.getByRole("dialog", { name: r.previewDelivery });
  await expect(preview).toContainText("100 ₽");
  expect(sent).toBe(0);
  await preview
    .getByRole("button", { name: r.confirmDelivery, exact: true })
    .click();
  await expect.poll(() => sent).toBe(1);
});
test("chart accessibility and mobile height across themes and densities", async ({
  context,
  page,
}) => {
  await setup(context);
  await page.goto("/sales");
  const chart = page.locator('[data-chart-id="sales.daily"]');
  await expect(chart.locator(".chart svg")).toBeVisible();
  const checks = [];
  for (const width of [1440, 390])
    for (const theme of ["light", "dark"])
      for (const density of ["compact", "comfort", "spacious"]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.evaluate(
          ({ theme, density }) => {
            document.documentElement.dataset.theme = theme;
            document.documentElement.dataset.density = density;
          },
          { theme, density },
        );
        if (width === 390)
          expect(
            (await chart.locator(".chart").boundingBox())!.height,
          ).toBeGreaterThanOrEqual(220);
        const report = await new AxeBuilder({ page })
          .include('[data-chart-id="sales.daily"]')
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        checks.push({ width, theme, density, violations: report.violations });
        expect(report.violations).toEqual([]);
      }
  writeFileSync(evidence + "/axe-charts.json", JSON.stringify(checks, null, 2));
});
test("empty funnel opens the available snapshot and shows step conversions", async ({
  context,
  page,
}) => {
  await setup(context);
  await page.goto("/sales?tab=funnel&provider=wb&period=2026-10");
  await expect(page.locator('[data-chart-id="sales.funnel.wb"]')).toHaveCount(
    0,
  );
  const available = page.getByRole("button", {
    name: c.availablePeriod,
    exact: true,
  });
  await expect(available).toBeVisible();
  await available.click();
  await expect(page.locator('[data-chart-id="sales.funnel.wb"]')).toBeVisible();
  await expect(
    page.getByRole("columnheader", { name: c.conversion, exact: true }),
  ).toBeVisible();
});
